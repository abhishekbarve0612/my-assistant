"""The weekly check-in: one short look back across learning and personal goals.

It is made once per local week (Monday to Sunday in the owner's timezone). The summary is
deterministic: what got done, what was dropped, and which goals have open work. Goal
changes it proposes stay suggestions until the owner accepts them. With a live model, a
`word_week` job adds a short note in the assistant's own words (agent/jobs.py).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.coaching.service import apply_goal_transition, owner_timezone
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

WORD_WEEK = "word_week"


class WeeklyCheckIns:
    def __init__(self, db: Database, clock: Clock, jobs=None) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs  # JobService; None leaves the check-in without a worded note

    def create(self, ctx: OwnerContext, request_id: str) -> dict:
        """This week's check-in. Asking again in the same week returns the same one."""
        with self.db.write() as conn:
            timezone = owner_timezone(conn, ctx)
            today = self.clock.local_date(timezone)
            week_start = today - timedelta(days=today.weekday())
            existing = conn.execute(
                "SELECT id FROM weekly_checkins WHERE owner_id = ? AND week_start = ?",
                (ctx.owner_id, week_start.isoformat()),
            ).fetchone()
            if existing is not None:
                return _load(conn, ctx, existing["id"])

            def mutation(conn: sqlite3.Connection) -> dict:
                zone = ZoneInfo(timezone)
                start = datetime.combine(week_start, time(), zone)
                end = start + timedelta(days=7)
                return self._make(conn, ctx, week_start.isoformat(), stamp(start), stamp(end))

            payload = {"week_start": week_start.isoformat()}
            made = apply_once(
                conn, ctx, request_id, "weekly_checkin.create", payload, mutation, self.clock
            )
        if self.jobs is not None:
            self.jobs.enqueue(
                ctx, None, WORD_WEEK, {"checkin_id": made["id"]}, f"word_week:{made['id']}"
            )
        return made

    def get(self, ctx: OwnerContext, checkin_id: str) -> dict:
        with self.db.read() as conn:
            return _load(conn, ctx, checkin_id)

    def accept_proposal(
        self, ctx: OwnerContext, checkin_id: str, proposal_id: str, request_id: str
    ) -> dict:
        return self._decide(ctx, checkin_id, proposal_id, "accepted", request_id)

    def decline_proposal(
        self, ctx: OwnerContext, checkin_id: str, proposal_id: str, request_id: str
    ) -> dict:
        return self._decide(ctx, checkin_id, proposal_id, "declined", request_id)

    def _decide(
        self, ctx: OwnerContext, checkin_id: str, proposal_id: str, state: str, request_id: str
    ) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT * FROM checkin_proposals WHERE id = ? AND checkin_id = ? AND owner_id = ?",
                (proposal_id, checkin_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That proposal was not found.")
            if row["state"] != "suggested":
                raise DomainError("conflict", f"This proposal was already {row['state']}.")
            if state == "accepted":
                apply_goal_transition(conn, ctx, row["goal_id"], row["change"], None, self.clock)
            conn.execute(
                "UPDATE checkin_proposals SET state = ?, decided_at = ? WHERE id = ?",
                (state, stamp(self.clock.now()), proposal_id),
            )
            return _proposal_json(
                conn.execute(
                    "SELECT * FROM checkin_proposals WHERE id = ?", (proposal_id,)
                ).fetchone()
            )

        payload = {"checkin_id": checkin_id, "proposal_id": proposal_id, "state": state}
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "weekly_checkin.decide", payload, mutation, self.clock
            )

    def _make(
        self, conn: sqlite3.Connection, ctx: OwnerContext, week_start: str, start: str, end: str
    ) -> dict:
        finished = conn.execute(
            "SELECT a.goal_id, a.title, t.to_state FROM action_transitions t"
            " JOIN actions a ON a.id = t.action_id"
            " WHERE t.owner_id = ? AND t.at >= ? AND t.at < ?"
            " AND t.to_state IN ('completed', 'dropped') ORDER BY t.at, t.id",
            (ctx.owner_id, start, end),
        ).fetchall()
        goals = conn.execute(
            "SELECT id, title, personal, state FROM goals WHERE owner_id = ?"
            " ORDER BY created_at, id",
            (ctx.owner_id,),
        ).fetchall()
        open_goals = {
            row["goal_id"]
            for row in conn.execute(
                "SELECT DISTINCT goal_id FROM actions WHERE owner_id = ?"
                " AND state IN ('accepted', 'in_progress') AND goal_id IS NOT NULL",
                (ctx.owner_id,),
            )
        }

        def titles(goal_id: str | None, state: str) -> list[str]:
            return [
                row["title"]
                for row in finished
                if row["goal_id"] == goal_id and row["to_state"] == state
            ]

        summary_goals = []
        proposals = []
        for goal in goals:
            completed, dropped = titles(goal["id"], "completed"), titles(goal["id"], "dropped")
            if goal["state"] not in {"active", "paused"} and not completed and not dropped:
                continue
            summary_goals.append(
                {
                    "goal_id": goal["id"],
                    "title": goal["title"],
                    "personal": bool(goal["personal"]),
                    "state": goal["state"],
                    "completed": completed,
                    "dropped": dropped,
                }
            )
            if goal["state"] == "active" and dropped and not completed:
                proposals.append(
                    (
                        goal["id"],
                        "paused",
                        f"Nothing on this goal was finished this week and {len(dropped)} item(s)"
                        " were dropped. Pausing it, or choosing a smaller step, may fit better.",
                    )
                )
        todos = {"completed": titles(None, "completed"), "dropped": titles(None, "dropped")}
        summary = {
            "goals": summary_goals,
            "todos": todos,
            "focus": [g["id"] for g in goals if g["state"] == "active" and g["id"] in open_goals],
        }

        checkin_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO weekly_checkins (id, owner_id, week_start, summary_json, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (checkin_id, ctx.owner_id, week_start, json.dumps(summary), stamp(self.clock.now())),
        )
        for goal_id, change, reason in proposals:
            conn.execute(
                "INSERT INTO checkin_proposals (id, owner_id, checkin_id, goal_id, change, reason,"
                " state) VALUES (?, ?, ?, ?, ?, ?, 'suggested')",
                (uuid.uuid4().hex, ctx.owner_id, checkin_id, goal_id, change, reason),
            )
        return _load(conn, ctx, checkin_id)


def _proposal_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "goal_id": row["goal_id"],
        "change": row["change"],
        "reason": row["reason"],
        "state": row["state"],
        "decided_at": row["decided_at"],
    }


def _load(conn: sqlite3.Connection, ctx: OwnerContext, checkin_id: str) -> dict:
    row = conn.execute(
        "SELECT * FROM weekly_checkins WHERE id = ? AND owner_id = ?", (checkin_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That check-in was not found.")
    proposals = conn.execute(
        "SELECT * FROM checkin_proposals WHERE checkin_id = ? ORDER BY rowid", (checkin_id,)
    ).fetchall()
    return {
        "id": row["id"],
        "week_start": row["week_start"],
        "summary": json.loads(row["summary_json"]),
        "proposals": [_proposal_json(p) for p in proposals],
        "note": row["note"],
        "created_at": row["created_at"],
    }


def save_note(db: Database, ctx: OwnerContext, checkin_id: str, note: str) -> None:
    with db.write() as conn:
        conn.execute(
            "UPDATE weekly_checkins SET note = ? WHERE id = ? AND owner_id = ?",
            (note, checkin_id, ctx.owner_id),
        )
