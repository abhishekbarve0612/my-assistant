"""Operator backups and restore. Run restore only while the API and worker are stopped.

A backup is a zip with a consistent copy of the SQLite database (made with SQLite's backup
API, so it is safe while the app runs), every blob the database references, and a manifest
of SHA-256 hashes. Restore checks the archive before touching anything: safe entry names
only, no links, every hash matching, a database that passes its integrity check, only
schema steps this app knows, and no referenced blob missing. Then it backs up the current
data and swaps the restored copy in. Calendar tokens are never in a backup, so a restore
does not bring back calendar access.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from assistant.config import Settings
from assistant.core.db import Database
from assistant.core.migrations import MIGRATIONS, migrate
from assistant.lifecycle import tables

FORMAT = 1
DATABASE = "database.sqlite3"
_BLOB_NAME = re.compile(r"^blobs/([0-9a-f]{2})/([0-9a-f]{62})$")


class RestoreError(Exception):
    """The archive was refused. Nothing in the data directory was changed."""


def database_path(settings: Settings) -> Path:
    return settings.data_dir / "assistant.sqlite3"


def create_backup(
    settings: Settings, label: str = "backup", target_dir: Path | None = None
) -> Path:
    """Write a backup zip to `target_dir` (default `<data_dir>/backups/`) and return its path."""
    source = database_path(settings)
    if not source.exists():
        raise FileNotFoundError(f"no database at {source}")
    target_dir = target_dir or settings.data_dir / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    moment = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = target_dir / f"{label}-{moment}.zip"
    with tempfile.TemporaryDirectory(dir=settings.data_dir) as work:
        copy = Path(work) / DATABASE
        live = sqlite3.connect(source)
        try:
            out = sqlite3.connect(copy)
            with out:
                live.backup(out)
            out.close()
        finally:
            live.close()
        with sqlite3.connect(copy) as conn:
            versions = sorted(row[0] for row in conn.execute("SELECT version FROM schema_version"))
            digests = sorted(tables.referenced_digests(conn))
        blob_root = settings.data_dir / "blobs"
        files: dict[str, dict] = {}
        partial = Path(work) / "backup.zip"
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:

            def put(name: str, path: Path) -> None:
                payload = path.read_bytes()
                archive.writestr(name, payload)
                files[name] = {"sha256": tables.sha256(payload), "size": len(payload)}

            put(DATABASE, copy)
            for digest in digests:
                blob = blob_root / digest[:2] / digest[2:]
                if blob.is_file():  # a missing blob is reported by startup checks
                    put(f"blobs/{digest[:2]}/{digest[2:]}", blob)
            manifest = {
                "kind": "backup",
                "format": FORMAT,
                "created_at": datetime.now(UTC).isoformat(),
                "schema_versions": versions,
                "files": files,
            }
            archive.writestr("manifest.json", json.dumps(manifest, indent=1, sort_keys=True))
        # Move in under a temporary name, so a half-copied file (a slow cloud folder) never
        # looks like a finished backup.
        shutil.move(partial, target.with_suffix(".part"))
        target.with_suffix(".part").replace(target)
    return target


def restore_backup(settings: Settings, archive: Path) -> dict:
    """Replace the data directory's database and blobs with a verified backup."""
    archive = Path(archive)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="restore-", dir=settings.data_dir))
    try:
        manifest = _extract(archive, staging)
        _check_database(staging / DATABASE, staging)
        previous = None
        if database_path(settings).exists():
            previous = create_backup(settings, label="pre-restore")
        _swap(settings, staging)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    # A backup from an older version gains any newer schema steps.
    migrate(Database(database_path(settings)))
    return {
        "restored": str(archive),
        "previous_backup": str(previous) if previous else None,
        "schema_versions": manifest["schema_versions"],
    }


def _extract(archive: Path, staging: Path) -> dict:
    try:
        bundle = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError) as exc:
        raise RestoreError(f"not a readable backup archive: {exc}") from exc
    with bundle:
        infos = bundle.infolist()
        for info in infos:
            _check_entry(info)
        names = {info.filename for info in infos}
        if "manifest.json" not in names:
            raise RestoreError("the archive has no manifest")
        try:
            manifest = json.loads(bundle.read("manifest.json"))
        except ValueError as exc:
            raise RestoreError("the manifest is not valid JSON") from exc
        if manifest.get("kind") != "backup" or manifest.get("format") != FORMAT:
            raise RestoreError("this is not a backup archive this app can restore")
        known = {version for version, _ in MIGRATIONS}
        unknown = set(manifest.get("schema_versions", [])) - known
        if unknown:
            raise RestoreError(f"the backup has schema steps this app does not know: {unknown}")
        listed = manifest.get("files", {})
        if set(listed) != names - {"manifest.json"}:
            raise RestoreError("the archive's files do not match its manifest")
        if DATABASE not in listed:
            raise RestoreError("the archive has no database")
        for name, entry in listed.items():
            payload = bundle.read(name)
            if tables.sha256(payload) != entry.get("sha256"):
                raise RestoreError(f"hash mismatch for {name}")
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
    return manifest


def _check_entry(info: zipfile.ZipInfo) -> None:
    name = info.filename
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise RestoreError(f"the archive contains a symbolic link: {name}")
    parts = name.split("/")
    if (
        name.startswith("/")
        or "\\" in name
        or ".." in parts
        or ":" in name
        or not (name in {"manifest.json", DATABASE} or _BLOB_NAME.match(name))
    ):
        raise RestoreError(f"unsafe path in archive: {name}")


def _check_database(path: Path, staging: Path) -> None:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RestoreError(f"the backed-up database is damaged: {result}")
        versions = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
        unknown = versions - {version for version, _ in MIGRATIONS}
        if unknown:
            raise RestoreError(f"the database has schema steps this app does not know: {unknown}")
        missing = [
            digest
            for digest in sorted(tables.referenced_digests(conn))
            if not (staging / "blobs" / digest[:2] / digest[2:]).is_file()
        ]
    finally:
        conn.close()
    if missing:
        raise RestoreError(f"missing blob(s) referenced by the database: {missing[:5]}")


def _swap(settings: Settings, staging: Path) -> None:
    live = database_path(settings)
    for suffix in ("-wal", "-shm"):
        Path(f"{live}{suffix}").unlink(missing_ok=True)
    os.replace(staging / DATABASE, live)
    blobs = settings.data_dir / "blobs"
    old = staging / "replaced-blobs"
    if blobs.exists():
        os.replace(blobs, old)
    staged_blobs = staging / "blobs"
    if staged_blobs.exists():
        os.replace(staged_blobs, blobs)
    else:
        blobs.mkdir()
    (blobs / "tmp").mkdir(exist_ok=True)
