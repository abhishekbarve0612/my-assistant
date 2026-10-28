"""Re-reading saved sources when extraction improves.

Each revision records the extraction version that made its chunks. When the reader gets
better (version 2: main content of web pages, heading paths, PDF layout), the worker re-reads
the original bytes of older current revisions a few at a time and records a new revision with
the new chunks. Old revisions stay, so citations into them still resolve. A source whose file
can no longer be read keeps its old chunks.
"""

from __future__ import annotations

import json
import logging

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.worker import WorkerContext, register_periodic
from assistant.library.blobs import BlobStore
from assistant.sources.models import EXTRACTION_VERSION
from assistant.sources.service import Prepared, extract, is_web, record_revision

log = logging.getLogger(__name__)

BATCH = 10
# Sources that failed to re-read this run, so a broken file is not retried every pass.
_FAILED: set[str] = set()


def reextract_some(db: Database, clock: Clock, blobs: BlobStore, limit: int = BATCH) -> int:
    """Re-read up to `limit` sources made by an older extractor. Returns how many changed."""
    with db.read() as conn:
        rows = conn.execute(
            "SELECT s.id, s.owner_id, s.kind, s.origin_json, r.id AS revision_id,"
            " r.content_hash, r.blob_digest, r.size FROM sources s"
            " JOIN source_revisions r ON r.id = s.current_revision_id"
            " WHERE s.state = 'active' AND r.extraction_version < ? ORDER BY s.updated_at DESC"
            " LIMIT ?",
            (EXTRACTION_VERSION, limit + len(_FAILED)),
        ).fetchall()
    done = 0
    for row in rows:
        if row["id"] in _FAILED or done >= limit:
            continue
        try:
            data = blobs.read(row["blob_digest"])
            origin = json.loads(row["origin_json"] or "{}")
            chunks = extract(row["kind"], data, web=is_web(origin))
        except (DomainError, OSError, ValueError) as exc:
            log.info("source %s kept its old chunks: %s", row["id"], exc)
            _FAILED.add(row["id"])
            continue
        prepared = Prepared(row["content_hash"], row["blob_digest"], row["size"], chunks)
        ctx = OwnerContext(owner_id=row["owner_id"], auth_session_id="reextract")
        with db.write() as conn:
            current = conn.execute(
                "SELECT current_revision_id FROM sources WHERE id = ?", (row["id"],)
            ).fetchone()
            if current is None or current["current_revision_id"] != row["revision_id"]:
                continue  # changed meanwhile; the newer revision is already current
            record_revision(conn, ctx, row["id"], prepared, clock.now().isoformat())
        done += 1
    return done


def _reextract(ctx: WorkerContext) -> None:
    reextract_some(ctx.db, ctx.clock, BlobStore(ctx.db.path.parent / "blobs"))


register_periodic("sources.reextract", 120, _reextract)
