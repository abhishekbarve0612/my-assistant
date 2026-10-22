"""Owner exports: readable JSON for every record plus the document files they reference.

An export is a background job. It reads one consistent snapshot of the owner's rows, writes
`data/<table>.json` files and `blobs/<digest>` files into a zip, and records each file's
SHA-256 in `manifest.json`. Credentials, calendar tokens, and queue bookkeeping are left
out (see tables.py). Export files stay in the data directory until the owner deletes them;
deleting a record later does not reach copies already exported.
"""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from pathlib import Path

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.library.blobs import BlobStore
from assistant.lifecycle import tables

EXPORT_JOB = "lifecycle.export"
FORMAT = 1


def exports_dir(db: Database) -> Path:
    return db.path.parent / "exports"


class ExportService:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def create(self, ctx: OwnerContext, request_id: str) -> Job:
        return self.jobs.enqueue(ctx, None, EXPORT_JOB, {}, request_id)

    def path(self, ctx: OwnerContext, job_id: str) -> Path:
        job = self.jobs.get(ctx, job_id)
        if job.kind != EXPORT_JOB:
            raise DomainError("not_found", "That export was not found.")
        if job.state != "succeeded" or not job.result:
            raise DomainError("conflict", "This export is not ready yet.", retryable=True)
        path = exports_dir(self.db) / job.result["file"]
        if not path.is_file():
            raise DomainError("not_found", "This export file was deleted.")
        return path


def build_export(db: Database, ctx: OwnerContext, target: Path, created_at: str) -> dict:
    blobs = BlobStore(db.path.parent / "blobs")
    files: dict[str, dict] = {}
    with db.read() as conn:
        conn.execute("BEGIN")  # one snapshot for every table
        data: dict[str, list[dict]] = {}
        for table in sorted(tables.OWNER_TABLES):
            rows = conn.execute(f"SELECT * FROM {table} WHERE owner_id = ?", (ctx.owner_id,))
            data[table] = [dict(row) for row in rows]
        for table, (column, parent) in tables.CHILD_TABLES.items():
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE {column} IN"
                f" (SELECT id FROM {parent} WHERE owner_id = ?)",
                (ctx.owner_id,),
            )
            data[table] = [dict(row) for row in rows]
        owner = dict(
            conn.execute(
                "SELECT id, display_name, timezone, created_at FROM owners WHERE id = ?",
                (ctx.owner_id,),
            ).fetchone()
        )
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_version")]
        digests = set()
        for table, column in tables.blob_columns(conn):
            if table in data:
                digests.update(row[column] for row in data[table] if row.get(column))
        conn.execute("COMMIT")

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".partial")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:

            def put(name: str, payload: bytes) -> None:
                archive.writestr(name, payload)
                files[name] = {"sha256": tables.sha256(payload), "size": len(payload)}

            for table, rows in data.items():
                put(
                    f"data/{table}.json",
                    json.dumps(rows, indent=1, sort_keys=True, default=str).encode(),
                )
            for digest in sorted(digests):
                if blobs.exists(digest):
                    put(f"blobs/{digest}", blobs.read(digest))
            manifest = {
                "kind": "export",
                "format": FORMAT,
                "created_at": created_at,
                "owner": owner,
                "schema_versions": sorted(versions),
                "excluded": tables.EXCLUDED,
                "files": files,
            }
            archive.writestr("manifest.json", json.dumps(manifest, indent=1, sort_keys=True))
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return manifest


async def _run_export(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    name = f"export-{job.id}.zip"
    manifest = build_export(db, job.ctx, exports_dir(db) / name, stamp(runtime.service.clock.now()))
    return {"file": name, "files": len(manifest["files"])}


register(EXPORT_JOB, Handler(run=_run_export))
