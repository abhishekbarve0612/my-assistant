"""Repair an earlier answer (V3 task D4).

From any past attempt he can write an improved answer himself. It is a new attempt that
points at the original (`revises_id`), so it counts as fresh evidence and gets feedback like
any other; the original is never changed. The assistant's own better version comes only
after he has tried, or when he explicitly asks for it: the `learning.rewrite` job asks the
answer_rewrite policy, whose notes must quote the original, and keeps the result beside the
attempt.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

from assistant.agent import jobs as agent_jobs
from assistant.agent.jobs import call_policy
from assistant.agent.policies import squash
from assistant.continuity.scope import not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService

REWRITE_JOB = "learning.rewrite"


class Revisions:
    def __init__(
        self, db: Database, clock: Clock, learning: LearningService, jobs: JobService
    ) -> None:
        self.db = db
        self.clock = clock
        self.learning = learning
        self.jobs = jobs

    def revise(
        self, ctx: OwnerContext, attempt_id: str, answer: str, hints_used: int, request_id: str
    ) -> dict:
        """His improved answer: a new attempt pointing at the original."""
        original = self.learning.get_attempt(ctx, attempt_id)
        made = self.learning.record(
            ctx,
            original["workspace_id"],
            AttemptInput(
                original["action_id"], original["prompt"], answer, hints_used, _refs(original)
            ),
            request_id,
        )  # fmt: skip
        with self.db.write() as conn:
            conn.execute(
                "UPDATE attempts SET revises_id = ? WHERE id = ? AND owner_id = ?",
                (attempt_id, made.id, ctx.owner_id),
            )
        agent_jobs.queue_attempt_feedback(self.jobs, ctx, original["workspace_id"], made.id, None)
        return self.learning.get_attempt(ctx, made.id)

    def request_rewrite(
        self, ctx: OwnerContext, attempt_id: str, asked: bool, request_id: str
    ) -> dict:
        """The assistant's version: only after he has tried, or when he asks outright."""
        original = self.learning.get_attempt(ctx, attempt_id)
        if original["revises_id"] is not None:
            raise DomainError("invalid", "Ask about the original answer, not a revision.")
        tried = bool(original["revised_by"])
        if not tried and not asked:
            raise DomainError(
                "conflict", "Try improving it yourself first, or say you'd rather see a version."
            )

        def mutation(conn: sqlite3.Connection) -> dict:
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO attempt_rewrites (id, owner_id, attempt_id, state, after,"
                " created_at, updated_at) VALUES (?, ?, ?, 'queued', ?, ?, ?)",
                (new_id, ctx.owner_id, attempt_id, "tried" if tried else "asked", now, now),
            )
            return {"id": new_id}

        with self.db.write() as conn:
            made = apply_once(
                conn,
                ctx,
                request_id,
                "attempt.rewrite",
                {"attempt_id": attempt_id, "asked": asked},
                mutation,
                self.clock,
            )
        job = self.jobs.enqueue(
            ctx,
            original["workspace_id"],
            REWRITE_JOB,
            {"rewrite_id": made["id"]},
            f"rewrite:{made['id']}",
        )
        with self.db.write() as conn:
            conn.execute(
                "UPDATE attempt_rewrites SET job_id = ? WHERE id = ?", (job.id, made["id"])
            )
        return self.rewrite(ctx, attempt_id)

    def rewrite(self, ctx: OwnerContext, attempt_id: str) -> dict | None:
        """The latest version the assistant wrote for this attempt, if any."""
        with self.db.read() as conn:
            found = conn.execute(
                "SELECT 1 FROM attempts WHERE id = ? AND owner_id = ?", (attempt_id, ctx.owner_id)
            ).fetchone()
            if found is None:
                raise not_found("attempt")
            row = conn.execute(
                "SELECT * FROM attempt_rewrites WHERE attempt_id = ? AND owner_id = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (attempt_id, ctx.owner_id),
            ).fetchone()
            return _json(row) if row else None


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT r.*, a.prompt, a.answer FROM attempt_rewrites r"
            " JOIN attempts a ON a.id = r.attempt_id WHERE r.id = ? AND r.owner_id = ?",
            (job.payload["rewrite_id"], job.owner_id),
        ).fetchone()
        if row is None:
            return {"gone": True}
        feedback = [
            f["text"]
            for f in conn.execute(
                "SELECT text FROM attempt_feedback WHERE attempt_id = ? ORDER BY created_at",
                (row["attempt_id"],),
            )
        ]
    message = f"The question:\n{row['prompt']}\n\nTheir original answer:\n{row['answer']}"
    if feedback:
        message += "\n\nFeedback they had on it:\n" + "\n---\n".join(feedback[-3:])
    outcome = {"created_at": stamp(clock.now()), "state": "no_model", "problem": None}
    try:
        result = await call_policy(
            job, runtime, "answer_rewrite", message, inputs={"answer": squash(row["answer"])}
        )
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        outcome.update(state="rejected", problem=" ".join([refused.message, *problems])[:2_000])
        return outcome
    if result is not None:
        outcome.update(
            state="ready", text=result.data["improved_answer"], notes=result.data["notes"]
        )
    return outcome


def _publish(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        conn.execute(
            "UPDATE attempt_rewrites SET state = ?, text = ?, notes_json = ?, problem = ?,"
            " updated_at = ? WHERE id = ? AND owner_id = ?",
            (
                result["state"], result.get("text"), json.dumps(result.get("notes", [])),
                result["problem"], result["created_at"], job.payload["rewrite_id"], job.owner_id,
            ),
        )  # fmt: skip

    return publish


def _refs(attempt: dict) -> list[dict]:
    """The original's source references, without the availability notes reading adds."""
    keep = ("kind", "id", "revision", "location_id")
    return [{k: ref[k] for k in keep if ref.get(k)} for ref in attempt["source_refs"]]


def _json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "attempt_id": row["attempt_id"],
        "state": row["state"],
        "after": row["after"],
        "text": row["text"],
        "notes": json.loads(row["notes_json"]),
        "problem": row["problem"],
        "created_at": row["created_at"],
    }


register(REWRITE_JOB, Handler(run=_run, publish=_publish))
