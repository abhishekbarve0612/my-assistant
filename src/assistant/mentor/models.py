"""Mentor records shared with other modules (plan: cross-task contracts)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

ROUTINE_KINDS = ("eye_break", "stretch", "lunch", "wind_down", "custom")
BUILT_IN_KINDS = ROUTINE_KINDS[:-1]


@dataclass(frozen=True)
class RoutineItem:
    id: str
    kind: str
    schedule: dict
    enabled: bool
    title: str = ""
    revision: str = ""

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Suggestion:
    id: str
    goal_id: str
    text: str
    minutes: int
    smaller_version: str
    kind: str = "practice"  # or "rest"
    state: str = "suggested"
    local_date: str = ""
    practice_id: str | None = None
    action_id: str | None = None

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Reflection:
    id: str
    summary: str
    next_step: str | None
    personal: bool = True
    care_response: str | None = None
    created_at: str = ""

    def to_json(self) -> dict:
        return asdict(self)
