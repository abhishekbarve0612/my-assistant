"""Context sentences and section summaries at import (memory research R16, R20, D7).

A chunk cut from a long document often can't be found on its own: "the second option is
cheaper" says nothing about which document or chapter it is in. After a source or note revision
is imported, one `retrieval.enrich` job asks a light cloud model for:

- one **context sentence** per chunk, situating it in its document (Anthropic's contextual
  retrieval). It is indexed for word search (chunk_contexts_fts) and put in front of the chunk
  text when the chunk is embedded, so both searches see it.
- a **summary per section and one for the document** (RAPTOR-lite). A question about a whole
  chapter ("what does this playbook say about transactions?") matches the summary, and the
  search returns that section's first chunk.

The job runs only with a live model and a budget (it goes through the batch API at about half
price); in demo mode nothing is queued and search is exactly as before. Each revision is
enriched once (request ID `enrich:{revision}`); output naming a location it wasn't given is
dropped. A new revision is enriched afresh; the old one's rows go with its chunks' vectors.
"""

from __future__ import annotations

import json
import sqlite3

from assistant.agent import jobs as agent_jobs
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService

ENRICH = "retrieval.enrich"
BATCH = 25
PASSAGE_CHARS = 1_200
OUTLINE_LINES = 60
PER_TICK = 5
MIN_CHUNKS = 3  # a document of one or two chunks is its own context
FALLBACK_CODES = {
    "budget_exceeded", "budget_not_configured", "budget_blocked", "unpriced", "output_rejected"
}  # fmt: skip

_DOCS = {
    "source": (
        "SELECT s.id AS doc_id, s.owner_id, s.workspace_id, s.name AS title,"
        " s.current_revision_id AS revision_id FROM sources s WHERE s.state = 'active'"
        " AND s.current_revision_id IS NOT NULL",
        "SELECT id, location_id, heading, text FROM source_chunks WHERE revision_id = ?"
        " ORDER BY ordinal",
    ),
    "note": (
        "SELECT n.id AS doc_id, n.owner_id, n.workspace_id, n.title,"
        " n.current_revision_id AS revision_id FROM library_nodes n"
        " WHERE n.current_revision_id IS NOT NULL AND n.kind IN ('study_guide', 'my_note')",
        "SELECT id, location_id, heading, text FROM note_chunks WHERE revision_id = ?"
        " ORDER BY ordinal",
    ),
}


def queue_due(db: Database, clock: Clock, jobs: JobService, limit: int = PER_TICK) -> list[str]:
    """Queue enrichment for current revisions that have none yet, a few per tick, only when
    the light tier has a live model."""
    if agent_jobs.live_model("light", "chunk_context") is None:
        return []
    queued = []
    with db.read() as conn:
        todo = []
        for kind, (docs, chunks) in _DOCS.items():
            for doc in conn.execute(
                docs + " AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind = ?"
                " AND j.request_id = 'enrich:' || current_revision_id)",
                (ENRICH,),
            ):
                count = conn.execute(
                    f"SELECT COUNT(*) FROM ({chunks})", (doc["revision_id"],)
                ).fetchone()[0]
                if count >= MIN_CHUNKS:
                    todo.append((kind, doc))
                if len(todo) >= limit:
                    break
    for kind, doc in todo[:limit]:
        ctx = OwnerContext(owner_id=doc["owner_id"], auth_session_id="worker:enrich")
        job = jobs.enqueue(
            ctx, doc["workspace_id"], ENRICH,
            {"kind": kind, "doc_id": doc["doc_id"], "revision_id": doc["revision_id"],
             "no_rush": True},
            f"enrich:{doc['revision_id']}",
        )  # fmt: skip
        queued.append(job.id)
    return queued


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db, clock, ctx = runtime.service.db, runtime.service.clock, job.ctx
    kind, revision = job.payload["kind"], job.payload["revision_id"]
    docs, chunk_sql = _DOCS[kind]
    with db.read() as conn:
        doc = conn.execute(
            f"SELECT * FROM ({docs}) WHERE doc_id = ? AND owner_id = ?",
            (job.payload["doc_id"], ctx.owner_id),
        ).fetchone()
        if doc is None or doc["revision_id"] != revision:
            return {"skipped": "superseded"}
        chunks = conn.execute(chunk_sql, (revision,)).fetchall()
    outline = []
    for c in chunks:
        if c["heading"] and c["heading"] not in outline:
            outline.append(c["heading"])
    head = f"Document: {doc['title']}\nOutline:\n" + "\n".join(
        f"- {h}" for h in outline[:OUTLINE_LINES]
    )
    contexts: dict[str, str] = {}
    try:
        for start in range(0, len(chunks), BATCH):
            part = chunks[start : start + BATCH]
            passages = [{"location_id": c["location_id"], "heading": c["heading"] or "",
                         "text": c["text"][:PASSAGE_CHARS]} for c in part]  # fmt: skip
            result = await agent_jobs.call_policy(
                job, runtime, "chunk_context",
                head + "\n\nPassages, as data:\n" + json.dumps(passages, ensure_ascii=False),
                name_suffix=str(start),
            )  # fmt: skip
            if result is None:
                return {"skipped": "no_model"}
            wanted = {c["location_id"] for c in part}
            contexts.update(
                (item["location_id"], item["context"])
                for item in result.data["contexts"]
                if item["location_id"] in wanted
            )
        sections = _sections(chunks)
        summary = await agent_jobs.call_policy(
            job, runtime, "section_summaries",
            head + "\n\nSections, as data:\n" + json.dumps(sections, ensure_ascii=False),
        )  # fmt: skip
    except DomainError as exc:
        if exc.code not in FALLBACK_CODES:
            raise
        return {"skipped": exc.code, "contexts": 0}
    by_location = {c["location_id"]: c for c in chunks}
    now = stamp(clock.now())
    with db.write() as conn:
        current = conn.execute(
            f"SELECT revision_id FROM ({docs}) WHERE doc_id = ?", (doc["doc_id"],)
        ).fetchone()
        if current is None or current["revision_id"] != revision:
            return {"skipped": "superseded"}
        for location_id, text in contexts.items():
            chunk = by_location[location_id]
            conn.execute(
                "INSERT OR REPLACE INTO chunk_contexts (kind, chunk_id, owner_id, revision_id,"
                " context, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (kind, chunk["id"], ctx.owner_id, revision, text, now),
            )
            conn.execute(
                "INSERT INTO chunk_contexts_fts (context, kind, chunk_id) VALUES (?, ?, ?)",
                (text, kind, chunk["id"]),
            )
            # Embedded again with its context in front (embeddings.missing).
            conn.execute(
                "DELETE FROM chunk_embeddings WHERE kind = ? AND item_key = ?",
                (kind, f"{revision}:{location_id}"),
            )
        written = 0
        if summary is not None:
            rows = [("document", doc["title"], chunks[0]["location_id"],
                     summary.data["document"])]  # fmt: skip
            heads = {s["location_id"]: s["heading"] for s in sections}
            rows += [("section", heads[s["location_id"]], s["location_id"], s["summary"])
                     for s in summary.data["sections"] if s["location_id"] in heads]  # fmt: skip
            for level, heading, location_id, text in rows:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO section_summaries (owner_id, kind, doc_id, revision_id,"
                    " level, heading, location_id, text, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (ctx.owner_id, kind, doc["doc_id"], revision, level, heading, location_id,
                     text, now),
                )  # fmt: skip
                if cur.rowcount:
                    conn.execute(
                        "INSERT INTO section_summaries_fts (rowid, heading, text) VALUES (?, ?, ?)",
                        (cur.lastrowid, heading, text),
                    )
                    written += 1
    return {"contexts": len(contexts), "summaries": written}


def _sections(chunks: list[sqlite3.Row]) -> list[dict]:
    """Chunks grouped by heading, each section named by its first chunk's location."""
    out: list[dict] = []
    for c in chunks:
        heading = c["heading"] or ""
        if out and out[-1]["heading"] == heading:
            if len(out[-1]["text"]) < PASSAGE_CHARS * 2:
                out[-1]["text"] += "\n" + c["text"][:PASSAGE_CHARS]
            continue
        out.append({"location_id": c["location_id"], "heading": heading,
                    "text": c["text"][:PASSAGE_CHARS]})  # fmt: skip
    return out


def prune(conn: sqlite3.Connection) -> None:
    """Rows of revisions that are no longer current go (with their index entries)."""
    for kind, (docs, _) in _DOCS.items():
        current = f"SELECT revision_id FROM ({docs})"
        stale = [r["chunk_id"] for r in conn.execute(
            "SELECT chunk_id FROM chunk_contexts WHERE kind = ?"
            f" AND revision_id NOT IN ({current})",
            (kind,))]  # fmt: skip
        for chunk_id in stale:
            conn.execute(
                "DELETE FROM chunk_contexts_fts WHERE kind = ? AND chunk_id = ?", (kind, chunk_id)
            )
        conn.execute(
            f"DELETE FROM chunk_contexts WHERE kind = ? AND revision_id NOT IN ({current})",
            (kind,),
        )
        for row in conn.execute(
            f"SELECT id, heading, text FROM section_summaries WHERE kind = ?"
            f" AND revision_id NOT IN ({current})",
            (kind,),
        ).fetchall():
            conn.execute(
                "INSERT INTO section_summaries_fts (section_summaries_fts, rowid, heading, text)"
                " VALUES ('delete', ?, ?, ?)",
                (row["id"], row["heading"], row["text"]),
            )
            conn.execute("DELETE FROM section_summaries WHERE id = ?", (row["id"],))


def tick(db: Database, clock: Clock, jobs: JobService) -> None:
    with db.write() as conn:
        prune(conn)
    queue_due(db, clock, jobs)


register(ENRICH, Handler(run=_run))

