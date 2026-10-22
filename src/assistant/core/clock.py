"""Time. Everything is stored in UTC; local dates come from the owner's timezone."""

from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    def now(self) -> datetime: ...

    def local_date(self, timezone: str) -> date: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def local_date(self, timezone: str) -> date:
        return self.now().astimezone(ZoneInfo(timezone)).date()


class FrozenClock:
    """A clock that only moves when told to. Used by tests and replays."""

    def __init__(self, at: datetime) -> None:
        if at.tzinfo is None:
            raise ValueError("FrozenClock needs an aware datetime")
        self._at = at.astimezone(UTC)

    def now(self) -> datetime:
        return self._at

    def local_date(self, timezone: str) -> date:
        return self._at.astimezone(ZoneInfo(timezone)).date()

    def set(self, at: datetime) -> None:
        if at.tzinfo is None:
            raise ValueError("FrozenClock needs an aware datetime")
        self._at = at.astimezone(UTC)

    def advance(self, **delta: float) -> None:
        self._at += timedelta(**delta)


def stamp(at: datetime) -> str:
    """A UTC timestamp with fixed-width microseconds, so stored stamps sort as text."""
    return at.astimezone(UTC).isoformat(timespec="microseconds")
