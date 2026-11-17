"""Session recaps: a short, plain account of a study session, written when it closes.

The daily debrief looks over a whole day of practice records and has nothing to say on a
day without any. A recap is smaller and only exists after real study: when a study session
closes, each subject he worked in gets one recap with how long it ran, how much he asked,
how any drill went, how many recall questions he answered, and how many missed questions
went into the next warm-up. The next step comes from that session's bookmark when it has
been written. No model call; everything is counted from records already kept.

Today shows the newest recap from the last few days until he puts it away.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

MIGRATIONS = [
    (
        1520,
        """
        CREATE TABLE session_recaps (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL REFERENCES owners(id) ON DELETE CASCADE,
            workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            study_session_id TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            dismissed_at TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (study_session_id, workspace_id)
        );
        CREATE INDEX session_recaps_owner ON session_recaps(owner_id, ended_at);
        """,
    )
]

SHOW_FOR = timedelta(days=3)
MIN_MESSAGES = 2  # fewer than two questions and no drill or recall is a visit, not study


def _count(conn: sqlite3.Connection, sql: str, args: tuple) -> int:
    return int(conn.execute(sql, args).fetchone()[0] or 0)


def build(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    study_session_id: str,
    workspace_id: str,
) -> str | None:
    """Write the recap for one closed session and subject, inside the caller's transaction.
    Returns its id, or None when the session was too slight to count (or already has one)."""
    session = conn.execute(
        "SELECT started_at, last_foreground_at, closed_at FROM study_sessions"
        " WHERE id = ? AND owner_id = ?",
        (study_session_id, ctx.owner_id),
    ).fetchone()
    if session is None or session["closed_at"] is None:
        return None
    lo = session["started_at"]
    hi = max(session["last_foreground_at"], lo)
    # Replies can land a moment after the last foreground mark; allow a short tail.
    tail = stamp(datetime.fromisoformat(hi) + timedelta(minutes=5))
    args = (ctx.owner_id, workspace_id, lo, tail)
    asked = _count(
        conn,
        "SELECT COUNT(*) FROM messages m JOIN threads t ON t.id = m.thread_id"
        " WHERE m.owner_id = ? AND t.workspace_id = ? AND m.role = 'user'"
        " AND m.created_at >= ? AND m.created_at <= ?",
        args,
    )
    topics = [
        row["title"]
        for row in conn.execute(
            "SELECT t.title, MAX(m.created_at) AS last FROM messages m JOIN threads t"
            " ON t.id = m.thread_id WHERE m.owner_id = ? AND t.workspace_id = ?"
            " AND m.role = 'user' AND m.created_at >= ? AND m.created_at <= ?"
            " GROUP BY t.id ORDER BY last DESC LIMIT 3",
            args,
        )
    ]
    drill = {"correct": 0, "partly": 0, "wrong": 0}
    for row in conn.execute(
        "SELECT s.result FROM engine_steps s JOIN engine_runs r ON r.id = s.run_id"
        " WHERE r.owner_id = ? AND r.workspace_id = ? AND s.graded_at >= ? AND s.graded_at <= ?",
        args,
    ):
        if row["result"] in drill:
            drill[row["result"]] += 1
    reviewed = _count(
        conn,
        "SELECT COUNT(*) FROM recall_reviews v JOIN recall_items i ON i.id = v.item_id"
        " WHERE v.owner_id = ? AND i.workspace_id = ? AND v.created_at >= ? AND v.created_at <= ?"
        " AND json_extract(i.origin_json, '$.kind') IS NOT 'drill'",
        args,
    )
    queued = _count(
        conn,
        "SELECT COUNT(*) FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
        " AND json_extract(origin_json, '$.kind') = 'drill' AND created_at >= ?"
        " AND created_at <= ?",
        args,
    )
    drilled = sum(drill.values())
    if asked < MIN_MESSAGES and not drilled and not reviewed:
        return None
    span = datetime.fromisoformat(hi) - datetime.fromisoformat(lo)
    minutes = max(1, round(span.total_seconds() / 60))
    summary = {
        "minutes": minutes,
        "asked": asked,
        "topics": topics,
        "drill": drill if drilled else None,
        "reviewed": reviewed,
        "warm_up_added": queued,
    }
    recap_id = uuid.uuid4().hex
    cursor = conn.execute(
        "INSERT OR IGNORE INTO session_recaps (id, owner_id, workspace_id, study_session_id,"
        " started_at, ended_at, summary_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (recap_id, ctx.owner_id, workspace_id, study_session_id, lo, hi, json.dumps(summary),
         stamp(clock.now())),
    )  # fmt: skip
    return recap_id if cursor.rowcount else None


def headline(summary: dict) -> str:
    """One plain sentence about the session, e.g. for Today or Telegram."""
    parts = []
    if summary.get("asked"):
        n = summary["asked"]
        parts.append(f"asked {n} question{'s' if n != 1 else ''}")
    drill = summary.get("drill")
    if drill:
        total = sum(drill.values())
        parts.append(f"drilled {total} ({drill['correct']} right)")
    if summary.get("reviewed"):
        parts.append(f"answered {summary['reviewed']} recall question"
                     f"{'s' if summary['reviewed'] != 1 else ''}")  # fmt: skip
    said = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else ""
    line = f"{summary.get('minutes', 1)} minutes" + (f": you {said}." if said else ".")
    added = summary.get("warm_up_added") or 0
    if added:
        line += (f" {added} missed question{'s are' if added != 1 else ' is'} in your next"
                 " warm-up.")  # fmt: skip
    return line


class Recaps:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def latest(self, ctx: OwnerContext) -> dict | None:
        """The newest recap from the last few days that he hasn't put away."""
        since = stamp(self.clock.now() - SHOW_FOR)
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT r.*, w.title AS subject FROM session_recaps r JOIN workspaces w"
                " ON w.id = r.workspace_id WHERE r.owner_id = ? AND r.dismissed_at IS NULL"
                " AND r.ended_at >= ? AND w.archived_at IS NULL"
                " ORDER BY r.ended_at DESC, r.rowid DESC LIMIT 1",
                (ctx.owner_id, since),
            ).fetchone()
            if row is None:
                return None
            bookmark = conn.execute(
                "SELECT next_step FROM bookmarks WHERE owner_id = ? AND workspace_id = ?"
                " AND study_session_id = ? ORDER BY seq DESC LIMIT 1",
                (ctx.owner_id, row["workspace_id"], row["study_session_id"]),
            ).fetchone()
        summary = json.loads(row["summary_json"])
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "subject": row["subject"],
            "started_at": row["started_at"],
            "ended_at": row["ended_at"],
            **summary,
            "headline": headline(summary),
            "next_step": bookmark["next_step"] if bookmark else None,
        }

    def dismiss(self, ctx: OwnerContext, recap_id: str) -> None:
        with self.db.write() as conn:
            cursor = conn.execute(
                "UPDATE session_recaps SET dismissed_at = COALESCE(dismissed_at, ?)"
                " WHERE id = ? AND owner_id = ?",
                (stamp(self.clock.now()), recap_id, ctx.owner_id),
            )
            if not cursor.rowcount:
                raise DomainError("not_found", "That recap was not found.")
