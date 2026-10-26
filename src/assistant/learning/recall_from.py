"""Recall questions from your own notes and sources (scope review item 19).

"Make recall questions" on a note or a source queues the same recall_proposals job a new
study guide does: 3-5 questions drawn from chunks spread through it, proposed for the owner's
OK. Each version of a note or source is asked once; editing a note makes a new version.
"""

from __future__ import annotations

import json

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.service import JobService
from assistant.library.service import note_ref_available

RECALL_PROPOSALS = "recall_proposals"  # agent/jobs.py


class RecallFrom:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def queue(
        self, ctx: OwnerContext, workspace_id: str, kind: str, target_id: str, request_id: str
    ) -> dict:
        with self.db.read() as conn:
            if kind == "note":
                ref, payload = _note(conn, ctx, workspace_id, target_id)
            elif kind == "source":
                ref, payload = _source(conn, ctx, workspace_id, target_id)
            else:
                raise DomainError("invalid", "Recall questions come from a note or a source.")
            if _already_asked(conn, ctx, target_id, ref["revision"]):
                raise DomainError(
                    "conflict",
                    "Questions from this version were already proposed. Edit it, or look in"
                    " Recall for the ones waiting for your OK.",
                )
        job = self.jobs.enqueue(
            ctx,
            workspace_id,
            RECALL_PROPOSALS,
            payload,
            f"recall-from:{request_id}",
        )
        return {"job_id": job.id, "state": job.state}


def _note(conn, ctx: OwnerContext, workspace_id: str, note_id: str) -> tuple[dict, dict]:
    row = conn.execute(
        "SELECT kind, current_revision_id FROM library_nodes"
        " WHERE id = ? AND owner_id = ? AND workspace_id = ? AND trashed_at IS NULL",
        (note_id, ctx.owner_id, workspace_id),
    ).fetchone()
    if row is None or row["kind"] not in {"my_note", "study_guide"}:
        raise DomainError("not_found", "That note was not found.")
    ref = {"kind": row["kind"], "id": note_id, "revision": row["current_revision_id"]}
    if not note_ref_available(conn, ctx, ref):
        raise DomainError("not_found", "That note was not found.")
    _has_text(conn, "note_chunks", "note_id", note_id, ref["revision"])
    return ref, {"note": ref}


def _source(conn, ctx: OwnerContext, workspace_id: str, source_id: str) -> tuple[dict, dict]:
    row = conn.execute(
        "SELECT current_revision_id FROM sources WHERE id = ? AND owner_id = ?"
        " AND workspace_id = ? AND state != 'deleted'",
        (source_id, ctx.owner_id, workspace_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That source was not found.")
    ref = {"id": source_id, "revision": row["current_revision_id"]}
    _has_text(conn, "source_chunks", "source_id", source_id, ref["revision"])
    return ref, {"source": ref}


def _has_text(conn, table: str, column: str, target_id: str, revision: str | None) -> None:
    found = conn.execute(
        f"SELECT 1 FROM {table} WHERE {column} = ? AND revision_id = ? LIMIT 1",
        (target_id, revision),
    ).fetchone()
    if found is None:
        raise DomainError("empty", "There's no text in it to ask about yet.")


def _already_asked(conn, ctx: OwnerContext, target_id: str, revision: str) -> bool:
    for row in conn.execute(
        "SELECT origin_json FROM recall_items WHERE owner_id = ? AND origin_json LIKE ?",
        (ctx.owner_id, f"%{target_id}%"),
    ):
        origin = json.loads(row["origin_json"])
        if origin.get("id") == target_id and origin.get("revision") == revision:
            return True
    return False
