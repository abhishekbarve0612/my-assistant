"""Follow-through (letters design, step 2): the assistant may write first, but only about a
step he accepted from a letter, and a short ping tells him a letter is waiting.

Follow-up letters:
- only about a next step or plan he accepted (a used P.S. that made tasks);
- once that step's due time has passed, from 09:00 to 20:00 his time, within 7 days;
- at most one a day, never twice for the same step, never while a reply is pending;
- not when he has already written in that letter since the step was due;
- written into the same letter by the same correspondent (a wrapped letter reopens);
- off with `follow_ups: false` in the letter settings.

Telegram ping: when a reply or follow-up arrives and he hasn't read it, the linked chat
gets one line with no letter text ("A letter from the old teacher is waiting in Inbox.").
Off with `telegram: false`. Messages older than PING_WINDOW are marked without a ping, so
turning Telegram on never sends a backlog.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.jobs.service import queue_in
from assistant.letters.service import REPLY_JOB, letter_settings

log = logging.getLogger(__name__)

FROM_HOUR, UNTIL_HOUR = 9, 20
LOOKBACK = timedelta(days=7)
PING_WINDOW = timedelta(hours=6)
FOLLOW_UP_KINDS = ("keep_writing",)


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def queue_follow_ups(db: Database, clock: Clock) -> int:
    """Queue at most one follow-up letter per owner per local day. Returns how many."""
    now = clock.now()
    queued = 0
    with db.write() as conn:
        owners = conn.execute("SELECT id, timezone FROM owners").fetchall()
        for owner in owners:
            try:
                if _queue_one(conn, owner["id"], owner["timezone"] or "UTC", now):
                    queued += 1
            except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
                log.exception("letters follow-up failed")
    return queued


def _queue_one(conn: sqlite3.Connection, owner_id: str, timezone: str, now: datetime) -> bool:
    if not letter_settings(conn, owner_id)["follow_ups"]:
        return False
    tz = ZoneInfo(timezone)
    local = now.astimezone(tz)
    if not FROM_HOUR <= local.hour < UNTIL_HOUR:
        return False
    midnight = stamp(datetime.combine(local.date(), time(0), tzinfo=tz))
    already = conn.execute(
        "SELECT 1 FROM letter_proposals WHERE owner_id = ? AND followed_up_at >= ? LIMIT 1",
        (owner_id, midnight),
    ).fetchone()
    if already:
        return False
    proposal = _candidate(conn, owner_id, now)
    if proposal is None:
        return False
    ctx = OwnerContext(owner_id=owner_id, auth_session_id="worker:letters")
    at = stamp(now)
    job_id = queue_in(
        conn,
        ctx,
        at,
        None,
        REPLY_JOB,
        {
            "letter_id": proposal["letter_id"],
            "follow_up": proposal["id"],
            "kinds": list(FOLLOW_UP_KINDS),
        },
        f"letter-follow-up:{proposal['id']}",
    )
    conn.execute(
        "UPDATE letter_proposals SET followed_up_at = ? WHERE id = ?", (at, proposal["id"])
    )
    conn.execute(
        "UPDATE letters SET reply_state = 'writing', reply_job_id = ?, reply_error = NULL,"
        " hold_until = NULL, state = 'ongoing', wrapped_at = NULL, updated_at = ? WHERE id = ?",
        (job_id, at, proposal["letter_id"]),
    )
    return True


def _candidate(conn: sqlite3.Connection, owner_id: str, now: datetime) -> sqlite3.Row | None:
    rows = conn.execute(
        "SELECT p.*, l.reply_state FROM letter_proposals p JOIN letters l ON l.id = p.letter_id"
        " WHERE p.owner_id = ? AND p.state = 'used' AND p.kind IN ('next_step', 'small_plan')"
        " AND p.followed_up_at IS NULL AND p.decided_at >= ?"
        " ORDER BY p.decided_at",
        (owner_id, stamp(now - LOOKBACK)),
    ).fetchall()
    for row in rows:
        if row["reply_state"] in ("writing", "held"):
            continue
        due = _due(conn, owner_id, row)
        if due is None or due > now:
            continue
        wrote_since = conn.execute(
            "SELECT 1 FROM letter_messages WHERE letter_id = ? AND author = 'owner'"
            " AND created_at > ? LIMIT 1",
            (row["letter_id"], stamp(due)),
        ).fetchone()
        if wrote_since:
            continue
        return row
    return None


def _due(conn: sqlite3.Connection, owner_id: str, proposal: sqlite3.Row) -> datetime | None:
    """The earliest due time of the tasks this P.S. made, or None when none has one."""
    ids = json.loads(proposal["result_json"] or "{}").get("action_ids", [])
    dues = []
    for action_id in ids:
        row = conn.execute(
            "SELECT due_at FROM actions WHERE id = ? AND owner_id = ?", (action_id, owner_id)
        ).fetchone()
        when = _when(row["due_at"]) if row else None
        if when is not None:
            dues.append(when)
    return min(dues) if dues else None


def follow_up_brief(conn: sqlite3.Connection, owner_id: str, proposal_id: str, tz: str) -> dict:
    """What a follow-up is about: the step, when it was due, and what became of each task."""
    proposal = conn.execute(
        "SELECT * FROM letter_proposals WHERE id = ? AND owner_id = ?", (proposal_id, owner_id)
    ).fetchone()
    if proposal is None:
        return {}
    zone = ZoneInfo(tz)
    tasks = []
    for action_id in json.loads(proposal["result_json"] or "{}").get("action_ids", []):
        row = conn.execute(
            "SELECT id, title, state, due_at FROM actions WHERE id = ? AND owner_id = ?",
            (action_id, owner_id),
        ).fetchone()
        if row is not None:
            due = _when(row["due_at"])
            tasks.append(
                {
                    "ref": f"action:{row['id'][:8]}",
                    "title": row["title"],
                    "state": row["state"],
                    "due": due.astimezone(zone).strftime("%A %d %B") if due else None,
                }
            )
    return {"title": proposal["title"], "kind": proposal["kind"], "tasks": tasks}


# Telegram ping


def ping_text(row: sqlite3.Row | dict) -> str:
    """One line, never the letter's words."""
    if row["wording"] == "care":
        return "There's a reply to your letter in Inbox."
    who = row["signature"] or "your assistant"
    if row["wording"] == "follow_up":
        return f"A note from {who} about a step you took on is in Inbox."
    return f"A letter from {who} is waiting in Inbox."


def send_pings(db: Database, clock: Clock, send, chat_of) -> int:
    """Ping each owner once per letter with an unread reply. `send(chat_id, text)` sends;
    `chat_of(conn, owner_id)` is the linked chat or None."""
    now = clock.now()
    outbox: list[tuple[int, str]] = []
    with db.write() as conn:
        rows = conn.execute(
            "SELECT m.id, m.owner_id, m.letter_id, m.seq, m.signature, m.wording, m.created_at,"
            " l.read_seq FROM letter_messages m JOIN letters l ON l.id = m.letter_id"
            " WHERE m.author = 'assistant' AND m.pinged_at IS NULL ORDER BY m.created_at",
        ).fetchall()
        pinged_letters: set[str] = set()
        for row in rows:
            conn.execute(
                "UPDATE letter_messages SET pinged_at = ? WHERE id = ?", (stamp(now), row["id"])
            )
            created = _when(row["created_at"])
            if created is None or now - created > PING_WINDOW or row["seq"] <= row["read_seq"]:
                continue
            if row["letter_id"] in pinged_letters:
                continue
            if not letter_settings(conn, row["owner_id"])["telegram"]:
                continue
            chat_id = chat_of(conn, row["owner_id"])
            if chat_id is None:
                continue
            pinged_letters.add(row["letter_id"])
            outbox.append((chat_id, ping_text(row)))
    # Sent after the transaction, so a slow network never holds the database.
    sent = 0
    for chat_id, text in outbox:
        try:
            send(chat_id, text)
            sent += 1
        except Exception:  # noqa: BLE001 - a failed ping is logged, never retried in a loop
            log.exception("letters telegram ping failed")
    return sent
