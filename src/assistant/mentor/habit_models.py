"""Explicit owner inputs for personal habit experiments."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HabitReminder(Strict):
    at: str | None = None
    anchor: Literal["wake", "morning", "lunch", "evening", "night", "sleep"] | None = None
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(
        default_factory=lambda: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    )

    @model_validator(mode="after")
    def one_time_source(self):
        if (self.at is None) == (self.anchor is None):
            raise ValueError("Choose either a reminder time or a routine anchor.")
        return self


class HabitInput(Strict):
    goal_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=120)
    cue: str = Field(min_length=1, max_length=600)
    action: str = Field(min_length=1, max_length=600)
    obstacle: str = Field(max_length=600)
    smaller_action: str = Field(min_length=1, max_length=600)
    review_on: date | None = None
    support_mode: Literal["listen", "perspective", "plan"] = "plan"
    practice_id: str | None = Field(default=None, min_length=1, max_length=128)
    action_id: str | None = Field(default=None, min_length=1, max_length=128)
    base_id: str | None = Field(default=None, min_length=1, max_length=128)
    base_revision: int | None = Field(default=None, ge=1, strict=True)
    reminder: HabitReminder | None = None

    @model_validator(mode="after")
    def proposal_base(self):
        if (self.base_id is None) != (self.base_revision is None):
            raise ValueError("A changed experiment needs its accepted base and revision.")
        return self


class HabitReport(Strict):
    outcome: Literal["done", "smaller", "skipped", "blocked"]
    note: str | None = Field(default=None, max_length=600)
