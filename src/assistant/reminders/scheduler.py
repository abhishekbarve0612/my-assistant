"""Deterministic reminder scheduling. No model call is ever made here.

Each tick reconciles reminders with their targets (accepted commissions, to-dos with a due
time, routine nudges, the weekly check-in, and the opt-in morning prompt), collapses
anything that fell due while the worker was stopped into one catch-up card, delivers what
is due now, and mirrors reminders into the calendar.

Limits: quiet hours (default 22:00 to 08:00 local) defer action reminders to the morning
and drop routine nudges; at most three action reminders are delivered per local day and
any more are held in the app; a missed reminder is never delivered late or repeated.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from assistant.calendar.port import CalendarSync
from assistant.coaching.service import owner_timezone
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.reminders.channels import BrowserNotificationChannel, InAppChannel
from assistant.reminders.models import (
    DEFAULT_SETTINGS,
    PENDING,
    REMINDER_STATES,
    Reminder,
    ReminderChannel,
    parse_clock_time,
)

log = logging.getLogger(__name__)

# A reminder more than this late was missed (the Mac slept or the app was closed).
GRACE = timedelta(minutes=10)
# A catch-up item drops off this long after it first showed, so the card never turns into debt.
CATCH_UP_KEEP = timedelta(days=2)
HORIZON_DAYS = 7
MAX_SNOOZE_MINUTES = 240
ACTION_OPTIONS = ["shrink", "defer", "drop"]
# Rows that can still change when their target changes.
OPEN_ROWS = (*PENDING, "held")


class RoutineSource(Protocol):
    """Routine nudge times for a local date (Task 15 owns the routine and its intervals).

    Each occurrence is a dict: id, kind, title, at (aware datetime), and optionally
    calendar (bool) for routine blocks the owner wants on the calendar. Internal
    is_action (bool, default false) opts a source into the configured daily action cap.
    Sources may implement pending_allowed(conn, ctx, reminder, now) to recheck their
    own provenance, including prior-day snoozes; None leaves other targets alone.
    """

    def occurrences(self, ctx: OwnerContext, local_date: str) -> list[dict]: ...


class NoRoutine:
    def occurrences(self, ctx: OwnerContext, local_date: str) -> list[dict]:
        return []


class MentorRoutine:
    """Adapts the mentor's daily nudges (Task 15) to RoutineSource, with our quiet hours."""

    def __init__(self, db: Database, mentor) -> None:
        self.db = db
        self.mentor = mentor

    def occurrences(self, ctx: OwnerContext, local_date: str) -> list[dict]:
        with self.db.read() as conn:
            quiet = _quiet_bounds(_settings(conn, ctx))
        return [
            {
                "id": nudge["routine_item_id"],
                "kind": nudge["kind"],
                "title": nudge["title"],
                "at": datetime.fromisoformat(nudge["at"]),
            }
            for nudge in self.mentor.nudges(ctx, local_date, quiet_hours=quiet)
        ]


class CombinedRoutine:
    """Keep one scheduler in charge of quiet hours, limits, and opt-in sources."""

    def __init__(self, *sources):
        self.sources = sources

    def occurrences(self, ctx: OwnerContext, local_date: str) -> list[dict]:
        return [item for source in self.sources for item in source.occurrences(ctx, local_date)]

    def pending_allowed(self, conn, ctx: OwnerContext, reminder, now: datetime) -> bool:
        return all(
            check(conn, ctx, reminder, now) is not False
            for source in self.sources
            if (check := getattr(source, "pending_allowed", None)) is not None
        )


class ReminderScheduler:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        *,
        channels: list[ReminderChannel] | None = None,
        routine: RoutineSource | None = None,
        calendar: CalendarSync | None = None,
        on_morning: Callable[[OwnerContext], None] | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        if channels is None:
            channels = [InAppChannel(clock), BrowserNotificationChannel(clock)]
        self.channels = channels
        self.routine = routine or NoRoutine()
        self.calendar = calendar
        self.on_morning = on_morning

    # Settings

    def settings(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return _settings(conn, ctx)

    def update_settings(self, ctx: OwnerContext, changes: dict, request_id: str) -> dict:
        cleaned = {key: _validate_setting(key, value) for key, value in changes.items()}

        def mutation(conn: sqlite3.Connection) -> dict:
            merged = {**_settings(conn, ctx), **cleaned}
            conn.execute(
                "INSERT INTO reminder_settings (owner_id, settings_json, updated_at)"
                " VALUES (?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
                " settings_json = excluded.settings_json, updated_at = excluded.updated_at",
                (ctx.owner_id, json.dumps(merged), stamp(self.clock.now())),
            )
            return merged

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "reminders.settings", cleaned, mutation, self.clock
            )

    # The tick

    def tick(self, ctx: OwnerContext, now: datetime) -> dict:
        self.plan(ctx, now)
        card = self.catch_up(ctx, now)
        delivered = self.due(ctx, now)
        calendar = self.calendar.sync(ctx, now) if self.calendar is not None else None
        return {"delivered": [r.id for r in delivered], "catch_up": card, "calendar": calendar}

    def plan(self, ctx: OwnerContext, now: datetime) -> list[Reminder]:
        """Reconcile reminders with their targets. Returns those still waiting to go out."""
        with self.db.read() as conn:
            settings = _settings(conn, ctx)
            zone = ZoneInfo(owner_timezone(conn, ctx))
        today = now.astimezone(zone).date()
        days = [today + timedelta(days=n) for n in range(HORIZON_DAYS + 1)]
        routine = [
            occurrence
            for day in days
            for occurrence in self.routine.occurrences(ctx, day.isoformat())
        ]
        with self.db.write() as conn:
            wanted = self._wanted(conn, ctx, settings, zone, days, routine)
            self._reconcile(conn, ctx, wanted, now, datetime.combine(today, time(), zone))
            rows = conn.execute(
                "SELECT * FROM reminders WHERE owner_id = ?"
                f" AND state IN ({_marks(OPEN_ROWS)}) ORDER BY due_at, id",
                (ctx.owner_id, *OPEN_ROWS),
            ).fetchall()
        return [Reminder.from_row(row) for row in rows]

    def catch_up(self, ctx: OwnerContext, now: datetime) -> dict | None:
        """The one open catch-up card, after collecting anything that fell due unseen."""
        with self.db.write() as conn:
            conn.execute(
                "UPDATE reminders SET state = 'missed', updated_at = ? WHERE owner_id = ?"
                f" AND state IN ({_marks(PENDING)}) AND due_at < ?",
                (stamp(now), ctx.owner_id, *PENDING, stamp(now - GRACE)),
            )
            missed = conn.execute(
                "SELECT * FROM reminders WHERE owner_id = ? AND state = 'missed'"
                " AND catch_up_id IS NULL AND target_kind != 'routine' ORDER BY due_at, id",
                (ctx.owner_id,),
            ).fetchall()
            card = conn.execute(
                "SELECT * FROM catch_up_cards WHERE owner_id = ? AND dismissed_at IS NULL"
                " ORDER BY created_at DESC LIMIT 1",
                (ctx.owner_id,),
            ).fetchone()
            if missed:
                items = json.loads(card["items_json"]) if card else []
                items += [_card_item(Reminder.from_row(row), now) for row in missed]
                if card is None:
                    card_id = uuid.uuid4().hex
                    conn.execute(
                        "INSERT INTO catch_up_cards (id, owner_id, items_json, created_at)"
                        " VALUES (?, ?, ?, ?)",
                        (card_id, ctx.owner_id, json.dumps(items), stamp(now)),
                    )
                else:
                    card_id = card["id"]
                    conn.execute(
                        "UPDATE catch_up_cards SET items_json = ? WHERE id = ?",
                        (json.dumps(items), card_id),
                    )
                conn.executemany(
                    "UPDATE reminders SET catch_up_id = ? WHERE id = ?",
                    [(card_id, row["id"]) for row in missed],
                )
                card = conn.execute(
                    "SELECT * FROM catch_up_cards WHERE id = ?", (card_id,)
                ).fetchone()
            if card is not None:
                card = self._drop_stale(conn, card, now)
        if card is None:
            return None
        return {
            "id": card["id"],
            "items": json.loads(card["items_json"]),
            "created_at": card["created_at"],
        }

    @staticmethod
    def _drop_stale(
        conn: sqlite3.Connection, card: sqlite3.Row, now: datetime
    ) -> sqlite3.Row | None:
        """Leave out items shown for longer than CATCH_UP_KEEP; an emptied card is closed."""
        items = json.loads(card["items_json"])
        cutoff = now - CATCH_UP_KEEP
        kept = [
            item
            for item in items
            # Items saved before added_at existed age from the card's creation.
            if datetime.fromisoformat(item.get("added_at") or card["created_at"]) >= cutoff
        ]
        if len(kept) == len(items):
            return card
        return _save_items(conn, card["id"], kept, now)

    def dismiss_catch_up_item(
        self, ctx: OwnerContext, card_id: str, reminder_id: str, request_id: str
    ) -> dict:
        """Take one item off the card for good; the last one closes the card."""

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT * FROM catch_up_cards WHERE id = ? AND owner_id = ?",
                (card_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That catch-up card was not found.")
            items = json.loads(row["items_json"])
            kept = [item for item in items if item["reminder_id"] != reminder_id]
            if len(kept) == len(items):
                raise DomainError("not_found", "That item is no longer on the card.")
            _save_items(conn, card_id, kept, self.clock.now())
            return {"id": card_id, "reminder_id": reminder_id, "dismissed": True}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "reminders.dismiss_item",
                {"card": card_id, "reminder": reminder_id},
                mutation,
                self.clock,
            )

    def dismiss_catch_up(self, ctx: OwnerContext, card_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT id FROM catch_up_cards WHERE id = ? AND owner_id = ?",
                (card_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise DomainError("not_found", "That catch-up card was not found.")
            conn.execute(
                "UPDATE catch_up_cards SET dismissed_at = COALESCE(dismissed_at, ?) WHERE id = ?",
                (stamp(self.clock.now()), card_id),
            )
            return {"id": card_id, "dismissed": True}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "reminders.dismiss",
                {"card": card_id},
                mutation,
                self.clock,
            )

    def due(self, ctx: OwnerContext, now: datetime) -> list[Reminder]:
        """Deliver what is due now. Returns the reminders that were delivered."""
        with self.db.read() as conn:
            settings = _settings(conn, ctx)
            zone = ZoneInfo(owner_timezone(conn, ctx))
        delivered: list[Reminder] = []
        with self.db.write() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE owner_id = ?"
                f" AND state IN ({_marks(PENDING)}) AND due_at <= ? AND due_at >= ?"
                " ORDER BY due_at, id",
                (ctx.owner_id, *PENDING, stamp(now), stamp(now - GRACE)),
            ).fetchall()
            for row in rows:
                if not self._pending_allowed(conn, ctx, row, now):
                    conn.execute(
                        "UPDATE reminders SET state='withdrawn', updated_at=? WHERE id=?",
                        (stamp(now), row["id"]),
                    )
                    continue
                state = "delivered"
                first_time = row["delivered_at"] is None
                if row["is_action"] and first_time:
                    if (
                        _actions_delivered_on(conn, ctx, now, zone)
                        >= settings["max_action_reminders"]
                    ):
                        state = "held"
                conn.execute(
                    "UPDATE reminders SET state = ?, delivered_at = COALESCE(delivered_at, ?),"
                    " updated_at = ? WHERE id = ?",
                    (
                        state,
                        stamp(now) if state == "delivered" else None,
                        stamp(now),
                        row["id"],
                    ),
                )
                if state == "delivered":
                    delivered.append(Reminder.from_row(_row(conn, row["id"])))
        for reminder in delivered:
            refs = dict(reminder.channel_refs)
            for channel in self.channels:
                if channel.name == "browser" and not settings["browser_notifications"]:
                    continue
                try:
                    refs[channel.name] = channel.deliver(reminder)
                except Exception:  # noqa: BLE001 - one channel failing must not stop others
                    log.warning("channel %s failed for reminder %s", channel.name, reminder.id)
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE reminders SET channel_refs_json = ? WHERE id = ?",
                    (json.dumps(refs), reminder.id),
                )
            if reminder.target_kind == "morning_prompt" and self.on_morning is not None:
                try:
                    self.on_morning(ctx)
                except DomainError as exc:  # no availability yet: Today asks instead
                    log.info("morning plan skipped: %s", exc.message)
        return delivered

    # Owner actions

    def snooze(
        self, ctx: OwnerContext, reminder_id: str, minutes: int, request_id: str
    ) -> Reminder:
        if not isinstance(minutes, int) or not 1 <= minutes <= MAX_SNOOZE_MINUTES:
            raise DomainError("invalid", f"Snooze for 1 to {MAX_SNOOZE_MINUTES} minutes.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _owned(conn, ctx, reminder_id)
            if row["state"] not in {"scheduled", "snoozed", "delivered", "held"}:
                raise DomainError("conflict", f"A {row['state']} reminder cannot be snoozed.")
            settings = _settings(conn, ctx)
            zone = ZoneInfo(owner_timezone(conn, ctx))
            due = _out_of_quiet(self.clock.now() + timedelta(minutes=minutes), settings, zone)
            conn.execute(
                "UPDATE reminders SET state = 'snoozed', due_at = ?, updated_at = ? WHERE id = ?",
                (stamp(due), stamp(self.clock.now()), reminder_id),
            )
            return {"id": reminder_id}

        payload = {"reminder_id": reminder_id, "minutes": minutes}
        return self._owner_change(ctx, request_id, "reminders.snooze", payload, mutation)

    def skip(self, ctx: OwnerContext, reminder_id: str, request_id: str) -> Reminder:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = _owned(conn, ctx, reminder_id)
            if row["state"] not in {"scheduled", "snoozed", "delivered", "held"}:
                raise DomainError("conflict", f"A {row['state']} reminder cannot be skipped.")
            conn.execute(
                "UPDATE reminders SET state = 'skipped', updated_at = ? WHERE id = ?",
                (stamp(self.clock.now()), reminder_id),
            )
            return {"id": reminder_id}

        payload = {"reminder_id": reminder_id}
        return self._owner_change(ctx, request_id, "reminders.skip", payload, mutation)

    def list(self, ctx: OwnerContext, state: str | None = None) -> list[Reminder]:
        if state is not None and state not in REMINDER_STATES:
            raise DomainError("invalid", f"Unknown reminder state: {state}.")
        sql = "SELECT * FROM reminders WHERE owner_id = ?"
        params: list = [ctx.owner_id]
        if state is not None:
            sql += " AND state = ?"
            params.append(state)
        with self.db.read() as conn:
            rows = conn.execute(sql + " ORDER BY due_at, id", params).fetchall()
        return [Reminder.from_row(row) for row in rows]

    def _owner_change(
        self,
        ctx: OwnerContext,
        request_id: str,
        operation: str,
        payload: dict,
        mutation: Callable[[sqlite3.Connection], dict],
    ) -> Reminder:
        with self.db.write() as conn:
            result = apply_once(conn, ctx, request_id, operation, payload, mutation, self.clock)
            if result.get("deleted") is True:
                raise DomainError("not_found", "That reminder was not found.")
            return Reminder.from_row(_owned(conn, ctx, result["id"]))

    # Reconciliation

    def _pending_allowed(self, conn, ctx, reminder, now) -> bool:
        check = getattr(self.routine, "pending_allowed", None)
        return check is None or check(conn, ctx, reminder, now) is not False

    def _wanted(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        settings: dict,
        zone: ZoneInfo,
        days: list[date],
        routine: list[dict],
    ) -> dict[tuple[str, str, str], dict]:
        """Every reminder that should exist, keyed by (target kind, target ID, occurrence)."""
        wanted: dict[tuple[str, str, str], dict] = {}

        def want(kind: str, target: str, occurrence: str, when: datetime, **fields) -> None:
            if fields.pop("drop_in_quiet", False) and _in_quiet(when, settings, zone):
                return
            wanted[(kind, target, occurrence)] = {
                "original": when,
                "due": _out_of_quiet(when, settings, zone),
                **fields,
            }

        commission_at = parse_clock_time(settings["commission_time"], "commission time")
        actions = conn.execute(
            "SELECT id, workspace_id, kind, title, due_at, planned_on FROM actions"
            " WHERE owner_id = ? AND state IN ('accepted', 'in_progress')"
            " AND (due_at IS NOT NULL OR (kind != 'todo' AND planned_on IS NOT NULL))",
            (ctx.owner_id,),
        ).fetchall()
        for action in actions:
            if action["due_at"] is not None:
                occurrence, when = "due", datetime.fromisoformat(action["due_at"])
            else:
                occurrence = action["planned_on"]
                when = datetime.combine(date.fromisoformat(occurrence), commission_at, zone)
            want(
                "action",
                action["id"],
                occurrence,
                when,
                title=action["title"],
                workspace_id=action["workspace_id"],
                is_action=True,
                on_calendar=True,
            )
        if settings["weekly_checkin_day"] is not None:
            at = parse_clock_time(settings["weekly_checkin_time"], "check-in time")
            for day in days:
                if day.weekday() == settings["weekly_checkin_day"]:
                    when = datetime.combine(day, at, zone)
                    # On the calendar too, so it reaches the phone while the Mac sleeps.
                    want(
                        "weekly_checkin",
                        "weekly",
                        day.isoformat(),
                        when,
                        title="Weekly check-in",
                        on_calendar=True,
                    )
        if settings["morning_prompt"] is not None:
            at = parse_clock_time(settings["morning_prompt"], "morning prompt")
            for day in days:
                when = datetime.combine(day, at, zone)
                want("morning_prompt", "morning", day.isoformat(), when, title="Plan your day")
        for occurrence in routine:
            want(
                "routine",
                str(occurrence["id"]),
                stamp(occurrence["at"]),
                occurrence["at"],
                title=occurrence.get("title") or occurrence.get("kind", "Routine"),
                on_calendar=bool(occurrence.get("calendar")),
                is_action=bool(occurrence.get("is_action", False)),
                drop_in_quiet=True,
            )
        return wanted

    def _reconcile(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        wanted: dict[tuple[str, str, str], dict],
        now: datetime,
        today_start: datetime,
    ) -> None:
        late = now - GRACE
        stamp_now = stamp(now)
        existing = {
            (row["target_kind"], row["target_id"], row["occurrence"]): row
            for row in conn.execute("SELECT * FROM reminders WHERE owner_id = ?", (ctx.owner_id,))
        }
        for key, spec in wanted.items():
            row = existing.get(key)
            original, due = stamp(spec["original"]), stamp(spec["due"])
            if row is None:
                if spec["due"] < late:
                    continue  # it never existed in time to be due; nothing to catch up on
                conn.execute(
                    "INSERT INTO reminders (id, owner_id, target_kind, target_id, occurrence,"
                    " workspace_id, title, is_action, on_calendar, due_at, original_due_at,"
                    " state, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?)",
                    (
                        uuid.uuid4().hex,
                        ctx.owner_id,
                        *key,
                        spec.get("workspace_id"),
                        spec["title"],
                        int(spec.get("is_action", False)),
                        int(spec.get("on_calendar", False)),
                        due,
                        original,
                        stamp_now,
                        stamp_now,
                    ),
                )
                continue
            # Existing scheduled habit rows predate capped-source classification.
            # Carry the current source contract forward without changing snooze state.
            if row["is_action"] != int(spec.get("is_action", False)):
                conn.execute(
                    "UPDATE reminders SET is_action=?, updated_at=? WHERE id=?",
                    (int(spec.get("is_action", False)), stamp_now, row["id"]),
                )
            moved = row["original_due_at"] != original
            reopened = row["state"] == "withdrawn" or (moved and row["state"] not in OPEN_ROWS)
            if (row["state"] in OPEN_ROWS and moved) or (reopened and spec["due"] >= late):
                # The owner moved or reopened the target. Old misses and skips are never
                # re-sent at their old time.
                conn.execute(
                    "UPDATE reminders SET due_at = ?, original_due_at = ?, title = ?,"
                    " state = 'scheduled', delivered_at = NULL, catch_up_id = NULL,"
                    " updated_at = ? WHERE id = ?",
                    (due, original, spec["title"], stamp_now, row["id"]),
                )
            elif row["title"] != spec["title"] or (
                row["state"] in OPEN_ROWS
                and row["on_calendar"] != int(spec.get("on_calendar", False))
            ):
                conn.execute(
                    "UPDATE reminders SET title = ?, on_calendar = ?, updated_at = ? WHERE id = ?",
                    (
                        spec["title"],
                        int(spec.get("on_calendar", False))
                        if row["state"] in OPEN_ROWS
                        else row["on_calendar"],
                        stamp_now,
                        row["id"],
                    ),
                )
        horizon_start = stamp(today_start)
        for key, row in existing.items():
            if row["state"] not in OPEN_ROWS:
                continue
            if not self._pending_allowed(conn, ctx, row, now):
                conn.execute(
                    "UPDATE reminders SET state='withdrawn', updated_at=? WHERE id=?",
                    (stamp_now, row["id"]),
                )
                continue
            if key in wanted:
                continue
            # Actions are checked whenever they changed; other kinds only inside the horizon,
            # so yesterday's unsent reminders are left to become catch-up items.
            if row["target_kind"] == "action" or row["original_due_at"] >= horizon_start:
                conn.execute(
                    "UPDATE reminders SET state = 'withdrawn', updated_at = ? WHERE id = ?",
                    (stamp_now, row["id"]),
                )


def tick_all(db: Database, clock: Clock, now: datetime, **wiring) -> None:
    """Run one tick for every owner. Called once a minute by the worker."""
    scheduler = ReminderScheduler(db, clock, **wiring)
    with db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners ORDER BY id")]
    for owner_id in owners:
        ctx = OwnerContext(owner_id=owner_id, auth_session_id="worker:reminders")
        try:
            scheduler.tick(ctx, now)
        except Exception:  # noqa: BLE001 - one owner's failure must not stop the others
            log.exception("reminder tick failed for an owner")


def morning_plans(
    workspaces, planner, then: Callable[[OwnerContext, list], None] | None = None
) -> Callable[[OwnerContext], None]:
    """When the morning prompt fires, prepare today's plan in every workspace, then hand
    the (workspace title, plan) pairs to `then` (the Telegram morning message)."""

    def prepare(ctx: OwnerContext) -> None:
        plans = []
        for workspace in workspaces.list(ctx):
            try:
                plans.append((workspace["title"], planner.open_today(ctx, workspace["id"])))
            except DomainError as exc:  # no weekly availability yet: Today will ask
                log.info("morning plan skipped: %s", exc.message)
        if then is not None:
            try:
                then(ctx, plans)
            except Exception:  # noqa: BLE001 - the plans are made; the message is extra
                log.exception("morning message failed")

    return prepare


def _validate_setting(key: str, value):
    if key not in DEFAULT_SETTINGS:
        raise DomainError("invalid", f"Unknown reminder setting: {key}.")
    if key in {"quiet_start", "quiet_end", "weekly_checkin_time", "commission_time"}:
        return parse_clock_time(value, key.replace("_", " ")).strftime("%H:%M")
    if key == "evening_summary_time":
        if value is None:
            return None
        parsed = parse_clock_time(value, "evening summary time")
        if parsed < time(17, 0):
            raise DomainError("invalid", "The evening summary comes at 17:00 or later.")
        return parsed.strftime("%H:%M")
    if key == "morning_prompt":
        if value is None:
            return None
        return parse_clock_time(value, "morning prompt").strftime("%H:%M")
    if key == "max_action_reminders":
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 3:
            raise DomainError("invalid", "At most three action reminders a day.")
        return value
    if key == "weekly_checkin_day":
        if value is not None and (not isinstance(value, int) or not 0 <= value <= 6):
            raise DomainError("invalid", "The check-in day is 0 (Monday) to 6 (Sunday).")
        return value
    if not isinstance(value, bool):
        raise DomainError("invalid", f"{key} is on or off.")
    return value


def owner_settings(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    """The owner's reminder settings, with defaults filled in."""
    return _settings(conn, ctx)


def in_quiet_hours(when: datetime, settings: dict, zone: ZoneInfo) -> bool:
    return _in_quiet(when, settings, zone)


def _settings(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
    row = conn.execute(
        "SELECT settings_json FROM reminder_settings WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchone()
    return {**DEFAULT_SETTINGS, **(json.loads(row["settings_json"]) if row else {})}


def _quiet_bounds(settings: dict) -> tuple[time, time]:
    return (
        parse_clock_time(settings["quiet_start"], "quiet start"),
        parse_clock_time(settings["quiet_end"], "quiet end"),
    )


def _in_quiet(when: datetime, settings: dict, zone: ZoneInfo) -> bool:
    start, end = _quiet_bounds(settings)
    local = when.astimezone(zone).time()
    if start == end:
        return False
    if start > end:  # wraps past midnight, as 22:00 to 08:00 does
        return local >= start or local < end
    return start <= local < end


def _out_of_quiet(when: datetime, settings: dict, zone: ZoneInfo) -> datetime:
    """Move a time inside quiet hours to the moment they end."""
    if not _in_quiet(when, settings, zone):
        return when
    start, end = _quiet_bounds(settings)
    local = when.astimezone(zone)
    day = local.date()
    if start > end and local.time() >= start:
        day += timedelta(days=1)
    return datetime.combine(day, end, zone)


def _actions_delivered_on(
    conn: sqlite3.Connection, ctx: OwnerContext, now: datetime, zone: ZoneInfo
) -> int:
    day_start = datetime.combine(now.astimezone(zone).date(), time(), zone)
    row = conn.execute(
        "SELECT COUNT(*) FROM reminders WHERE owner_id = ? AND is_action = 1"
        " AND delivered_at >= ? AND delivered_at < ?",
        (ctx.owner_id, stamp(day_start), stamp(day_start + timedelta(days=1))),
    ).fetchone()
    return row[0]


def _save_items(
    conn: sqlite3.Connection, card_id: str, items: list[dict], now: datetime
) -> sqlite3.Row | None:
    """Write the card's items; with none left the card is closed and None returned."""
    if items:
        conn.execute(
            "UPDATE catch_up_cards SET items_json = ? WHERE id = ?", (json.dumps(items), card_id)
        )
        return conn.execute("SELECT * FROM catch_up_cards WHERE id = ?", (card_id,)).fetchone()
    conn.execute(
        "UPDATE catch_up_cards SET items_json = '[]', dismissed_at = COALESCE(dismissed_at, ?)"
        " WHERE id = ?",
        (stamp(now), card_id),
    )
    return None


def _card_item(reminder: Reminder, now: datetime) -> dict:
    return {
        "added_at": stamp(now),
        "reminder_id": reminder.id,
        "target_kind": reminder.target_kind,
        "target_id": reminder.target_id,
        "workspace_id": reminder.workspace_id,
        "title": reminder.title,
        "due_at": reminder.due_at.isoformat(),
        "options": ACTION_OPTIONS if reminder.target_kind == "action" else ["open", "dismiss"],
    }


def _owned(conn: sqlite3.Connection, ctx: OwnerContext, reminder_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM reminders WHERE id = ? AND owner_id = ?", (reminder_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That reminder was not found.")
    return row


def _row(conn: sqlite3.Connection, reminder_id: str) -> sqlite3.Row:
    return conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()


def _marks(values: tuple) -> str:
    return ", ".join("?" for _ in values)
