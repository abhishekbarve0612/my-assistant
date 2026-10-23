"""Attempts and what follows them: feedback, disputes, one repair proposal, and signals.

An attempt keeps the prompt, the answer, hints used, the source revisions it was about, and
an evidence type. Evidence is never stronger than what was observed: a plain answer is a
self report, a code snippet or other artifact is artifact_submitted, a rubric review is
rubric_reviewed, and nothing in V1 can produce execution_checked because nothing runs code.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Literal

from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.continuity.service import ContinuityService
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.learning.models import AttemptInput, AttemptResult

FeedbackOrigin = Literal["model", "owner", "rule"]
MAX_PROMPT = 4_000
MAX_ANSWER = 50_000
MAX_FEEDBACK = 4_000
MAX_HINTS = 50
# Kinds that can carry a useful / not useful signal (spec §3.4).
SIGNAL_KINDS = {
    "commission",
    "study_guide",
    "note_review",
    "repair",
    "suggestion",
    "attempt_feedback",
    "recall_item",
}
DISPUTABLE = {"attempt_feedback"}

_FENCE = re.compile(r"^\s*(```|~~~)", re.MULTILINE)
_CODE_LINE = re.compile(
    r"(^\s*(def|class|import|from|return|for|while|if|func|fn|public|private|const|let|var)\b"
    r"|[;{}]\s*$|=>|\)\s*:\s*$|^\s{4,}\S)",
    re.MULTILINE,
)


def evidence_for(answer: str) -> str:
    """artifact_submitted for code or another artifact, otherwise self_report."""
    if _FENCE.search(answer):
        return "artifact_submitted"
    lines = [line for line in answer.splitlines() if line.strip()]
    code_lines = sum(1 for line in lines if _CODE_LINE.search(line))
    if len(lines) >= 2 and code_lines * 2 >= len(lines):
        return "artifact_submitted"
    return "self_report"


class LearningService:
    def __init__(
        self, db: Database, clock: Clock, continuity: ContinuityService | None = None
    ) -> None:
        self.db = db
        self.clock = clock
        self.continuity = continuity or ContinuityService(db, clock)

    def record(
        self, ctx: OwnerContext, workspace_id: str, attempt: AttemptInput, request_id: str
    ) -> AttemptResult:
        return self._record(ctx, workspace_id, attempt, evidence_for(attempt.answer), request_id)

    def record_reviewed(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        attempt: AttemptInput,
        feedback: str,
        rubric: str,
        request_id: str,
    ) -> AttemptResult:
        """A rubric review (for example of an owner-written note): rubric_reviewed evidence."""
        made = self._record(ctx, workspace_id, attempt, "rubric_reviewed", request_id)
        self.add_feedback(
            ctx, made.id, feedback, rubric=rubric, origin="model", request_id=f"{request_id}:fb"
        )
        return self.result(ctx, made.id)

    def _record(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        attempt: AttemptInput,
        evidence_type: str,
        request_id: str,
    ) -> AttemptResult:
        prompt = clean_text(attempt.prompt, "The prompt", MAX_PROMPT)
        answer = clean_text(attempt.answer, "The answer", MAX_ANSWER)
        if not isinstance(attempt.hints_used, int) or not 0 <= attempt.hints_used <= MAX_HINTS:
            raise DomainError("invalid", f"Hints used must be 0 to {MAX_HINTS}.")
        source_refs = refs.clean(attempt.source_refs)
        payload = {
            "workspace_id": workspace_id,
            "action_id": attempt.action_id,
            "prompt": prompt,
            "answer": answer,
            "hints_used": attempt.hints_used,
            "source_refs": source_refs,
            "evidence_type": evidence_type,
        }
        # A recorded attempt is foreground work in this workspace and keeps the session open.
        session_id = self.continuity.note_use(ctx, workspace_id)

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            attempt_id = insert_attempt(
                conn,
                ctx,
                self.clock,
                workspace_id,
                session_id,
                AttemptInput(attempt.action_id, prompt, answer, attempt.hints_used, source_refs),
                evidence_type,
            )
            return {"id": attempt_id}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "attempt.record", payload, mutation, self.clock
            )
        return self.result(ctx, made["id"])

    def result(self, ctx: OwnerContext, attempt_id: str) -> AttemptResult:
        view = self.get_attempt(ctx, attempt_id)
        latest = view["feedback"][-1]["text"] if view["feedback"] else None
        repair = view["repair"]["id"] if view["repair"] else None
        return AttemptResult(view["id"], view["evidence_type"], latest, repair)

    def get_attempt(self, ctx: OwnerContext, attempt_id: str) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM attempts WHERE id = ? AND owner_id = ?", (attempt_id, ctx.owner_id)
            ).fetchone()
            if row is None:
                raise not_found("attempt")
            return self._view(conn, ctx, row)

    def list_attempts(self, ctx: OwnerContext, workspace_id: str, limit: int = 50) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM attempts WHERE owner_id = ? AND workspace_id = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (ctx.owner_id, workspace_id, max(1, min(limit, 200))),
            ).fetchall()
            return [self._view(conn, ctx, row) for row in rows]

    def add_feedback(
        self,
        ctx: OwnerContext,
        attempt_id: str,
        text: str,
        *,
        rubric: str | None,
        origin: FeedbackOrigin,
        request_id: str,
        repair: dict | None = None,
    ) -> dict:
        """Feedback always names its attempt; model-graded feedback must show its rubric.

        A repair exercise proposed with feedback stays suggested until the owner accepts it,
        and an attempt has at most one repair proposal.
        """
        text = clean_text(text, "Feedback", MAX_FEEDBACK)
        if origin not in {"model", "owner", "rule"}:
            raise DomainError("invalid", f"Unknown feedback origin: {origin}.")
        if rubric is not None:
            rubric = clean_text(rubric, "The rubric", MAX_FEEDBACK)
        if origin == "model" and not rubric:
            raise DomainError("invalid", "Model-graded feedback must include the rubric it used.")
        if repair is not None:
            repair = {
                "title": clean_text(repair.get("title", ""), "The repair title", 200),
                "prompt": clean_text(repair.get("prompt", ""), "The repair prompt", MAX_PROMPT),
            }
        payload = {
            "attempt_id": attempt_id,
            "text": text,
            "rubric": rubric,
            "origin": origin,
            "repair": repair,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            feedback_id = insert_feedback(
                conn, ctx, self.clock, attempt_id, text, rubric, origin, repair
            )
            return {"id": feedback_id}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "attempt.feedback", payload, mutation, self.clock
            )
        with self.db.read() as conn:
            return self._feedback(conn, ctx, "id = ?", made["id"])[0]

    def list_repairs(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM repair_proposals WHERE owner_id = ? AND workspace_id = ?"
                " ORDER BY created_at, rowid",
                (ctx.owner_id, workspace_id),
            ).fetchall()
        return [_repair(row) for row in rows]

    def decide_repair(
        self, ctx: OwnerContext, repair_id: str, decision: str, request_id: str
    ) -> dict:
        target = {"accept": "accepted", "dismiss": "dismissed"}.get(decision)
        if target is None:
            raise DomainError("invalid", "Accept or dismiss a repair proposal.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT * FROM repair_proposals WHERE id = ? AND owner_id = ?",
                (repair_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("repair proposal")
            if row["state"] == target:
                return _repair(row)
            if row["state"] != "suggested":
                raise DomainError("conflict", f"This repair proposal was already {row['state']}.")
            conn.execute(
                "UPDATE repair_proposals SET state = ?, decided_at = ? WHERE id = ?",
                (target, stamp(self.clock.now()), repair_id),
            )
            return _repair(
                conn.execute("SELECT * FROM repair_proposals WHERE id = ?", (repair_id,)).fetchone()
            )

        payload = {"repair_id": repair_id, "decision": decision}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "repair.decide", payload, mutation, self.clock)

    def dispute(
        self, ctx: OwnerContext, target_kind: str, target_id: str, reason: str, request_id: str
    ) -> dict:
        """A dispute is kept as evidence alongside the grade it disputes."""
        if target_kind not in DISPUTABLE:
            raise DomainError("invalid", f"{target_kind} cannot be disputed here.")
        reason = clean_text(reason, "The reason", MAX_FEEDBACK)

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT attempt_id FROM attempt_feedback WHERE id = ? AND owner_id = ?",
                (target_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("feedback")
            dispute = {
                "id": uuid.uuid4().hex,
                "target_kind": target_kind,
                "target_id": target_id,
                "reason": reason,
                "created_at": stamp(self.clock.now()),
            }
            conn.execute(
                "INSERT INTO disputes (id, owner_id, target_kind, target_id, reason, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    dispute["id"],
                    ctx.owner_id,
                    target_kind,
                    target_id,
                    reason,
                    dispute["created_at"],
                ),
            )
            link(
                conn,
                ctx,
                ("dispute", dispute["id"]),
                (target_kind, target_id),
                "disputes",
                self.clock,
            )
            link(
                conn,
                ctx,
                ("dispute", dispute["id"]),
                ("attempt", row["attempt_id"]),
                "evidence_for",
                self.clock,
            )
            return dispute

        payload = {"target_kind": target_kind, "target_id": target_id, "reason": reason}
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "dispute.create", payload, mutation, self.clock
            )

    def signal(
        self, ctx: OwnerContext, target_kind: str, target_id: str, useful: bool, request_id: str
    ) -> dict:
        """The one-tap useful / not useful signal. The latest tap for a target stands."""
        if target_kind not in SIGNAL_KINDS:
            raise DomainError("invalid", f"{target_kind} does not take a usefulness signal.")
        target_id = clean_text(target_id, "The target", 200)

        def mutation(conn: sqlite3.Connection) -> dict:
            if refs.exists(conn, ctx, {"kind": target_kind, "id": target_id}) is False:
                raise not_found(target_kind.replace("_", " "))
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO usefulness_signals (owner_id, target_kind, target_id, useful,"
                " updated_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(owner_id, target_kind,"
                " target_id) DO UPDATE SET useful = excluded.useful,"
                " updated_at = excluded.updated_at",
                (ctx.owner_id, target_kind, target_id, int(bool(useful)), now),
            )
            return {"target_kind": target_kind, "target_id": target_id, "useful": bool(useful)}

        payload = {"target_kind": target_kind, "target_id": target_id, "useful": bool(useful)}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "signal.set", payload, mutation, self.clock)

    def signals(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT target_kind, target_id, useful, updated_at FROM usefulness_signals"
                " WHERE owner_id = ? ORDER BY updated_at, target_kind, target_id",
                (ctx.owner_id,),
            ).fetchall()
        return [{**dict(row), "useful": bool(row["useful"])} for row in rows]

    def _view(self, conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row) -> dict:
        repair = conn.execute(
            "SELECT * FROM repair_proposals WHERE attempt_id = ? AND owner_id = ?",
            (row["id"], ctx.owner_id),
        ).fetchone()
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "study_session_id": row["study_session_id"],
            "action_id": row["action_id"],
            "prompt": row["prompt"],
            "answer": row["answer"],
            "hints_used": row["hints_used"],
            "evidence_type": row["evidence_type"],
            "source_refs": refs.annotate(conn, ctx, json.loads(row["source_refs_json"])),
            "created_at": row["created_at"],
            # V3 task D4: an improved answer points at the one it improves.
            "revises_id": row["revises_id"],
            "revised_by": [
                r["id"]
                for r in conn.execute(
                    "SELECT id FROM attempts WHERE revises_id = ? AND owner_id = ?"
                    " ORDER BY created_at, rowid",
                    (row["id"], ctx.owner_id),
                )
            ],
            "feedback": self._feedback(conn, ctx, "attempt_id = ?", row["id"]),
            "repair": _repair(repair) if repair else None,
        }

    @staticmethod
    def _feedback(
        conn: sqlite3.Connection, ctx: OwnerContext, where: str, value: str
    ) -> list[dict]:
        assert where in {"id = ?", "attempt_id = ?"}
        rows = conn.execute(
            f"SELECT * FROM attempt_feedback WHERE owner_id = ? AND {where}"
            " ORDER BY created_at, rowid",
            (ctx.owner_id, value),
        ).fetchall()
        out = []
        for row in rows:
            disputes = conn.execute(
                "SELECT id, reason, created_at FROM disputes WHERE owner_id = ?"
                " AND target_kind = 'attempt_feedback' AND target_id = ? ORDER BY created_at",
                (ctx.owner_id, row["id"]),
            ).fetchall()
            out.append(
                {
                    "id": row["id"],
                    "attempt_id": row["attempt_id"],
                    "text": row["text"],
                    "rubric": row["rubric"],
                    "origin": row["origin"],
                    "created_at": row["created_at"],
                    "disputed": bool(disputes),
                    "disputes": [dict(d) for d in disputes],
                }
            )
        return out


def insert_attempt(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    workspace_id: str,
    study_session_id: str | None,
    attempt: AttemptInput,
    evidence_type: str,
) -> str:
    """Store a validated attempt inside the caller's write transaction."""
    if attempt.action_id is not None:
        # An attempt may only count toward the owner's own action in the same workspace.
        found = conn.execute(
            "SELECT 1 FROM actions WHERE id = ? AND owner_id = ? AND workspace_id = ?",
            (attempt.action_id, ctx.owner_id, workspace_id),
        ).fetchone()
        if found is None:
            raise not_found("action")
    attempt_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO attempts (id, owner_id, workspace_id, study_session_id, action_id,"
        " prompt, answer, hints_used, evidence_type, source_refs_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            attempt_id,
            ctx.owner_id,
            workspace_id,
            study_session_id,
            attempt.action_id,
            attempt.prompt,
            attempt.answer,
            attempt.hints_used,
            evidence_type,
            json.dumps(attempt.source_refs),
            stamp(clock.now()),
        ),
    )
    for ref in attempt.source_refs:
        link(conn, ctx, ("attempt", attempt_id), (ref["kind"], ref["id"]), "cites", clock)
    return attempt_id


def insert_feedback(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    attempt_id: str,
    text: str,
    rubric: str | None,
    origin: str,
    repair: dict | None = None,
) -> str:
    """Store feedback (and at most one repair proposal) inside the caller's transaction."""
    attempt = conn.execute(
        "SELECT workspace_id FROM attempts WHERE id = ? AND owner_id = ?",
        (attempt_id, ctx.owner_id),
    ).fetchone()
    if attempt is None:
        raise not_found("attempt")
    now = stamp(clock.now())
    feedback_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO attempt_feedback (id, owner_id, attempt_id, text, rubric, origin,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (feedback_id, ctx.owner_id, attempt_id, text, rubric, origin, now),
    )
    link(conn, ctx, ("attempt_feedback", feedback_id), ("attempt", attempt_id), "about", clock)
    if repair is not None:
        conn.execute(
            "INSERT OR IGNORE INTO repair_proposals (id, owner_id, workspace_id,"
            " attempt_id, feedback_id, title, prompt, state, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'suggested', ?)",
            (
                uuid.uuid4().hex,
                ctx.owner_id,
                attempt["workspace_id"],
                attempt_id,
                feedback_id,
                repair["title"],
                repair["prompt"],
                now,
            ),
        )
    return feedback_id


def _repair(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "attempt_id": row["attempt_id"],
        "feedback_id": row["feedback_id"],
        "title": row["title"],
        "prompt": row["prompt"],
        "state": row["state"],
        "created_at": row["created_at"],
        "decided_at": row["decided_at"],
    }


def _owned(table: str) -> refs.Resolver:
    def resolve(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
        return (
            conn.execute(
                f"SELECT 1 FROM {table} WHERE id = ? AND owner_id = ?", (ref["id"], ctx.owner_id)
            ).fetchone()
            is not None
        )

    return resolve


refs.register("attempt", _owned("attempts"))
refs.register("attempt_feedback", _owned("attempt_feedback"))
refs.register("repair", _owned("repair_proposals"))
