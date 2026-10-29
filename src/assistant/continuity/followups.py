"""Follow-ups and session summaries (memory research R9, R7).

A **follow-up** is something with a date that he mentioned ("doctor on Thursday", "the Acme
interview on 5 Nov"). The session memory pass writes them (continuity/consolidation). On or after
the date, the next turn in that scope is given it once, so the mentor can ask how it went; the
Telegram morning plan lists the ones due today. Asking marks it `asked`; the next memory pass
closes it as `done` with the outcome he told, or he dismisses it. A follow-up is never asked
twice, and one that was not answered within FOLLOW_UP_DAYS of being asked lapses.

An **episode** is a session's summary, for finding a session again ("what did we do last
Tuesday?") before reading its messages. Week and month episodes roll sessions up (R11).

The owner's switches live in memory_settings: follow_ups, follow_ups_telegram and insights (the
weekly tidy-up's suggestions).
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import date, timedelta

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

FOLLOW_UP_DAYS = 7
SWITCHES = ("follow_ups", "follow_ups_telegram", "insights")
DUE_LIMIT = 2


def switches(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    row = conn.execute(
        "SELECT follow_ups, follow_ups_telegram, insights FROM memory_settings WHERE owner_id = ?",
        (ctx.owner_id,),
    ).fetchone()
    return {name: bool(row[name]) if row else True for name in SWITCHES}


def _follow_up(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "personal": bool(row["personal"]),
        "text": row["text"],
        "due_on": row["due_on"],
        "state": row["state"],
        "outcome": row["outcome"],
        "asked_at": row["asked_at"],
        "revision": row["revision"],
        "created_at": row["created_at"],
    }


def due(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    today: date,
    workspace_id: str | None,
    personal: bool,
    limit: int = DUE_LIMIT,
) -> list[dict]:
    """Open follow-ups due by today in this scope, oldest first. Personal ones only where
    personal records are allowed."""
    if not switches(conn, ctx)["follow_ups"]:
        return []
    rows = conn.execute(
        "SELECT * FROM follow_ups WHERE owner_id = ? AND state = 'open' AND due_on <= ?"
        " AND due_on >= ? AND (workspace_id IS ? OR (personal = 1 AND ?))"
        + ("" if personal else " AND personal = 0")
        + " ORDER BY due_on, created_at LIMIT ?",
        (ctx.owner_id, today.isoformat(), (today - timedelta(days=FOLLOW_UP_DAYS)).isoformat(),
         workspace_id, int(personal), limit),
    ).fetchall()  # fmt: skip
    return [_follow_up(r) for r in rows]


def mark_asked(conn: sqlite3.Connection, ids: list[str], clock: Clock) -> None:
    now = stamp(clock.now())
    for follow_up_id in ids:
        conn.execute(
            "UPDATE follow_ups SET state = 'asked', asked_at = ?, revision = ?, updated_at = ?"
            " WHERE id = ? AND state = 'open'",
            (now, uuid.uuid4().hex, now, follow_up_id),
        )


def lapse(conn: sqlite3.Connection, ctx: OwnerContext, today: date, clock: Clock) -> int:
    """Asked and never answered within a week, or never asked within a week of the date."""
    now = stamp(clock.now())
    cutoff = (today - timedelta(days=FOLLOW_UP_DAYS)).isoformat()
    cur = conn.execute(
        "UPDATE follow_ups SET state = 'dismissed', outcome = 'lapsed', revision = ?,"
        " updated_at = ? WHERE owner_id = ? AND state IN ('open', 'asked') AND due_on < ?",
        (uuid.uuid4().hex, now, ctx.owner_id, cutoff),
    )
    return cur.rowcount


def telegram_lines(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock) -> list[str]:
    """Follow-ups due today, for the Telegram morning plan (memory research D3). Only the
    owner's own chat gets them, and only when he left the switch on. Listing one here doesn't
    count as asking; the mentor still asks once in chat."""
    from assistant.continuity.scope import owner_today

    if not switches(conn, ctx)["follow_ups_telegram"]:
        return []
    today = owner_today(conn, ctx, clock)
    rows = conn.execute(
        "SELECT text FROM follow_ups WHERE owner_id = ? AND state = 'open' AND due_on = ?"
        " ORDER BY created_at LIMIT 3",
        (ctx.owner_id, today.isoformat()),
    ).fetchall()
    if not rows:
        return []
    return ["Today, you mentioned:", *(f"• {r['text']}" for r in rows)]


class FollowUpService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def list(self, ctx: OwnerContext, *, open_only: bool = True) -> list[dict]:
        states = "('open', 'asked')" if open_only else "('open', 'asked', 'done', 'dismissed')"
        with self.db.read() as conn:
            rows = conn.execute(
                f"SELECT * FROM follow_ups WHERE owner_id = ? AND state IN {states}"
                " ORDER BY due_on, created_at",
                (ctx.owner_id,),
            ).fetchall()
        return [_follow_up(r) for r in rows]

    def decide(self, ctx: OwnerContext, follow_up_id: str, state: str, outcome: str = "") -> dict:
        if state not in ("done", "dismissed"):
            raise DomainError("invalid", "A follow-up is done or dismissed.")
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT * FROM follow_ups WHERE id = ? AND owner_id = ?",
                (follow_up_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That follow-up was not found.")
            conn.execute(
                "UPDATE follow_ups SET state = ?, outcome = ?, revision = ?, updated_at = ?"
                " WHERE id = ?",
                (state, outcome.strip()[:300], uuid.uuid4().hex, now, follow_up_id),
            )
            return _follow_up(
                conn.execute("SELECT * FROM follow_ups WHERE id = ?", (follow_up_id,)).fetchone()
            )

    def switches(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return switches(conn, ctx)

    def set_switches(self, ctx: OwnerContext, changes: dict) -> dict:
        unknown = set(changes) - set(SWITCHES)
        if unknown:
            raise DomainError("invalid", f"Unknown memory switch: {sorted(unknown)[0]}.")
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO memory_settings (owner_id, updated_at) VALUES (?, ?)",
                (ctx.owner_id, now),
            )
            for name, value in changes.items():
                conn.execute(
                    f"UPDATE memory_settings SET {name} = ?, updated_at = ? WHERE owner_id = ?",
                    (int(bool(value)), now, ctx.owner_id),
                )
            return switches(conn, ctx)

    def episodes(
        self,
        ctx: OwnerContext,
        *,
        workspace_id: str | None = None,
        level: str | None = None,
        personal: bool = False,
        limit: int = 30,
    ) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM episodes WHERE owner_id = ? AND (? IS NULL OR workspace_id = ?)"
                " AND (? IS NULL OR level = ?)" + ("" if personal else " AND personal = 0")
                + " ORDER BY ends_on DESC, created_at DESC LIMIT ?",
                (ctx.owner_id, workspace_id, workspace_id, level, level, limit),
            ).fetchall()  # fmt: skip
        return [episode(r) for r in rows]


def episode(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "personal": bool(row["personal"]),
        "level": row["level"],
        "study_session_id": row["study_session_id"],
        "starts_on": row["starts_on"],
        "ends_on": row["ends_on"],
        "title": row["title"],
        "summary": row["summary"],
        "origin": row["origin"],
    }
