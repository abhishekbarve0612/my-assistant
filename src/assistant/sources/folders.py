"""Folder scans: read a listed folder, re-index only what changed, never write to it.

A scan has two halves. `plan` reads files and extracts text with no transaction open;
anything whose content hash matches the current revision is left alone. `commit` then
records every change in one transaction, so a scan that is cancelled or crashes part way
leaves the previous revisions active. Files that disappeared deactivate their sources.

Only files that resolve inside the folder are read. A symlink pointing outside it is
skipped and reported; hidden files and unsupported types are ignored.

Scans run as `source_folder.scan` jobs: when a folder is added or asked to rescan, and
from the worker's periodic pass on startup and at each folder's interval.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.jobs.worker import WorkerContext, register_periodic
from assistant.library.blobs import BlobStore
from assistant.sources.models import MAX_UPLOAD_BYTES, ScanReport, SourceFolder
from assistant.sources.service import (
    SCAN_JOB,
    Prepared,
    current_hash,
    kind_for,
    prepare,
    stored_kind,
)
from assistant.sources.service import record_revision as _record
from assistant.sources.web_notes import WebNotesError, WebNotesReader


@dataclass
class _File:
    key: str  # relative path, or a Web Notes page ID (stable across moves)
    name: str
    kind: str
    origin: dict
    content_hash: str
    prepared: Prepared | None  # None when the content is unchanged


@dataclass
class ScanPlan:
    folder: SourceFolder
    files: list[_File] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    # False when the folder could not be read at all: then nothing is deactivated.
    complete: bool = True


class FolderScanner:
    def __init__(self, db: Database, clock: Clock, blobs: BlobStore) -> None:
        self.db = db
        self.clock = clock
        self.blobs = blobs

    def scan(self, ctx: OwnerContext, folder: SourceFolder) -> ScanReport:
        plan = self.plan(ctx, folder)
        with self.db.write() as conn:
            return self.commit(conn, ctx, plan)

    def plan(self, ctx: OwnerContext, folder: SourceFolder) -> ScanPlan:
        plan = ScanPlan(folder)
        root = Path(folder.path)
        if not root.is_dir():
            plan.complete = False
            plan.skipped.append({"path": "", "reason": "folder_unavailable"})
            return plan
        with self.db.read() as conn:
            known = {
                row["folder_key"]: row["content_hash"]
                for row in conn.execute(
                    "SELECT s.folder_key, r.content_hash FROM sources s"
                    " LEFT JOIN source_revisions r ON r.id = s.current_revision_id"
                    " WHERE s.folder_id = ? AND s.owner_id = ?",
                    (folder.id, ctx.owner_id),
                )
            }
        if folder.kind == "web_notes":
            candidates = self._web_notes(root, plan)
        else:
            candidates = self._plain(root, plan)
        for key, name, path, origin in candidates:
            kind = kind_for(path.name)
            try:
                if path.stat().st_size > MAX_UPLOAD_BYTES:
                    raise DomainError("too_large", "larger than 10 MiB")
                with open(path, "rb") as handle:  # read-only, always
                    data = handle.read()
                digest = hashlib.sha256(data).hexdigest()
                prepared = None if known.get(key) == digest else prepare(self.blobs, kind, data)
            except DomainError as exc:
                plan.skipped.append(
                    {"path": origin["path"], "reason": exc.code, "detail": exc.message}
                )
                continue
            except OSError as exc:
                plan.skipped.append(
                    {"path": origin["path"], "reason": "unreadable", "detail": str(exc)}
                )
                continue
            plan.files.append(_File(key, name, stored_kind(kind), origin, digest, prepared))
        return plan

    def _plain(self, root: Path, plan: ScanPlan):
        root = root.resolve()
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            here = Path(dirpath)
            kept = []
            for d in sorted(dirnames):
                if d.startswith("."):
                    continue
                if (here / d).is_symlink():
                    rel = (here / d).relative_to(root).as_posix()
                    plan.skipped.append({"path": rel, "reason": "symlinked_folder"})
                    continue
                kept.append(d)
            dirnames[:] = kept
            for name in sorted(filenames):
                if name.startswith(".") or kind_for(name) in (None, "image"):
                    continue
                path = here / name
                rel = path.relative_to(root).as_posix()
                resolved = path.resolve()
                if not resolved.is_relative_to(root) or not resolved.is_file():
                    plan.skipped.append({"path": rel, "reason": "outside_folder"})
                    continue
                yield (
                    rel,
                    rel,
                    resolved,
                    {"type": "folder", "folder_id": plan.folder.id, "path": rel},
                )

    def _web_notes(self, root: Path, plan: ScanPlan):
        try:
            listing = WebNotesReader().read(root)
        except WebNotesError as exc:
            plan.complete = False
            plan.skipped.append({"path": "Library/catalog.json", "reason": "invalid_catalog",
                                 "detail": str(exc)})  # fmt: skip
            return
        plan.skipped.extend(listing.skipped)
        for entry in listing.entries:
            origin = {
                "type": "web_notes",
                "folder_id": plan.folder.id,
                "page_id": entry["id"],
                "path": f"Library/{entry['path']}",
                "hierarchy": entry["hierarchy"],
                "order": entry["order"],
            }
            yield entry["id"], entry["title"], entry["file"], origin

    def commit(self, conn: sqlite3.Connection, ctx: OwnerContext, plan: ScanPlan) -> ScanReport:
        folder = plan.folder
        report = ScanReport(skipped=list(plan.skipped))
        live = conn.execute(
            "SELECT 1 FROM source_folders WHERE id = ? AND owner_id = ? AND removed_at IS NULL",
            (folder.id, ctx.owner_id),
        ).fetchone()
        if live is None:
            return report  # removed from settings while the scan ran: record nothing
        now = self.clock.now().isoformat()
        seen = set()
        for item in plan.files:
            seen.add(item.key)
            row = conn.execute(
                "SELECT id, state, name, origin_json FROM sources"
                " WHERE folder_id = ? AND folder_key = ?",
                (folder.id, item.key),
            ).fetchone()
            origin = json.dumps(item.origin)
            if row is None:
                if item.prepared is None:
                    continue
                source_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO sources (id, owner_id, folder_id, folder_key, kind, name,"
                    " origin_json, state, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                    (source_id, ctx.owner_id, folder.id, item.key, item.kind, item.name, origin,
                     now, now),
                )  # fmt: skip
                _record(conn, ctx, source_id, item.prepared, now)
                report.added += 1
                continue
            source_id = row["id"]
            if row["name"] != item.name or row["origin_json"] != origin:
                conn.execute(
                    "UPDATE sources SET name = ?, origin_json = ?, kind = ?, updated_at = ?"
                    " WHERE id = ?",
                    (item.name, origin, item.kind, now, source_id),
                )
            if current_hash(conn, source_id) != item.content_hash and item.prepared is not None:
                _record(conn, ctx, source_id, item.prepared, now)
                report.changed += 1
            elif row["state"] != "active":
                conn.execute(
                    "UPDATE sources SET state = 'active', updated_at = ? WHERE id = ?",
                    (now, source_id),
                )
                report.added += 1
        if plan.complete:
            gone = conn.execute(
                "SELECT id, folder_key FROM sources WHERE folder_id = ? AND state = 'active'",
                (folder.id,),
            ).fetchall()
            for row in gone:
                if row["folder_key"] not in seen:
                    conn.execute(
                        "UPDATE sources SET state = 'inactive', updated_at = ? WHERE id = ?",
                        (now, row["id"]),
                    )
                    report.removed += 1
        conn.execute(
            "UPDATE source_folders SET last_scan_at = ?, last_report_json = ? WHERE id = ?",
            (now, json.dumps(report.to_json()), folder.id),
        )
        return report


# The scan job. Plans live in memory between `run` and `publish`, which happen in the
# same worker one after the other; a plan lost to a crash just means the scan reruns.
_PLANS: dict[str, tuple[FolderScanner, ScanPlan]] = {}
_PLANS_LOCK = threading.Lock()


def _scanner_for(db: Database, clock: Clock) -> FolderScanner:
    # The database lives in the data directory; blobs sit beside it (see app.py).
    return FolderScanner(db, clock, BlobStore(db.path.parent / "blobs"))


async def _run_scan(job: Job, runtime: JobRuntime) -> dict:
    scanner = _scanner_for(runtime.service.db, runtime.service.clock)
    with scanner.db.read() as conn:
        row = conn.execute(
            "SELECT * FROM source_folders WHERE id = ? AND owner_id = ? AND removed_at IS NULL",
            (job.payload["folder_id"], job.owner_id),
        ).fetchone()
    if row is None:
        return {"skipped": "folder removed"}
    folder = SourceFolder(row["id"], row["path"], row["kind"], row["scan_interval_s"])
    plan = scanner.plan(job.ctx, folder)
    with _PLANS_LOCK:
        _PLANS[job.id] = (scanner, plan)
    return {
        "files": len(plan.files),
        "to_index": sum(1 for f in plan.files if f.prepared is not None),
        "skipped": len(plan.skipped),
    }


def _publish_scan(job: Job, result: dict):
    with _PLANS_LOCK:
        held = _PLANS.pop(job.id, None)

    def publish(conn: sqlite3.Connection) -> None:
        if held is not None:
            scanner, plan = held
            result["report"] = scanner.commit(conn, job.ctx, plan).to_json()

    return publish


register(SCAN_JOB, Handler(run=_run_scan, publish=_publish_scan))


def enqueue_due_scans(db: Database, clock: Clock) -> list[Job]:
    """Queue a scan for every live folder that is due (never scanned, or past its interval)."""
    now = clock.now()
    jobs = JobService(db, clock)
    with db.read() as conn:
        rows = conn.execute(
            "SELECT f.id, f.owner_id, f.scan_interval_s, f.last_scan_at, j.state AS job_state"
            " FROM source_folders f LEFT JOIN jobs j ON j.id = f.last_scan_job_id"
            " WHERE f.removed_at IS NULL"
        ).fetchall()
    queued = []
    for row in rows:
        if row["job_state"] in {"queued", "running"}:
            continue
        if row["last_scan_at"] is not None:
            elapsed = (now - datetime.fromisoformat(row["last_scan_at"])).total_seconds()
            if elapsed < row["scan_interval_s"]:
                continue
        ctx = OwnerContext(owner_id=row["owner_id"], auth_session_id="scheduler")
        request_id = f"scan:{row['id']}:{stamp(now)}"
        job = jobs.enqueue(ctx, None, SCAN_JOB, {"folder_id": row["id"]}, request_id)
        with db.write() as conn:
            conn.execute(
                "UPDATE source_folders SET last_scan_job_id = ? WHERE id = ?", (job.id, row["id"])
            )
        queued.append(job)
    return queued


def _scan_due_folders(ctx: WorkerContext) -> None:
    enqueue_due_scans(ctx.db, ctx.clock)


# The worker's first pass is the startup scan; later passes catch each folder's interval.
register_periodic("sources.scan_due_folders", 30, _scan_due_folders)
