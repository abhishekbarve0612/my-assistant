"""Startup health checks and orphan-blob cleanup.

Startup checks never repair or reset anything; they report. Orphan cleanup removes blob
files that no record references, but only after seven days, because a blob is written
before the transaction that references it commits.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from assistant.config import Settings
from assistant.core.db import Database
from assistant.library.blobs import BlobStore
from assistant.lifecycle import tables

log = logging.getLogger(__name__)

ORPHAN_GRACE = timedelta(days=7)
TMP_GRACE = timedelta(days=1)


def startup_checks(db: Database, blobs: BlobStore, settings: Settings) -> dict:
    warnings: list[str] = []
    with db.read() as conn:
        integrity = conn.execute("PRAGMA quick_check").fetchone()[0]
        digests = tables.referenced_digests(conn)
        folders = [
            row["path"]
            for row in conn.execute(
                "SELECT path FROM source_folders WHERE removed_at IS NULL ORDER BY path"
            )
        ]
    missing = sorted(d for d in digests if not blobs.exists(d))
    for path in folders:
        if not Path(path).is_dir():
            warnings.append(f"source folder not found: {path}")
    secrets = settings.google_client_secrets_file
    if secrets is not None and not Path(secrets).is_file():
        warnings.append(f"Google OAuth client file not found: {secrets}")
    fts5 = _has_fts5()
    report = {
        "ok": integrity == "ok" and not missing and fts5,
        "integrity": integrity,
        "fts5": fts5,
        "missing_blobs": missing,
        "warnings": warnings,
    }
    if not report["ok"]:
        log.error("startup checks found problems: %s", {k: report[k] for k in report if k != "ok"})
    for warning in warnings:
        log.warning(warning)
    return report


def sweep_orphan_blobs(
    db: Database, blobs: BlobStore, now: datetime, grace: timedelta = ORPHAN_GRACE
) -> list[str]:
    """Delete unreferenced blobs older than `grace`. Returns the digests removed."""
    with db.read() as conn:
        used = tables.referenced_digests(conn)
    cutoff = (now - grace).timestamp()
    removed = []
    for shard in sorted(blobs.root.iterdir()):
        if shard.name == "tmp" or not shard.is_dir():
            continue
        for path in sorted(shard.iterdir()):
            digest = shard.name + path.name
            if digest in used or not path.is_file():
                continue
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
                removed.append(digest)
    tmp_cutoff = (now - TMP_GRACE).timestamp()
    for path in (blobs.root / "tmp").glob("*"):
        if path.is_file() and path.stat().st_mtime < tmp_cutoff:
            path.unlink(missing_ok=True)
    return removed


def _has_fts5() -> bool:
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
        return True
    except sqlite3.OperationalError:
        return False
    finally:
        conn.close()
