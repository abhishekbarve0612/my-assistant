"""The decision journal (V3 task D3): learning, career and project choices, kept with the
assumptions behind them and reviewed later.

A decision can only be saved with at least one assumption written down, the options he
weighed, and the one he chose. A review date becomes his own to-do, due that morning, so the
reminder machinery delivers it like any other. Reviewing records what happened next to what
he expected, and which assumptions held; it also completes the review to-do.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, owner_today, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

MAX_QUESTION = 300
MAX_ITEM = 300
MAX_ITEMS = 8
MAX_TEXT = 1_000
REVIEW_AT = time(9, 0)
MAX_REVIEW_DAYS = 366


class Decisions:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def create(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        request_id: str,
        *,
        question: str,
        assumptions: list[str],
        options: list[str],
        chosen: str,
        experiment: str = "",
        expected: str = "",
        review_on: str | None = None,
        thread_id: str | None = None,
    ) -> dict:
        question = clean_text(question, "The question", MAX_QUESTION)
        assumptions = _items(assumptions, "assumption")
        options = _items(options, "option")
        chosen = clean_text(chosen, "The choice", MAX_ITEM)
        if chosen not in options:
            raise DomainError("invalid", "The choice must be one of the options.")
        experiment = clean_text(experiment, "The experiment", MAX_TEXT, required=False)
        expected = clean_text(expected, "What you expect", MAX_TEXT, required=False)
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            today = owner_today(conn, ctx, self.clock)
            zone = conn.execute(
                "SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)
            ).fetchone()["timezone"]
            if thread_id is not None:
                found = conn.execute(
                    "SELECT 1 FROM threads WHERE id = ? AND owner_id = ? AND workspace_id = ?",
                    (thread_id, ctx.owner_id, workspace_id),
                ).fetchone()
                if found is None:
                    raise not_found("thread")
        due = None
        if review_on is not None:
            try:
                day = date.fromisoformat(review_on)
            except ValueError:
                raise DomainError("invalid", "The review date must be YYYY-MM-DD.") from None
            if not today < day <= today + timedelta(days=MAX_REVIEW_DAYS):
                raise DomainError("invalid", "Choose a review date within the next year.")
            due = datetime.combine(day, REVIEW_AT, ZoneInfo(zone))
        payload = {
            "workspace_id": workspace_id, "question": question, "assumptions": assumptions,
            "options": options, "chosen": chosen, "experiment": experiment, "expected": expected,
            "review_on": review_on, "thread_id": thread_id,
        }  # fmt: skip
        action_id = None
        if due is not None:
            draft = ActionDraft(
                kind="todo",
                goal_id=None,
                title=f"Review your decision: {question}"[:200],
                reason="You set this review date in your decision journal.",
                minutes=10,
                finish_condition="Wrote down what happened and which assumptions held.",
                smaller_version=None,
                origin_message_id=None,
                due_at=due,
            )
            action_id = CoachingService(self.db, self.clock).create(
                ctx, workspace_id, draft, f"{request_id}:review"
            )["id"]

        def mutation(conn: sqlite3.Connection) -> dict:
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO decisions (id, owner_id, workspace_id, thread_id, question,"
                " assumptions_json, options_json, chosen, experiment, expected, review_on,"
                " review_action_id, state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'decided', ?, ?)",
                (
                    new_id, ctx.owner_id, workspace_id, thread_id, question,
                    json.dumps(assumptions), json.dumps(options), chosen, experiment, expected,
                    review_on, action_id, now, now,
                ),
            )  # fmt: skip
            return {"id": new_id}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "decision.create", payload, mutation, self.clock
            )
            return _json(_row(conn, ctx, made["id"]))

    def review(
        self,
        ctx: OwnerContext,
        decision_id: str,
        outcome: str,
        assumptions_held: list[bool],
        request_id: str,
    ) -> dict:
        """What happened, next to what he expected, and which assumptions held."""
        outcome = clean_text(outcome, "What happened", MAX_TEXT)
        with self.db.read() as conn:
            row = _row(conn, ctx, decision_id)
        if len(assumptions_held) != len(json.loads(row["assumptions_json"])):
            raise DomainError("invalid", "Say for each assumption whether it held.")

        def mutation(conn: sqlite3.Connection) -> dict:
            current = _row(conn, ctx, decision_id)
            if current["state"] == "reviewed":
                raise DomainError("conflict", "This decision is already reviewed.")
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE decisions SET state = 'reviewed', outcome = ?, assumptions_held_json = ?,"
                " reviewed_at = ?, updated_at = ? WHERE id = ?",
                (outcome, json.dumps([bool(v) for v in assumptions_held]), now, now, decision_id),
            )
            return {}

        payload = {"id": decision_id, "outcome": outcome, "held": assumptions_held}
        with self.db.write() as conn:
            apply_once(conn, ctx, request_id, "decision.review", payload, mutation, self.clock)
        if row["review_action_id"]:
            coaching = CoachingService(self.db, self.clock)
            try:
                action = coaching.get_action(ctx, row["review_action_id"])
                if action["state"] in ("accepted", "in_progress"):
                    coaching.transition(
                        ctx, action["id"], "completed", action["revision"], f"{request_id}:done"
                    )
            except DomainError:
                pass  # he may have dropped or deleted the to-do already
        return self.get(ctx, decision_id)

    def get(self, ctx: OwnerContext, decision_id: str) -> dict:
        with self.db.read() as conn:
            return _json(_row(conn, ctx, decision_id))

    def list(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM decisions WHERE owner_id = ? AND workspace_id = ?"
                " ORDER BY created_at DESC, rowid DESC",
                (ctx.owner_id, workspace_id),
            ).fetchall()
            return [_json(row) for row in rows]


def _items(values: list[str], label: str) -> list[str]:
    if not isinstance(values, list):
        raise DomainError("invalid", f"List the {label}s.")
    cleaned = [clean_text(v, f"An {label}" if label[0] in "ao" else f"A {label}", MAX_ITEM)
               for v in values if isinstance(v, str) and v.strip()]  # fmt: skip
    if not cleaned:
        raise DomainError("invalid", f"Write down at least one {label}.")
    if len(cleaned) > MAX_ITEMS:
        raise DomainError("invalid", f"List at most {MAX_ITEMS} {label}s.")
    return cleaned


def _row(conn: sqlite3.Connection, ctx: OwnerContext, decision_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM decisions WHERE id = ? AND owner_id = ?", (decision_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("decision")
    return row


def _json(row: sqlite3.Row) -> dict:
    assumptions = json.loads(row["assumptions_json"])
    held = json.loads(row["assumptions_held_json"]) if row["assumptions_held_json"] else None
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "thread_id": row["thread_id"],
        "question": row["question"],
        "assumptions": [
            {"text": text, "held": held[i] if held else None} for i, text in enumerate(assumptions)
        ],
        "options": json.loads(row["options_json"]),
        "chosen": row["chosen"],
        "experiment": row["experiment"],
        "expected": row["expected"],
        "review_on": row["review_on"],
        "review_action_id": row["review_action_id"],
        "outcome": row["outcome"],
        "state": row["state"],
        "created_at": row["created_at"],
        "reviewed_at": row["reviewed_at"],
    }


def _exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM decisions WHERE id = ? AND owner_id = ?", (ref["id"], ctx.owner_id)
        ).fetchone()
        is not None
    )


refs.register("decision", _exists)
