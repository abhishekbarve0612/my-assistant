"""The question import job: read the owner's question files and merge them into the bank.

`run` reads each file's current revision and pulls out candidate questions, outside any
write transaction. `publish` matches them against the bank and records them, inside the
job's finishing transaction.
"""

from __future__ import annotations

import sqlite3

from assistant.agent.jobs import call_policy
from assistant.agent.policies import squash
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.interview.bank import QuestionBank, SourceCandidates
from assistant.interview.extract import Candidate, extract_questions, normalize
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.library.blobs import BlobStore
from assistant.sources.html import extract_html, extract_markdown, extract_text
from assistant.sources.models import ExtractedSection
from assistant.sources.pdf import extract_pdf

IMPORT_JOB = "interview.import"
STAGED = "_staged"
MAX_SOURCES = 200
# The most file text one model extraction call sees; longer files are read in part.
MODEL_CHARS = 60_000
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
    use_model: bool = False,
    study_session_id: str | None = None,
) -> Job:
    if bool(source_ids) == bool(folder_id):
        raise DomainError("invalid", "Choose some files or one source folder to import.")
    if source_ids and len(source_ids) > MAX_SOURCES:
        raise DomainError("invalid", f"Import at most {MAX_SOURCES} files at once.")
    with db.read() as conn:
        _sources(conn, ctx, source_ids, folder_id)  # refuses unknown files before queueing
    payload = {
        "source_ids": sorted(source_ids or []),
        "folder_id": folder_id,
        "use_model": use_model,
    }
    return jobs.enqueue(
        ctx, None, IMPORT_JOB, payload, request_id, study_session_id=study_session_id
    )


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
    model_problems: list[dict] = []
    for row, digest in found:
        try:
            sections = _EXTRACTORS[row["kind"]](blobs.read(digest)) if digest else []
        except (DomainError, OSError):
            unreadable.append(row["name"])
            continue
        candidates = extract_questions(sections)
        if not candidates or job.payload.get("use_model"):
            try:
                candidates = _merge(candidates, await _model_questions(job, runtime, row, sections))
            except DomainError as refused:  # budget refused, or the answer was rejected
                model_problems.append({"source": row["name"], "reason": refused.message})
        staged.append(SourceCandidates(row["id"], row["name"], candidates))
    empty = [s.source_name for s in staged if not s.candidates]
    return {
        "model_problems": model_problems,
        STAGED: (QuestionBank(db, runtime.service.clock), staged),
        "unreadable": unreadable,
        "no_questions_found": empty,
    }


async def _model_questions(
    job: Job, runtime: JobRuntime, source: sqlite3.Row, sections: list[ExtractedSection]
) -> list[Candidate]:
    """Ask the background model for the file's questions. Without a live model, nothing."""
    parts, used = [], 0
    for section in sections:
        block = f"[{section.location_id}] {section.heading}\n{section.text}"
        if used + len(block) > MODEL_CHARS:
            break
        parts.append(block)
        used += len(block)
    shown = sections[: len(parts)]
    if not shown:
        return []
    message = f"File: {source['name']}\n\n" + "\n\n".join(parts)
    inputs = {"sections": {s.location_id: squash(f"{s.heading} {s.text}") for s in shown}}
    result = await call_policy(
        job, runtime, "question_extract", message, inputs=inputs, name_suffix=source["id"]
    )
    if result is None:
        return []
    headings = {s.location_id: s.heading for s in shown}
    return [
        Candidate(" ".join(q["text"].split()), headings[q["location_id"]], q["location_id"])
        for q in result.data["questions"]
    ]


def _merge(found: list[Candidate], more: list[Candidate]) -> list[Candidate]:
    seen = {normalize(c.text) for c in found}
    merged = list(found)
    for candidate in more:
        key = normalize(candidate.text)
        if key and key not in seen:
            seen.add(key)
            merged.append(candidate)
    return merged


def _publish(job: Job, result: dict):
    bank, staged = result.pop(STAGED, (None, []))

    def publish(conn: sqlite3.Connection) -> None:
        if bank is not None:
            result.update(bank.merge(conn, job.ctx, staged))

    return publish


register(IMPORT_JOB, Handler(run=_run, publish=_publish))
