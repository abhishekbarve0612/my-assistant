"""Letters step 2: follow-through (letters design, "Follow-through (step 2)").

- A next step he accepted from a letter becomes a commitment, dated when he confirmed it.
- Once it is due it shows on Today with a check-in: done, partly, or didn't happen, plus his
  own words if he wants. What happened goes back into later letters' context pack, which is
  how "start small" turns into evidence over a few weeks.
- The assistant may write first, but only about a commitment he accepted: at most one such
  note a day, short, from the same correspondent, in the same letter. It is a fixed note
  (no model call, no cost) and can be turned off.
- If Telegram is linked, the morning message says a check-in is waiting, never letter text.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

log = logging.getLogger(__name__)

OUTCOMES = ("done", "partly", "skipped")
MAX_WORDS = 600
# The assistant writes first no earlier than this local hour, and only about steps that were
# due before today began.
FOLLOW_UP_FROM = time(9, 0)
FOLLOW_UP_WINDOW_DAYS = 7
OPEN_ACTION_STATES = ("suggested", "accepted", "in_progress", "deferred")


def record(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    letter_id: str,
    proposal_id: str,
    actions: list[dict],
    now: str,
) -> None:
    """Called in the same transaction that marks the P.S. used."""
    for action in actions:
        conn.execute(
            "INSERT OR IGNORE INTO letter_commitments (action_id, owner_id, letter_id,"
            " proposal_id, title, due_at, accepted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                action["id"],
                ctx.owner_id,
                letter_id,
                proposal_id,
                action["title"],
                action.get("due_at"),
                now,
            ),
        )


def settings_in(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    row = conn.execute(
        "SELECT follow_ups, telegram FROM letter_settings WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchone()
    if row is None:
        return {"follow_ups": True, "telegram": True}
    return {"follow_ups": bool(row["follow_ups"]), "telegram": bool(row["telegram"])}


def _timezone(conn: sqlite3.Connection, ctx: OwnerContext) -> ZoneInfo:
    row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
    try:
        return ZoneInfo((row["timezone"] if row else None) or "UTC")
    except Exception:  # noqa: BLE001 - a bad zone name falls back rather than failing
        return ZoneInfo("UTC")


def _day_start(now: datetime, tz: ZoneInfo) -> datetime:
    return datetime.combine(now.astimezone(tz).date(), time(0, 0), tzinfo=tz)


def _due_rows(conn: sqlite3.Connection, ctx: OwnerContext, now: datetime) -> list[sqlite3.Row]:
    """Commitments waiting for a check-in: due by the end of today (or accepted before today
    when they had no date), not checked in, and the task neither finished nor dropped."""
    tz = _timezone(conn, ctx)
    end_of_today = stamp(_day_start(now, tz) + timedelta(days=1))
    start_of_today = stamp(_day_start(now, tz))
    marks = ",".join("?" * len(OPEN_ACTION_STATES))
    return conn.execute(
        "SELECT c.*, a.state AS action_state, l.subject, l.private,"
        " (SELECT signature FROM letter_messages m WHERE m.letter_id = c.letter_id"
        "   AND m.author = 'assistant' AND m.signature IS NOT NULL"
        "   ORDER BY m.seq DESC LIMIT 1) AS signature"
        " FROM letter_commitments c"
        " JOIN actions a ON a.id = c.action_id AND a.owner_id = c.owner_id"
        " JOIN letters l ON l.id = c.letter_id"
        f" WHERE c.owner_id = ? AND c.outcome IS NULL AND a.state IN ({marks})"
        " AND ((c.due_at IS NOT NULL AND c.due_at < ?)"
        "      OR (c.due_at IS NULL AND c.accepted_at < ?))"
        " ORDER BY COALESCE(c.due_at, c.accepted_at), c.accepted_at",
        (ctx.owner_id, *OPEN_ACTION_STATES, end_of_today, start_of_today),
    ).fetchall()


def _json(row: sqlite3.Row) -> dict:
    keys = row.keys()
    return {
        "action_id": row["action_id"],
        "letter_id": row["letter_id"],
        "title": row["title"],
        "due_at": row["due_at"],
        "accepted_at": row["accepted_at"],
        "outcome": row["outcome"],
        "words": row["words"],
        "checked_at": row["checked_at"],
        "follow_up_message_id": row["follow_up_message_id"],
        "correspondent": row["signature"] if "signature" in keys else None,
        "subject": row["subject"] if "subject" in keys else None,
    }


def follow_up_text(title: str) -> str:
    return (
        f"A quick one about “{title}”. How did it go?\n\n"
        "A line is enough: done, partly, or it didn't happen are all fine answers. If it"
        " didn't happen, that tells us something useful too, and we can make the next step"
        " smaller."
    )


class FollowThrough:
    def __init__(self, db: Database, clock: Clock, coaching=None) -> None:
        self.db, self.clock, self.coaching = db, clock, coaching

    # Settings

    def settings(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return settings_in(conn, ctx)

    def update_settings(self, ctx: OwnerContext, changes: dict) -> dict:
        with self.db.write() as conn:
            current = settings_in(conn, ctx)
            current.update({k: bool(v) for k, v in changes.items() if v is not None})
            conn.execute(
                "INSERT INTO letter_settings (owner_id, follow_ups, telegram, updated_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
                " follow_ups = excluded.follow_ups, telegram = excluded.telegram,"
                " updated_at = excluded.updated_at",
                (
                    ctx.owner_id,
                    int(current["follow_ups"]),
                    int(current["telegram"]),
                    stamp(self.clock.now()),
                ),
            )
            return settings_in(conn, ctx)

    # Commitments

    def due(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            return [_json(r) for r in _due_rows(conn, ctx, self.clock.now())]

    def for_letter(self, conn: sqlite3.Connection, ctx: OwnerContext, letter_id: str) -> list:
        return [
            _json(r)
            for r in conn.execute(
                "SELECT * FROM letter_commitments WHERE owner_id = ? AND letter_id = ?"
                " ORDER BY accepted_at",
                (ctx.owner_id, letter_id),
            )
        ]

    def check_in(
        self, ctx: OwnerContext, action_id: str, outcome: str, words: str, request_id: str
    ) -> dict:
        if outcome not in OUTCOMES:
            raise DomainError("invalid", f"Outcome is one of {', '.join(OUTCOMES)}.")
        words = (words or "").strip()
        if len(words) > MAX_WORDS:
            raise DomainError("invalid", f"Keep it to {MAX_WORDS} characters.")
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT c.*, a.state AS action_state, a.revision AS action_revision"
                " FROM letter_commitments c JOIN actions a ON a.id = c.action_id"
                " WHERE c.action_id = ? AND c.owner_id = ?",
                (action_id, ctx.owner_id),
            ).fetchone()
        if row is None:
            raise DomainError("not_found", "That step was not found.")
        # Done also finishes the task, so it doesn't linger on lists.
        if (
            outcome == "done"
            and self.coaching is not None
            and row["action_state"] in ("accepted", "in_progress")
        ):
            self.coaching.transition(
                ctx, action_id, "completed", row["action_revision"], f"{request_id}:task"
            )

        def mutation(conn: sqlite3.Connection) -> dict:
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE letter_commitments SET outcome = ?, words = ?, checked_at = ?"
                " WHERE action_id = ? AND owner_id = ?",
                (outcome, words, now, action_id, ctx.owner_id),
            )
            return _json(
                conn.execute(
                    "SELECT * FROM letter_commitments WHERE action_id = ?", (action_id,)
                ).fetchone()
            )

        payload = {"action_id": action_id, "outcome": outcome, "words": words}
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "letter.check_in", payload, mutation, self.clock
            )

    # The assistant writes first

    def tick(self, ctx: OwnerContext) -> str | None:
        """Write at most one follow-up note today, about the oldest step that was due before
        today and has had no check-in and no follow-up. Returns the message id, if any."""
        from assistant.letters.service import publish_reply

        now = self.clock.now()
        with self.db.write() as conn:
            if not settings_in(conn, ctx)["follow_ups"]:
                return None
            tz = _timezone(conn, ctx)
            if now.astimezone(tz).time() < FOLLOW_UP_FROM:
                return None
            start = _day_start(now, tz)
            already = conn.execute(
                "SELECT 1 FROM letter_commitments WHERE owner_id = ? AND follow_up_at >= ?",
                (ctx.owner_id, stamp(start)),
            ).fetchone()
            if already:
                return None
            oldest = stamp(start - timedelta(days=FOLLOW_UP_WINDOW_DAYS))
            for row in _due_rows(conn, ctx, now):
                if row["follow_up_at"]:
                    continue
                when = row["due_at"] or row["accepted_at"]
                if when >= stamp(start) or when < oldest:
                    continue
                letter = conn.execute(
                    "SELECT * FROM letters WHERE id = ?", (row["letter_id"],)
                ).fetchone()
                if letter["reply_state"] in ("writing", "held"):
                    continue
                last = conn.execute(
                    "SELECT correspondent_id, signature FROM letter_messages WHERE letter_id = ?"
                    " AND author = 'assistant' AND signature IS NOT NULL"
                    " ORDER BY seq DESC LIMIT 1",
                    (row["letter_id"],),
                ).fetchone()
                now_s = stamp(now)
                message_id = publish_reply(
                    conn,
                    ctx,
                    row["letter_id"],
                    now_s,
                    body=follow_up_text(row["title"]),
                    wording="follow_up",
                    signature=last["signature"] if last else None,
                    correspondent_id=last["correspondent_id"] if last else None,
                )
                if letter["state"] == "wrapped":
                    conn.execute(
                        "UPDATE letters SET state = 'ongoing', wrapped_at = NULL WHERE id = ?",
                        (row["letter_id"],),
                    )
                conn.execute(
                    "UPDATE letter_commitments SET follow_up_at = ?, follow_up_message_id = ?"
                    " WHERE action_id = ?",
                    (now_s, message_id, row["action_id"]),
                )
                return message_id
        return None


def tick_all(service: FollowThrough) -> None:
    with service.db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners")]
    for owner_id in owners:
        try:
            service.tick(OwnerContext(owner_id=owner_id, auth_session_id="worker:letters"))
        except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
            log.exception("letter follow-up tick failed")


def telegram_lines(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock) -> list[str]:
    """One line for the morning message when a check-in waits. Never letter text."""
    if not settings_in(conn, ctx)["telegram"]:
        return []
    rows = _due_rows(conn, ctx, clock.now())
    if not rows:
        return []
    who = rows[0]["signature"]
    more = f" (and {len(rows) - 1} more)" if len(rows) > 1 else ""
    return [
        f"A note {'from ' + who + ' ' if who else ''}about yesterday's plan is waiting on"
        f" Today{more}."
    ]


def context_line(row: sqlite3.Row) -> str:
    """How a check-in reads in the context pack."""
    if not row["outcome"]:
        return ""
    said = f" He said: “{row['words']}”" if row["words"] else ""
    label = {"done": "done", "partly": "partly done", "skipped": "didn't happen"}[row["outcome"]]
    return f" Checked in: {label}.{said}"
