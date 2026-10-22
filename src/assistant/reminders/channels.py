"""Delivery channels behind the ReminderChannel port.

In-app cards and browser notifications are shown by the web client: delivering records
that the reminder is ready for it. The calendar channel writes events ahead of time, so the
owner's phone shows them even while the Mac sleeps.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from assistant.core.clock import Clock, stamp
from assistant.reminders.models import Reminder

if TYPE_CHECKING:
    from assistant.calendar.port import CalendarPort

EVENT_MINUTES = 15


def calendar_key(reminder: Reminder) -> str:
    """One event per action however often it is replanned; otherwise one per reminder."""
    return reminder.target_id if reminder.target_kind == "action" else reminder.id


class InAppChannel:
    name = "in_app"

    def __init__(self, clock: Clock) -> None:
        self.clock = clock

    def deliver(self, reminder: Reminder) -> dict:
        return {"shown_at": stamp(self.clock.now())}

    def withdraw(self, reminder: Reminder) -> None:
        return None


class BrowserNotificationChannel:
    """Used only when the owner turned browser notifications on in reminder settings."""

    name = "browser"

    def __init__(self, clock: Clock) -> None:
        self.clock = clock

    def deliver(self, reminder: Reminder) -> dict:
        return {"notify_at": stamp(self.clock.now())}

    def withdraw(self, reminder: Reminder) -> None:
        return None


class GoogleCalendarChannel:
    name = "calendar"

    def __init__(self, port: CalendarPort) -> None:
        self.port = port

    def deliver(self, reminder: Reminder) -> dict:
        start = reminder.due_at
        event_id = self.port.upsert_event(
            calendar_key(reminder), reminder.title, start, start + timedelta(minutes=EVENT_MINUTES)
        )
        return {"event_id": event_id}

    def withdraw(self, reminder: Reminder) -> None:
        self.port.delete_event(calendar_key(reminder))
