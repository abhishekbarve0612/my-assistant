"""Recall items: a few questions that come back at growing intervals.

The assistant proposes 1 to 5 items after a study guide, note review, or attempt; nothing is
scheduled until the owner accepts an item. An accepted item is due the next local day. Due
dates are the owner's local dates.

The next gap comes from the FSRS memory model (learning/fsrs.py, whole-app plan R2): each
answer is graded (wrong, hard for partly right, a hint or not sure, good, easy when sure),
and the item's whole review history is replayed to estimate how stable the memory is. The
item comes back when the chance of remembering it falls to about 90%, so a right answer
after a long gap pushes it much further than one after a short gap, and wrong comes back the
next day. Gaps stay between 1 and 120 days. A pinned item keeps its gap whatever the result.
Each due item says why it is due (`why`), with the estimated chance of remembering it.

V3's fixed ladder (`next_gap`: 1, 3, 7, 21, 60, 120 days) is kept for reference and for the
rare caller that has no history to replay.
The daily plan's review slot still takes at most a few items a day, oldest first, so a
backlog spreads over the following days instead of landing on one.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, timedelta

from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, owner_today, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.learning import fsrs
from assistant.learning.models import RecallItem

INTERVALS = (1, 3, 7, 21, 60, 120)
MAX_GAP = INTERVALS[-1]
MAX_PROPOSED = 5
ORIGIN_KINDS = {"study_guide", "note_review", "attempt", "source", "my_note"}
RESULTS = ("right", "partly", "wrong")
CONFIDENCE = ("low", "ok", "high")
RESULT_WORDS = {"right": "right", "partly": "partly right", "wrong": "wrong"}


def next_gap(current: int, result: str, hints: int = 0, confidence: str = "ok") -> int:
    """The next gap in days. The same history always gives the same gap."""
    if result == "wrong":
        return 1
    if result == "right" and hints:
        gap = current // 2
    elif result == "right":
        gap = next((step for step in INTERVALS if step > current), MAX_GAP)
    else:  # partly right
        gap = current
    if confidence == "low":
        gap = round(gap * 0.7)
    return max(1, min(MAX_GAP, gap))


def next_interval(current: int, passed: bool) -> int:
    """V1's two-button result: remembered (right) or not yet (wrong)."""
    return next_gap(current, "right" if passed else "wrong")


def _item(row: sqlite3.Row, why: str = "") -> RecallItem:
    return RecallItem(
        id=row["id"],
        question=row["question"],
        answer_hint=row["answer_hint"],
        origin=json.loads(row["origin_json"]),
        interval_days=row["interval_days"],
        due_on=row["due_on"],
        state=row["state"],
        workspace_id=row["workspace_id"],
        pinned=bool(row["pinned"]),
        retired=row["retired_at"] is not None,
        why=why,
    )


def why(conn: sqlite3.Connection, row: sqlite3.Row, today: date) -> str:
    """One line on why the item is due, from its stored history."""
    if row["state"] != "active" or row["due_on"] is None:
        return ""
    last = conn.execute(
        "SELECT * FROM recall_reviews WHERE item_id = ? ORDER BY id DESC LIMIT 1", (row["id"],)
    ).fetchone()
    if last is None:
        line = "New: first review since you kept it"
    else:
        result = last["result"] or ("right" if last["passed"] else "wrong")
        words = RESULT_WORDS[result]
        if result == "right" and last["hints"]:
            words = "right with a hint"
        ago = (today - date.fromisoformat(last["reviewed_on"])).days
        when = "today" if ago == 0 else "yesterday" if ago == 1 else f"{ago} days ago"
        line = f"Last answered {words} {when}"
        if last["confidence"] == "low":
            line += ", not sure of it"
        memory = memory_of(conn, row["id"])
        if memory is not None and ago > 0:
            chance = fsrs.percent(memory.retrievability(today))
            line += f"; about {chance}% chance you'd remember it now"
    if row["pinned"]:
        days = row["interval_days"]
        line += f"; pinned at {days} {'day' if days == 1 else 'days'}"
    if row["due_on"] < today.isoformat():
        line += f"; waiting since {row['due_on']}"
    return line + "."


class RecallService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def propose(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        items: list[dict],
        origin: dict,
        request_id: str,
    ) -> list[RecallItem]:
        if not 1 <= len(items) <= MAX_PROPOSED:
            raise DomainError("invalid", f"Propose 1 to {MAX_PROPOSED} recall questions.")
        cleaned = [
            {
                "question": clean_text(item.get("question", ""), "A question", 500),
                "answer_hint": clean_text(
                    item.get("answer_hint", ""), "An answer hint", 500, required=False
                ),
            }
            for item in items
        ]
        (origin,) = refs.clean([origin])
        if origin["kind"] not in ORIGIN_KINDS:
            raise DomainError("invalid", f"Recall items cannot come from {origin['kind']}.")
        payload = {"workspace_id": workspace_id, "items": cleaned, "origin": origin}

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            return {"ids": insert_proposals(conn, ctx, self.clock, workspace_id, cleaned, origin)}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "recall.propose", payload, mutation, self.clock
            )
        return [self.get(ctx, item_id) for item_id in made["ids"]]

    def get(self, ctx: OwnerContext, item_id: str) -> RecallItem:
        with self.db.read() as conn:
            row = self._row(conn, ctx, item_id)
            return _item(row, why(conn, row, owner_today(conn, ctx, self.clock)))

    def list(
        self, ctx: OwnerContext, workspace_id: str, state: str | None = None
    ) -> list[RecallItem]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
                " AND (? IS NULL OR state = ?) ORDER BY created_at, rowid",
                (ctx.owner_id, workspace_id, state, state),
            ).fetchall()
            today = owner_today(conn, ctx, self.clock)
            return [_item(row, why(conn, row, today)) for row in rows]

    def accept(self, ctx: OwnerContext, item_id: str, request_id: str) -> RecallItem:
        return self._decide(ctx, item_id, "active", request_id)

    def dismiss(self, ctx: OwnerContext, item_id: str, request_id: str) -> RecallItem:
        return self._decide(ctx, item_id, "dismissed", request_id)

    def _decide(self, ctx: OwnerContext, item_id: str, target: str, request_id: str) -> RecallItem:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._row(conn, ctx, item_id)
            if row["state"] == target:
                return _item(row).to_json()
            if row["state"] != "proposed":
                raise DomainError("conflict", f"This recall item is already {row['state']}.")
            due = None
            if target == "active":
                due = owner_today(conn, ctx, self.clock) + timedelta(days=INTERVALS[0])
                due = due.isoformat()
            conn.execute(
                "UPDATE recall_items SET state = ?, interval_days = ?, due_on = ?, updated_at = ?"
                " WHERE id = ?",
                (target, INTERVALS[0], due, stamp(self.clock.now()), item_id),
            )
            return _item(self._row(conn, ctx, item_id)).to_json()

        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, f"recall.{target}", {"id": item_id}, mutation, self.clock
            )
        return RecallItem(**done)

    def due(
        self, ctx: OwnerContext, workspace_id: str | None = None, limit: int = 20
    ) -> list[RecallItem]:
        """Accepted items due on or before the owner's local today, oldest first."""
        with self.db.read() as conn:
            if workspace_id is not None:
                require_workspace(conn, ctx, workspace_id)
            today = owner_today(conn, ctx, self.clock).isoformat()
            rows = conn.execute(
                "SELECT r.* FROM recall_items r JOIN workspaces w ON w.id = r.workspace_id"
                " WHERE r.owner_id = ? AND r.state = 'active' AND r.due_on <= ?"
                " AND w.archived_at IS NULL AND (? IS NULL OR r.workspace_id = ?)"
                " ORDER BY r.due_on, r.created_at, r.rowid LIMIT ?",
                (ctx.owner_id, today, workspace_id, workspace_id, max(1, min(limit, 100))),
            ).fetchall()
            local = owner_today(conn, ctx, self.clock)
            return [_item(row, why(conn, row, local)) for row in rows]

    def due_on(self, ctx: OwnerContext, workspace_id: str, local_date: str) -> list[dict]:
        """Items due on or before a given local date (the daily plan's review slot)."""
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
                " AND state = 'active' AND due_on <= ? ORDER BY due_on, created_at, rowid",
                (ctx.owner_id, workspace_id, local_date),
            ).fetchall()
        return [_item(row).to_json() for row in rows]

    def record_result(
        self,
        ctx: OwnerContext,
        item_id: str,
        passed: bool | None,
        request_id: str,
        *,
        result: str | None = None,
        hints: int = 0,
        confidence: str = "ok",
    ) -> RecallItem:
        """How the answer went: `result` (right, partly or wrong), or V1's `passed`."""
        if result is None:
            if passed is None:
                raise DomainError("invalid", "Say how the answer went.")
            result = "right" if passed else "wrong"
        if result not in RESULTS:
            raise DomainError("invalid", f"Result must be one of {', '.join(RESULTS)}.")
        if confidence not in CONFIDENCE:
            raise DomainError("invalid", f"Confidence must be one of {', '.join(CONFIDENCE)}.")
        if not 0 <= hints <= 10:
            raise DomainError("invalid", "Hints must be between 0 and 10.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._row(conn, ctx, item_id)
            if row["state"] != "active":
                raise DomainError("conflict", "Only an accepted recall item can be reviewed.")
            today = owner_today(conn, ctx, self.clock)
            before = row["interval_days"]
            if row["pinned"]:
                after = before
            else:
                g = fsrs.grade(result, hints, confidence)
                memory = fsrs.replay(_history(conn, item_id) + [(today, g)])
                # A wrong answer comes back the next day, like a relearning step.
                after = 1 if g == fsrs.AGAIN else fsrs.interval(memory, MAX_GAP)
            self._schedule(conn, item_id, after, today)
            conn.execute(
                "INSERT INTO recall_reviews (owner_id, item_id, passed, interval_before,"
                " interval_after, reviewed_on, created_at, result, hints, confidence)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ctx.owner_id, item_id, int(result == "right"), before, after,
                    today.isoformat(), stamp(self.clock.now()), result, hints, confidence,
                ),
            )  # fmt: skip
            row = self._row(conn, ctx, item_id)
            return _item(row, why(conn, row, today)).to_json()

        payload = {"id": item_id, "result": result, "hints": hints, "confidence": confidence}
        with self.db.write() as conn:
            done = apply_once(conn, ctx, request_id, "recall.result", payload, mutation, self.clock)
        return RecallItem(**done)

    def pin(self, ctx: OwnerContext, item_id: str, pinned: bool, request_id: str) -> RecallItem:
        """A pinned item keeps its gap whatever the result."""

        def change(conn: sqlite3.Connection, row: sqlite3.Row, today: date) -> None:
            conn.execute(
                "UPDATE recall_items SET pinned = ?, updated_at = ? WHERE id = ?",
                (int(pinned), stamp(self.clock.now()), item_id),
            )

        return self._control(ctx, item_id, f"recall.pin.{int(pinned)}", change, request_id)

    def slow_down(self, ctx: OwnerContext, item_id: str, request_id: str) -> RecallItem:
        """Half as often again: the gap grows by half and counts from today."""

        def change(conn: sqlite3.Connection, row: sqlite3.Row, today: date) -> None:
            gap = max(2, min(MAX_GAP, round(row["interval_days"] * 1.5)))
            self._schedule(conn, item_id, gap, today)

        return self._control(ctx, item_id, "recall.slow_down", change, request_id)

    def retire(self, ctx: OwnerContext, item_id: str, request_id: str) -> RecallItem:
        """He knows it well enough: it stops coming back, and its history stays."""

        def change(conn: sqlite3.Connection, row: sqlite3.Row, today: date) -> None:
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE recall_items SET state = 'dismissed', due_on = NULL, retired_at = ?,"
                " updated_at = ? WHERE id = ?",
                (now, now, item_id),
            )

        return self._control(ctx, item_id, "recall.retire", change, request_id)

    def _control(self, ctx, item_id: str, operation: str, change, request_id: str) -> RecallItem:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._row(conn, ctx, item_id)
            if row["state"] != "active":
                raise DomainError("conflict", "Only an accepted recall item can be changed.")
            today = owner_today(conn, ctx, self.clock)
            change(conn, row, today)
            row = self._row(conn, ctx, item_id)
            return _item(row, why(conn, row, today)).to_json()

        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, operation, {"id": item_id}, mutation, self.clock
            )
        return RecallItem(**done)

    def _schedule(self, conn: sqlite3.Connection, item_id: str, gap: int, today: date) -> None:
        conn.execute(
            "UPDATE recall_items SET interval_days = ?, due_on = ?, updated_at = ? WHERE id = ?",
            (gap, (today + timedelta(days=gap)).isoformat(), stamp(self.clock.now()), item_id),
        )

    @staticmethod
    def _row(conn: sqlite3.Connection, ctx: OwnerContext, item_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM recall_items WHERE id = ? AND owner_id = ?", (item_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("recall item")
        return row


def _history(conn: sqlite3.Connection, item_id: str) -> list[tuple[date, int]]:
    """The item's reviews as (day, FSRS grade), oldest first."""
    rows = conn.execute(
        "SELECT reviewed_on, result, passed, hints, confidence FROM recall_reviews"
        " WHERE item_id = ? ORDER BY id",
        (item_id,),
    ).fetchall()
    return [
        (
            date.fromisoformat(r["reviewed_on"]),
            fsrs.grade(
                r["result"] or ("right" if r["passed"] else "wrong"),
                r["hints"] or 0,
                r["confidence"] or "ok",
            ),
        )
        for r in rows
    ]


def memory_of(conn: sqlite3.Connection, item_id: str) -> fsrs.Memory | None:
    """The item's FSRS memory from its review history, or None before its first review."""
    return fsrs.replay(_history(conn, item_id))


def insert_proposals(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    workspace_id: str,
    items: list[dict],
    origin: dict,
) -> list[str]:
    """Store proposed items ({question, answer_hint}) inside the caller's transaction."""
    now = stamp(clock.now())
    ids = []
    for item in items[:MAX_PROPOSED]:
        item_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO recall_items (id, owner_id, workspace_id, question, answer_hint,"
            " origin_json, interval_days, due_on, state, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'proposed', ?, ?)",
            (
                item_id,
                ctx.owner_id,
                workspace_id,
                item["question"],
                item["answer_hint"],
                json.dumps(origin),
                INTERVALS[0],
                now,
                now,
            ),
        )
        ids.append(item_id)
    return ids


def queue_missed(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    workspace_id: str,
    question: str,
    answer_hint: str,
    origin: dict,
    result: str,
) -> str | None:
    """A question he just missed in a drill comes back in tomorrow's warm-up.

    He asked to be drilled and got this one wrong or partly right, so it is scheduled at once
    (no proposal to accept), with today's miss as its first review: the memory model then
    counts it weak and the warm-up puts it near the front. Asking the same question again
    in the same subject adds nothing new. Returns the new item's id, or None.
    """
    question = question.strip()[:1000]
    if not question or conn.execute(
        "SELECT 1 FROM recall_items WHERE owner_id = ? AND workspace_id = ? AND question = ?"
        " AND state != 'dismissed'",
        (ctx.owner_id, workspace_id, question),
    ).fetchone():
        return None
    today = owner_today(conn, ctx, clock)
    now = stamp(clock.now())
    item_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO recall_items (id, owner_id, workspace_id, question, answer_hint,"
        " origin_json, interval_days, due_on, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, 1, ?, 'active', ?, ?)",
        (item_id, ctx.owner_id, workspace_id, question, answer_hint.strip()[:2000] or "-",
         json.dumps(origin), (today + timedelta(days=1)).isoformat(), now, now),
    )  # fmt: skip
    conn.execute(
        "INSERT INTO recall_reviews (owner_id, item_id, passed, interval_before,"
        " interval_after, reviewed_on, created_at, result, hints, confidence)"
        " VALUES (?, ?, 0, 1, 1, ?, ?, ?, 0, 'ok')",
        (ctx.owner_id, item_id, today.isoformat(), now,
         "partly" if result == "partly" else "wrong"),
    )  # fmt: skip
    return item_id


def _resolve(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM recall_items WHERE id = ? AND owner_id = ? AND state != 'dismissed'",
            (ref["id"], ctx.owner_id),
        ).fetchone()
        is not None
    )


refs.register("recall_item", _resolve)
