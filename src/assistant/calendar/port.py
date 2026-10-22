"""The calendar port, a fake for tests, and the sync that mirrors reminders into it.

The app writes only to its own "Assistant" calendar. Event keys are action IDs (or
reminder IDs for other reminders), so a retried write updates the same event instead of
making a second one. Disconnecting stops every write and keeps all app records.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.reminders.channels import EVENT_MINUTES, GoogleCalendarChannel, calendar_key
from assistant.reminders.models import Reminder

log = logging.getLogger(__name__)

CALENDAR_NAME = "Assistant"
# Reminder states whose event should exist on the calendar.
ON_CALENDAR = ("scheduled", "snoozed", "held", "delivered", "missed")


class CalendarPort(Protocol):
    def ensure_calendar(self) -> str: ...

    def upsert_event(self, key: str, title: str, start: datetime, end: datetime | None) -> str: ...

    def delete_event(self, key: str) -> None: ...


class OAuthPort(Protocol):
    def authorization_url(self, state: str) -> tuple[str, str | None]: ...

    def exchange(self, code: str, code_verifier: str | None) -> None: ...

    def revoke(self) -> None: ...


class FakeCalendar:
    """An in-memory calendar account with one existing personal calendar."""

    def __init__(self) -> None:
        self.calendars: dict[str, str] = {"primary": "Abhishek"}
        self.events: dict[str, dict[str, dict]] = {}
        self.calls: list[tuple] = []
        self.assistant_id: str | None = None
        self.fail_writes: set[int] = set()
        self._writes = 0

    def ensure_calendar(self) -> str:
        self.calls.append(("ensure_calendar",))
        if self.assistant_id is None:
            self.assistant_id = "assistant-calendar"
            self.calendars[self.assistant_id] = CALENDAR_NAME
            self.calls.append(("create_calendar", self.assistant_id))
        return self.assistant_id

    def upsert_event(self, key: str, title: str, start: datetime, end: datetime | None) -> str:
        calendar_id = self.ensure_calendar()
        self.calls.append(("upsert_event", calendar_id, key))
        self._writes += 1
        if self._writes in self.fail_writes:
            raise ConnectionError("simulated network failure")
        self.events.setdefault(calendar_id, {})[key] = {"title": title, "start": start, "end": end}
        return f"event-{key}"

    def delete_event(self, key: str) -> None:
        calendar_id = self.ensure_calendar()
        self.calls.append(("delete_event", calendar_id, key))
        self.events.get(calendar_id, {}).pop(key, None)


class CalendarSync:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        port_factory: Callable[[OwnerContext], CalendarPort | None] | None = None,
        oauth: OAuthPort | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.port_factory = port_factory or (lambda ctx: None)
        self.oauth = oauth

    def status(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = _link(conn, ctx)
        connected = row is not None and row["state"] == "connected"
        return {
            "connected": connected,
            "calendar_name": row["calendar_name"] if connected else None,
        }

    def start_connect(self, ctx: OwnerContext, request_id: str) -> dict:
        """Begin the owner's Google sign-in. The returned URL opens in a new tab."""
        if self.oauth is None:
            raise DomainError(
                "calendar_not_configured",
                "Google Calendar is not set up yet: add the OAuth client file in settings first.",
            )
        state = secrets.token_urlsafe(24)
        url, verifier = self.oauth.authorization_url(state)
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO calendar_links (owner_id, state, calendar_name, oauth_state,"
                " code_verifier, updated_at) VALUES (?, 'pending', ?, ?, ?, ?)"
                " ON CONFLICT(owner_id) DO UPDATE SET oauth_state = excluded.oauth_state,"
                " code_verifier = excluded.code_verifier, updated_at = excluded.updated_at,"
                " state = CASE WHEN state = 'connected' THEN state ELSE 'pending' END",
                (ctx.owner_id, CALENDAR_NAME, state, verifier, now),
            )
        return {"auth_url": url}

    def finish_connect(self, ctx: OwnerContext, state: str, code: str) -> dict:
        """The OAuth callback. The state must match the one this owner was just given."""
        with self.db.write() as conn:
            row = _link(conn, ctx)
            if (
                row is None
                or not row["oauth_state"]
                or not secrets.compare_digest(row["oauth_state"], state)
            ):
                raise DomainError("forbidden", "This sign-in link is not valid any more.")
            verifier = row["code_verifier"]
            # A state is good for one use, even if the exchange below fails.
            conn.execute(
                "UPDATE calendar_links SET oauth_state = NULL, code_verifier = NULL"
                " WHERE owner_id = ?",
                (ctx.owner_id,),
            )
        if self.oauth is None:
            raise DomainError("calendar_not_configured", "Google Calendar is not set up yet.")
        self.oauth.exchange(code, verifier)
        self._mark_connected(ctx)
        return self.status(ctx)

    def connect(self, ctx: OwnerContext, calendar_name: str, request_id: str) -> dict:
        """Mark the calendar connected once credentials exist (used by tests and setup)."""

        def mutation(conn: sqlite3.Connection) -> dict:
            self._connect_row(conn, ctx, calendar_name)
            return {"connected": True, "calendar_name": calendar_name}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "calendar.connect",
                {"calendar_name": calendar_name},
                mutation,
                self.clock,
            )

    def disconnect(self, ctx: OwnerContext, request_id: str) -> dict:
        """Stop all calendar writes and forget the tokens. App records stay as they are."""

        def mutation(conn: sqlite3.Connection) -> dict:
            conn.execute(
                "UPDATE calendar_links SET state = 'disconnected', oauth_state = NULL,"
                " code_verifier = NULL, updated_at = ? WHERE owner_id = ?",
                (stamp(self.clock.now()), ctx.owner_id),
            )
            conn.execute("DELETE FROM calendar_events WHERE owner_id = ?", (ctx.owner_id,))
            return {"connected": False, "calendar_name": None}

        with self.db.write() as conn:
            result = apply_once(
                conn, ctx, request_id, "calendar.disconnect", {}, mutation, self.clock
            )
        if self.oauth is not None:
            try:
                self.oauth.revoke()
            except Exception:  # noqa: BLE001 - local tokens are gone either way
                log.warning("could not revoke the Google token remotely", exc_info=True)
        return result

    def sync(self, ctx: OwnerContext, now: datetime) -> dict:
        """Bring the Assistant calendar in line with the reminders. Safe to repeat."""
        if not self.status(ctx)["connected"]:
            return {"written": 0, "deleted": 0}
        port = self.port_factory(ctx)
        if port is None:
            return {"written": 0, "deleted": 0}
        channel = GoogleCalendarChannel(port)
        desired, tracked = self._plan(ctx)
        written = deleted = 0
        try:
            calendar_id = port.ensure_calendar()
            for key, reminder in desired.items():
                have = tracked.get(key)
                want = (reminder.title, stamp(reminder.due_at))
                if have is not None and (have["title"], have["start_at"]) == want:
                    continue
                refs = channel.deliver(reminder)
                end = reminder.due_at + timedelta(minutes=EVENT_MINUTES)
                self._record(ctx, key, calendar_id, refs["event_id"], reminder, end)
                written += 1
            for key in tracked.keys() - desired.keys():
                port.delete_event(key)
                with self.db.write() as conn:
                    conn.execute(
                        "DELETE FROM calendar_events WHERE owner_id = ? AND key = ?",
                        (ctx.owner_id, key),
                    )
                deleted += 1
        except Exception as exc:  # noqa: BLE001 - the next tick retries from the same plan
            log.warning("calendar sync stopped early: %s", exc)
            return {"written": written, "deleted": deleted, "error": str(exc)}
        return {"written": written, "deleted": deleted}

    def _plan(self, ctx: OwnerContext) -> tuple[dict, dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE owner_id = ? AND on_calendar = 1"
                f" AND state IN ({', '.join('?' for _ in ON_CALENDAR)}) ORDER BY due_at",
                (ctx.owner_id, *ON_CALENDAR),
            ).fetchall()
            tracked = {
                row["key"]: dict(row)
                for row in conn.execute(
                    "SELECT * FROM calendar_events WHERE owner_id = ?", (ctx.owner_id,)
                )
            }
        desired: dict = {}
        for row in rows:  # ordered by time, so an action keeps its latest occurrence
            reminder = Reminder.from_row(row)
            desired[calendar_key(reminder)] = reminder
        return desired, tracked

    def _record(
        self,
        ctx: OwnerContext,
        key: str,
        calendar_id: str,
        event_id: str,
        reminder: Reminder,
        end: datetime,
    ) -> None:
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO calendar_events (owner_id, key, calendar_id, event_id, title,"
                " start_at, end_at, synced_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(owner_id, key) DO UPDATE SET calendar_id = excluded.calendar_id,"
                " event_id = excluded.event_id, title = excluded.title,"
                " start_at = excluded.start_at, end_at = excluded.end_at,"
                " synced_at = excluded.synced_at",
                (
                    ctx.owner_id,
                    key,
                    calendar_id,
                    event_id,
                    reminder.title,
                    stamp(reminder.due_at),
                    stamp(end),
                    stamp(self.clock.now()),
                ),
            )
            conn.execute(
                "UPDATE calendar_links SET calendar_id = ? WHERE owner_id = ?",
                (calendar_id, ctx.owner_id),
            )

    def _mark_connected(self, ctx: OwnerContext) -> None:
        with self.db.write() as conn:
            self._connect_row(conn, ctx, CALENDAR_NAME)

    def _connect_row(self, conn: sqlite3.Connection, ctx: OwnerContext, name: str) -> None:
        now = stamp(self.clock.now())
        conn.execute(
            "INSERT INTO calendar_links (owner_id, state, calendar_name, connected_at,"
            " updated_at) VALUES (?, 'connected', ?, ?, ?)"
            " ON CONFLICT(owner_id) DO UPDATE SET state = 'connected',"
            " calendar_name = excluded.calendar_name, connected_at = excluded.connected_at,"
            " updated_at = excluded.updated_at",
            (ctx.owner_id, name, now, now),
        )


def _link(conn: sqlite3.Connection, ctx: OwnerContext) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM calendar_links WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchone()
