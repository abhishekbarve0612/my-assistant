"""Owner-authored setup for a bounded fictional conversation."""

from typing import Literal

from pydantic import Field

from assistant.mentor.habit_models import Strict


class RehearsalInput(Strict):
    situation: str = Field(min_length=1, max_length=1000)
    desired_behavior: str = Field(min_length=1, max_length=1000)
    counterpart_role: str = Field(min_length=1, max_length=1000)
    intensity: Literal["gentle", "ordinary", "challenging"] = "ordinary"
    support_mode: Literal["listen", "perspective", "plan"] = "perspective"
    continuation_of: str | None = Field(default=None, min_length=1, max_length=128)
