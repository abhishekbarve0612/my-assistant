"""The morning plan, the evening summary and the Sunday week, sent to the linked Telegram chat.

The morning message follows the morning prompt: once today's plans are made, it lists each
workspace's plan. The evening message waits for the assistant's note on the day (written by
the word_day job) so it arrives as one message, but not for long: after NOTE_WAIT it goes
without the note. Each is sent at most once a day, and nothing is sent in quiet hours.

Personal (Me) work is never listed here; the Me conversation in the same chat covers it.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.coaching.service import owner_timezone
from assistant.coaching.weekly import WeeklyCheckIns
from assistant.companion.summary import EveningSummaries
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.reminders.scheduler import in_quiet_hours, owner_settings
from assistant.telegram import weekly as week
from assistant.telegram.service import TelegramBot, linked_chat

log = logging.getLogger(__name__)

# Extra lines for the morning message from other features (the daily debrief), registered in
# features.py: each takes (conn, ctx, clock) and returns lines.
MORNING_LINES: list = []

NOTE_WAIT = timedelta(minutes=10)


class TelegramDigests:
    def __init__(self, db: Database, clock: Clock, bot: TelegramBot) -> None:
        self.db = db
        self.clock = clock
        self.bot = bot

    def morning(self, ctx: OwnerContext, plans: list[tuple[str, object]]) -> bool:
        """Send today's plans ((workspace title, DailyPlan) pairs) once."""
        with self.db.read() as conn:
            chat = linked_chat(conn, ctx.owner_id)
            if chat is None:
                return False
            day = self._today(conn, ctx)
            if _sent(conn, ctx, "morning", day) or self._quiet(conn, ctx):
                return False
            text = morning_text(conn, ctx, plans)
            extra = []
            for lines in MORNING_LINES:
                try:
                    extra += lines(conn, ctx, self.clock)
                except Exception:  # noqa: BLE001 - the plan goes out even if an extra fails
                    log.exception("morning extra failed")
        if extra:
            head, _, rest = text.partition("\n")
            text = "\n".join([head, "", *extra, *([rest] if rest else [])])
        return self._send(ctx, chat, "morning", day, text)

    def evening(self, ctx: OwnerContext, live_note: bool = True) -> bool:
        """Send today's evening summary once it exists (with its note when it is ready)."""
        with self.db.read() as conn:
            chat = linked_chat(conn, ctx.owner_id)
            if chat is None:
                return False
            day = self._today(conn, ctx)
            if _sent(conn, ctx, "evening", day):
                return False
            row = conn.execute(
                "SELECT MIN(created_at) AS at FROM evening_summaries"
                " WHERE owner_id = ? AND local_date = ?",
                (ctx.owner_id, day),
            ).fetchone()
            quiet = self._quiet(conn, ctx)
        if row["at"] is None:
            return False
        summary = EveningSummaries(self.db, self.clock).get(ctx, day)
        waited = self.clock.now() - datetime.fromisoformat(row["at"]) >= NOTE_WAIT
        if summary["note"] is None and live_note and not waited:
            return False  # the note is on its way
        if quiet or not summary["workspaces"]:
            self._mark(ctx, "evening", day)  # nothing to say, or too late to say it
            return False
        return self._send(ctx, chat, "evening", day, evening_text(summary))

    def weekly(self, ctx: OwnerContext, checkins: WeeklyCheckIns, live_note: bool = True) -> bool:
        """At the weekly check-in time, make this week's check-in and send it with its numbers."""
        with self.db.read() as conn:
            chat = linked_chat(conn, ctx.owner_id)
            if chat is None:
                return False
            zone = ZoneInfo(owner_timezone(conn, ctx))
            if not week.is_time(self.clock.now(), zone, owner_settings(conn, ctx)):
                return False
            day = self._today(conn, ctx)
            if _sent(conn, ctx, "weekly", day):
                return False
            quiet = self._quiet(conn, ctx)
        if quiet:
            self._mark(ctx, "weekly", day)  # too late to say it today
            return False
        checkin = checkins.create(ctx, f"telegram-week:{day}")
        waited = self.clock.now() - datetime.fromisoformat(checkin["created_at"]) >= NOTE_WAIT
        if checkin["note"] is None and live_note and not waited:
            return False  # the note is on its way
        monday = datetime.fromisoformat(checkin["week_start"]).date()
        with self.db.read() as conn:
            numbers = week.week_numbers(conn, ctx, monday, zone)
            before = week.week_numbers(conn, ctx, monday - timedelta(days=7), zone)
        return self._send(ctx, chat, "weekly", day, week.weekly_text(checkin, numbers, before))

    def _send(self, ctx: OwnerContext, chat: int, kind: str, day: str, text: str) -> bool:
        if not self._mark(ctx, kind, day):
            return False  # another process sent it first
        try:
            self.bot.send(chat, text)
        except Exception:  # noqa: BLE001 - the app still has it; never sent twice
            log.warning("telegram %s message failed", kind)
            return False
        return True

    def _mark(self, ctx: OwnerContext, kind: str, day: str) -> bool:
        with self.db.write() as conn:
            made = conn.execute(
                "INSERT OR IGNORE INTO telegram_sent (owner_id, kind, local_date, sent_at)"
                " VALUES (?, ?, ?, ?)",
                (ctx.owner_id, kind, day, stamp(self.clock.now())),
            )
            return made.rowcount == 1

    def _today(self, conn, ctx: OwnerContext) -> str:
        zone = ZoneInfo(owner_timezone(conn, ctx))
        return self.clock.now().astimezone(zone).date().isoformat()

    def _quiet(self, conn, ctx: OwnerContext) -> bool:
        zone = ZoneInfo(owner_timezone(conn, ctx))
        return in_quiet_hours(self.clock.now(), owner_settings(conn, ctx), zone)


def _sent(conn, ctx: OwnerContext, kind: str, day: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM telegram_sent WHERE owner_id = ? AND kind = ? AND local_date = ?",
            (ctx.owner_id, kind, day),
        ).fetchone()
        is not None
    )


def morning_text(conn, ctx: OwnerContext, plans: list[tuple[str, object]]) -> str:
    lines = ["☀️ Today's plan"]
    for title, plan in plans:
        items = []
        for item in plan.items:
            if item["slot"] == "review":
                label = f"{len(item['recall_ids'])} recall questions"
            else:
                row = conn.execute(
                    "SELECT title FROM actions WHERE id = ? AND owner_id = ?",
                    (item["action_id"], ctx.owner_id),
                ).fetchone()
                if row is None:
                    continue
                label = row["title"] + (" (optional)" if item["optional"] else "")
            items.append(f"• {label}, {item['minutes']} min")
        if items:
            lines += ["", title, *items]
    if len(lines) == 1:
        lines.append("Nothing planned yet. Tell me what you'd like to get done today.")
    return "\n".join(lines)


def evening_text(summary: dict) -> str:
    lines = ["🌙 Today"]
    if summary["note"]:
        lines += ["", summary["note"]]
    for w in summary["workspaces"]:
        lines += ["", w["workspace_title"]]
        lines += [f"✓ {a['title']}" for a in w["done"]]
        lines += [f"→ moved: {a['title']}" for a in w["moved"]]
        if w["next"]:
            lines.append(f"Tomorrow first: {w['next']['title']}")
    return "\n".join(lines)
