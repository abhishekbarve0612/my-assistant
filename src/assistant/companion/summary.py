"""The evening summary (V2 task A5). Written without a model, so demo mode has it too.

Once a day, at the owner's `evening_summary_time` (default 18:00) or the first tick after it,
each workspace with activity that day gets a short record: what was done, what was moved,
and tomorrow's first step. It never counts streaks or carries missed work forward as debt.
A day with no activity gets nothing, and no notification.

Records keep action IDs, not titles, so a deleted action drops out of old summaries. The
notification carries only counts, so nothing private shows on a lock screen.

With a live model, a `word_day` job then adds a short note in the assistant's own words
(agent/jobs.py); without one the record alone is the summary.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.coaching.service import owner_timezone
from assistant.companion.push import PushService
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.service import JobService
from assistant.reminders.models import parse_clock_time
from assistant.reminders.scheduler import in_quiet_hours, owner_settings

log = logging.getLogger(__name__)

OPEN = ("accepted", "in_progress")
WORD_DAY = "word_day"


class EveningSummaries:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        push: PushService | None = None,
        jobs: JobService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.push = push
        self.jobs = jobs

    def tick(self, ctx: OwnerContext, now: datetime) -> list[dict]:
        """Write (and send) today's summary if it is time and none exists yet."""
        with self.db.read() as conn:
            settings = owner_settings(conn, ctx)
            zone = ZoneInfo(owner_timezone(conn, ctx))
            at = settings["evening_summary_time"]
            local = now.astimezone(zone)
            if at is None or local.time() < parse_clock_time(at, "evening summary time"):
                return []
            day = local.date()
            if _written(conn, ctx, day):
                return []
            entries = _collect(conn, ctx, day, zone, now)
        if not entries:
            return []
        with self.db.write() as conn:
            if _written(conn, ctx, day):  # another process wrote it meanwhile
                return []
            for entry in entries:
                conn.execute(
                    "INSERT INTO evening_summaries (id, owner_id, workspace_id, local_date,"
                    " done_json, moved_json, next_action_id, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        str(uuid.uuid4()),
                        ctx.owner_id,
                        entry["workspace_id"],
                        day.isoformat(),
                        json.dumps(entry["done"]),
                        json.dumps(entry["moved"]),
                        entry["next"],
                        stamp(now),
                    ),
                )
        if self.push is not None and not in_quiet_hours(now, settings, zone):
            try:
                self.push.send(ctx.owner_id, notification(entries, day))
            except Exception:  # noqa: BLE001 - the summary is still in the app
                log.warning("evening summary push failed")
        if self.jobs is not None:
            try:
                self.jobs.enqueue(
                    ctx, None, WORD_DAY, {"local_date": day.isoformat()}, f"word_day:{day}"
                )
            except Exception:  # noqa: BLE001 - the record is the summary without a note
                log.warning("evening note could not be queued")
        return entries

    def get(self, ctx: OwnerContext, local_date: str | None = None) -> dict:
        """A day's summary (today by default), resolved to current action titles."""
        with self.db.read() as conn:
            if local_date is None:
                zone = ZoneInfo(owner_timezone(conn, ctx))
                local_date = self.clock.now().astimezone(zone).date().isoformat()
            _check_date(local_date)
            rows = conn.execute(
                "SELECT s.*, w.title AS workspace_title FROM evening_summaries s"
                " JOIN workspaces w ON w.id = s.workspace_id"
                " WHERE s.owner_id = ? AND s.local_date = ? ORDER BY w.title, w.id",
                (ctx.owner_id, local_date),
            ).fetchall()
            workspaces = []
            for row in rows:
                done = _actions(conn, ctx, json.loads(row["done_json"]))
                moved = _actions(conn, ctx, json.loads(row["moved_json"]))
                upcoming = _actions(
                    conn, ctx, [row["next_action_id"]] if row["next_action_id"] else []
                )
                if not (done or moved or upcoming):
                    continue
                workspaces.append(
                    {
                        "workspace_id": row["workspace_id"],
                        "workspace_title": row["workspace_title"],
                        "done": done,
                        "moved": moved,
                        "next": upcoming[0] if upcoming else None,
                    }
                )
        notes = [row["note"] for row in rows if row["note"]]
        return {
            "local_date": local_date,
            # The assistant's few sentences over the day, once written; None until then.
            "note": notes[0] if notes else None,
            "workspaces": workspaces,
            "dismissed": bool(rows) and all(row["dismissed_at"] for row in rows),
        }

    def dismiss(self, ctx: OwnerContext, local_date: str, request_id: str) -> dict:
        _check_date(local_date)

        def mutation(conn: sqlite3.Connection) -> dict:
            conn.execute(
                "UPDATE evening_summaries SET dismissed_at = COALESCE(dismissed_at, ?)"
                " WHERE owner_id = ? AND local_date = ?",
                (stamp(self.clock.now()), ctx.owner_id, local_date),
            )
            return {"local_date": local_date, "dismissed": True}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "evening_summary.dismiss",
                {"local_date": local_date},
                mutation,
                self.clock,
            )


def save_note(db: Database, ctx: OwnerContext, local_date: str, note: str) -> None:
    with db.write() as conn:
        conn.execute(
            "UPDATE evening_summaries SET note = ? WHERE owner_id = ? AND local_date = ?",
            (note, ctx.owner_id, local_date),
        )


def tick_all(summaries: EveningSummaries, now: datetime) -> None:
    with summaries.db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners ORDER BY id")]
    for owner_id in owners:
        ctx = OwnerContext(owner_id=owner_id, auth_session_id="worker:evening-summary")
        try:
            summaries.tick(ctx, now)
        except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
            log.exception("evening summary failed for an owner")


def notification(entries: list[dict], day: date) -> dict:
    done = sum(len(entry["done"]) for entry in entries)
    moved = sum(len(entry["moved"]) for entry in entries)
    parts = []
    if done:
        parts.append(f"{done} done")
    if moved:
        parts.append(f"{moved} moved")
    text = ", ".join(parts).capitalize() + "." if parts else "Today's summary is ready."
    if any(entry["next"] for entry in entries):
        text += " Tomorrow's first step is ready."
    return {"title": "Evening summary", "body": text, "url": "/today", "tag": f"evening-{day}"}


def _written(conn: sqlite3.Connection, ctx: OwnerContext, day: date) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM evening_summaries WHERE owner_id = ? AND local_date = ? LIMIT 1",
            (ctx.owner_id, day.isoformat()),
        ).fetchone()
        is not None
    )


def _collect(
    conn: sqlite3.Connection, ctx: OwnerContext, day: date, zone: ZoneInfo, now: datetime
) -> list[dict]:
    start = datetime.combine(day, time(), zone)
    moves = conn.execute(
        "SELECT t.action_id, t.to_state, a.workspace_id FROM action_transitions t"
        " JOIN actions a ON a.id = t.action_id"
        " WHERE t.owner_id = ? AND t.at >= ? AND t.at <= ?"
        " AND t.to_state IN ('completed', 'deferred') ORDER BY t.at, t.id",
        (ctx.owner_id, stamp(start), stamp(now)),
    ).fetchall()
    by_workspace: dict[str, dict] = {}
    for move in moves:
        entry = by_workspace.setdefault(move["workspace_id"], {"done": [], "moved": []})
        bucket = entry["done"] if move["to_state"] == "completed" else entry["moved"]
        if move["action_id"] not in bucket:
            bucket.append(move["action_id"])
    tomorrow = (day + timedelta(days=1)).isoformat()
    entries = []
    for workspace_id, entry in by_workspace.items():
        # Done wins over moved for an action that was moved and then finished.
        entry["moved"] = [a for a in entry["moved"] if a not in entry["done"]]
        entries.append(
            {
                "workspace_id": workspace_id,
                **entry,
                "next": _first_step(conn, ctx, workspace_id, tomorrow),
            }
        )
    return entries


def _first_step(
    conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, tomorrow: str
) -> str | None:
    """Work planned for tomorrow first, then work moved to tomorrow, then the oldest open."""
    row = conn.execute(
        "SELECT id FROM actions WHERE owner_id = ? AND workspace_id = ? AND ("
        f"  (state IN ({', '.join('?' * len(OPEN))}) AND (planned_on IS NULL OR planned_on <= ?))"
        "  OR (state = 'deferred' AND deferred_until IS NOT NULL AND deferred_until <= ?))"
        " ORDER BY CASE WHEN planned_on = ? THEN 0 WHEN state = 'deferred' THEN 1 ELSE 2 END,"
        " created_at, id LIMIT 1",
        (ctx.owner_id, workspace_id, *OPEN, tomorrow, tomorrow, tomorrow),
    ).fetchone()
    return row["id"] if row else None


def _actions(conn: sqlite3.Connection, ctx: OwnerContext, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    rows = conn.execute(
        f"SELECT id, title, minutes FROM actions WHERE owner_id = ? AND id IN"
        f" ({', '.join('?' * len(ids))})",
        (ctx.owner_id, *ids),
    ).fetchall()
    found = {row["id"]: row for row in rows}
    return [
        {"id": i, "title": found[i]["title"], "minutes": found[i]["minutes"]}
        for i in ids
        if i in found
    ]


def _check_date(value: str) -> None:
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise DomainError("invalid", "A date looks like 2026-10-22.") from exc
