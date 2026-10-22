"""Reminder records, the owner's reminder settings, and the delivery channel port."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Protocol

from assistant.core.contracts import DomainError

REMINDER_STATES = ("scheduled", "delivered", "snoozed", "skipped", "missed", "held", "withdrawn")
# Reminders still waiting to go out.
PENDING = ("scheduled", "snoozed")
TARGET_KINDS = ("action", "routine", "weekly_checkin", "morning_prompt")

DEFAULT_SETTINGS = {
    "quiet_start": "22:00",
    "quiet_end": "08:00",
    "max_action_reminders": 3,
    "browser_notifications": False,
    # The "plan your day" prompt is opt-in, like every nudge.
    "morning_prompt": None,
    "weekly_checkin_day": 6,  # Sunday; Monday is 0. None turns the reminder off.
    "weekly_checkin_time": "19:00",
    # When an accepted commission is reminded on the day it is planned for.
    "commission_time": "18:00",
    # When the evening summary is written and sent (V2): 17:00 to 23:59, or None for off.
    "evening_summary_time": "18:00",
}


@dataclass(frozen=True)
class Reminder:
    id: str
    target_kind: str
    target_id: str
    due_at: datetime
    state: str
    channel_refs: dict = field(default_factory=dict)
    title: str = ""
    workspace_id: str | None = None
    is_action: bool = False
    original_due_at: datetime | None = None
    on_calendar: bool = False

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Reminder:
        return cls(
            id=row["id"],
            target_kind=row["target_kind"],
            target_id=row["target_id"],
            due_at=datetime.fromisoformat(row["due_at"]),
            state=row["state"],
            channel_refs=json.loads(row["channel_refs_json"]),
            title=row["title"],
            workspace_id=row["workspace_id"],
            is_action=bool(row["is_action"]),
            original_due_at=datetime.fromisoformat(row["original_due_at"]),
            on_calendar=bool(row["on_calendar"]),
        )

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "target_kind": self.target_kind,
            "target_id": self.target_id,
            "workspace_id": self.workspace_id,
            "title": self.title,
            "due_at": self.due_at.isoformat(),
            "original_due_at": self.original_due_at.isoformat() if self.original_due_at else None,
            "state": self.state,
            "is_action": self.is_action,
            "channel_refs": self.channel_refs,
        }


class ReminderChannel(Protocol):
    """Somewhere a reminder can be shown. Calendar delivery is written ahead of time instead."""

    name: str

    def deliver(self, reminder: Reminder) -> dict: ...

    def withdraw(self, reminder: Reminder) -> None: ...


def parse_clock_time(value: str, label: str) -> time:
    try:
        parsed = time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise DomainError("invalid", f"The {label} must look like 22:00.") from exc
    return parsed.replace(second=0, microsecond=0)
