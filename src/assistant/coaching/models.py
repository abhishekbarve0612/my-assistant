"""Coaching records: action drafts, the action state machine, and daily plans."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

ACTION_KINDS = ("suggestion", "commitment", "open_question", "todo")
ACTION_STATES = ("suggested", "accepted", "in_progress", "completed", "deferred", "dropped")
GOAL_STATES = ("active", "paused", "achieved", "dropped")

# Which states each state may move to. Completed and dropped are final.
ACTION_TRANSITIONS = {
    "suggested": {"accepted", "dropped"},
    "accepted": {"in_progress", "completed", "deferred", "dropped"},
    "in_progress": {"completed", "deferred", "dropped"},
    "deferred": {"accepted", "in_progress", "dropped"},
    "completed": set(),
    "dropped": set(),
}
GOAL_TRANSITIONS = {
    "active": {"paused", "achieved", "dropped"},
    "paused": {"active", "dropped"},
    "achieved": set(),
    "dropped": set(),
}
# Fields the owner may correct while accepting a suggestion.
CORRECTABLE = ("title", "minutes", "finish_condition")


@dataclass(frozen=True)
class ActionDraft:
    """A proposed action. The assistant drafts these; the owner makes them real."""

    kind: str
    goal_id: str | None
    title: str
    reason: str
    minutes: int
    finish_condition: str
    smaller_version: str | None
    origin_message_id: str | None
    due_at: datetime | None = None
    smaller_minutes: int | None = None
    refs: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class DailyPlan:
    id: str
    local_date: str
    revision: str
    available_minutes: int
    action_ids: list[str]
    # One entry per slot: primary, review (recall questions), or an optional stretch.
    items: list[dict] = field(default_factory=list)
    # Accepted work from earlier days, waiting for a shrink/defer/drop decision.
    missed: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "local_date": self.local_date,
            "revision": self.revision,
            "available_minutes": self.available_minutes,
            "action_ids": self.action_ids,
            "items": self.items,
            "missed": self.missed,
        }
