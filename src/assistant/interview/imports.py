"""The question import job: read the owner's question files and merge them into the bank.

`run` reads each file's current revision and pulls out candidate questions, outside any
write transaction. `publish` matches them against the bank and records them, inside the
job's finishing transaction.
"""

from __future__ import annotations

import sqlite3

from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.interview.bank import QuestionBank, SourceCandidates
from assistant.interview.extract import extract_questions
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.library.blobs import BlobStore
from assistant.sources.html import extract_html, extract_markdown, extract_text
from assistant.sources.pdf import extract_pdf

IMPORT_JOB = "interview.import"
STAGED = "_staged"
MAX_SOURCES = 200
_EXTRACTORS = {
    "html": extract_html,
    "markdown": extract_markdown,
    "text": extract_text,
    "pdf": extract_pdf,
}


def enqueue_import(
    db: Database,
    jobs: JobService,
    ctx: OwnerContext,
    *,
    source_ids: list[str] | None,
    folder_id: str | None,
    request_id: str,
) -> Job:
    if bool(source_ids) == bool(folder_id):
        raise DomainError("invalid", "Choose some files or one source folder to import.")
    if source_ids and len(source_ids) > MAX_SOURCES:
        raise DomainError("invalid", f"Import at most {MAX_SOURCES} files at once.")
    with db.read() as conn:
        _sources(conn, ctx, source_ids, folder_id)  # refuses unknown files before queueing
    payload = {"source_ids": sorted(source_ids or []), "folder_id": folder_id}
    return jobs.enqueue(ctx, None, IMPORT_JOB, payload, request_id)


def _sources(
    conn: sqlite3.Connection, ctx: OwnerContext, source_ids: list[str] | None, folder_id: str | None
) -> list[sqlite3.Row]:
    if folder_id:
        folder = conn.execute(
            "SELECT 1 FROM source_folders WHERE id = ? AND owner_id = ? AND removed_at IS NULL",
            (folder_id, ctx.owner_id),
        ).fetchone()
        if folder is None:
            raise DomainError("not_found", "That source folder was not found.")
        return conn.execute(
            "SELECT * FROM sources WHERE owner_id = ? AND folder_id = ? AND state = 'active'"
            " ORDER BY name, id",
            (ctx.owner_id, folder_id),
        ).fetchall()
    rows = conn.execute(
        f"SELECT * FROM sources WHERE owner_id = ? AND id IN ({', '.join('?' * len(source_ids))})"
        " AND state = 'active' ORDER BY name, id",
        (ctx.owner_id, *source_ids),
    ).fetchall()
    if len(rows) != len(set(source_ids)):
        raise DomainError("not_found", "One of those files was not found.")
    return rows


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    blobs = BlobStore(db.path.parent / "blobs")
    with db.read() as conn:
        rows = _sources(conn, job.ctx, job.payload["source_ids"], job.payload["folder_id"])
        found = []
        for row in rows:
            revision = conn.execute(
                "SELECT blob_digest FROM source_revisions WHERE id = ?",
                (row["current_revision_id"],),
            ).fetchone()
            found.append((row, revision["blob_digest"] if revision else None))
    staged: list[SourceCandidates] = []
    unreadable: list[str] = []
    for row, digest in found:
        try:
            sections = _EXTRACTORS[row["kind"]](blobs.read(digest)) if digest else []
        except (DomainError, OSError):
            unreadable.append(row["name"])
            continue
        staged.append(SourceCandidates(row["id"], row["name"], extract_questions(sections)))
    empty = [s.source_name for s in staged if not s.candidates]
    return {
        STAGED: (QuestionBank(db, runtime.service.clock), staged),
        "unreadable": unreadable,
        "no_questions_found": empty,
    }


def _publish(job: Job, result: dict):
    bank, staged = result.pop(STAGED, (None, []))

    def publish(conn: sqlite3.Connection) -> None:
        if bank is not None:
            result.update(bank.merge(conn, job.ctx, staged))

    return publish


register(IMPORT_JOB, Handler(run=_run, publish=_publish))
