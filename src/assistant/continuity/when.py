"""Time phrases in a question about the past (memory research R7).

"What did we do last Tuesday?", "the thing from yesterday", "kal kya padha tha": LongMemEval
found that turning the phrase into a date range and filtering by it is the biggest single
help for questions about when something was said. `date_range` finds one phrase and returns
the range it means (both ends inclusive, in his own time zone) with the rest of the question.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_DAY_RE = "|".join(_DAYS) + "|" + "|".join(d[:3] for d in _DAYS)
_MONTH_RE = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}

_PATTERNS = [
    ("today", re.compile(r"\b(today|aaj|earlier today|this morning)\b", re.I)),
    ("yesterday", re.compile(r"\b(yesterday|kal|last night)\b", re.I)),
    ("ago", re.compile(r"\b(\d+|a|an|one|two|three|four|five|six)\s+(day|week)s?\s+ago\b", re.I)),
    ("last_day", re.compile(rf"\b(?:last|on|pichhle|pichle)\s+({_DAY_RE})\b", re.I)),
    ("this_week", re.compile(r"\b(this week|is hafte)\b", re.I)),
    ("last_week", re.compile(r"\b(last week|pichhle hafte|pichle hafte|previous week)\b", re.I)),
    ("this_month", re.compile(r"\b(this month|is mahine)\b", re.I)),
    ("last_month", re.compile(r"\b(last month|pichhle mahine|pichle mahine)\b", re.I)),
    ("on_date", re.compile(rf"\b(?:on\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE})\b", re.I)),
    ("on_date_us", re.compile(rf"\b(?:on\s+)?({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)),
    ("iso", re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")),
]


@dataclass(frozen=True)
class Range:
    since: date
    until: date
    phrase: str
    rest: str


def date_range(text: str, today: date) -> Range | None:
    for name, pattern in _PATTERNS:
        match = pattern.search(text)
        if match is None:
            continue
        span = _span(name, match, today)
        if span is None:
            continue
        rest = " ".join((text[: match.start()] + " " + text[match.end() :]).split())
        return Range(span[0], span[1], match.group(0), rest)
    return None


def _span(name: str, match: re.Match, today: date) -> tuple[date, date] | None:
    monday = today - timedelta(days=today.weekday())
    if name == "today":
        return today, today
    if name == "yesterday":
        day = today - timedelta(days=1)
        return day, day
    if name == "ago":
        raw = match.group(1).lower()
        count = int(raw) if raw.isdigit() else _NUMBER[raw]
        if match.group(2).lower() == "day":
            day = today - timedelta(days=count)
            return day, day
        start = monday - timedelta(weeks=count)
        return start, start + timedelta(days=6)
    if name == "last_day":
        wanted = next(i for i, d in enumerate(_DAYS) if d.startswith(match.group(1).lower()[:3]))
        back = (today.weekday() - wanted) % 7 or 7
        day = today - timedelta(days=back)
        return day, day
    if name == "this_week":
        return monday, today
    if name == "last_week":
        start = monday - timedelta(weeks=1)
        return start, start + timedelta(days=6)
    if name == "this_month":
        return today.replace(day=1), today
    if name == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if name in ("on_date", "on_date_us"):
        day_text, month_text = match.groups() if name == "on_date" else match.groups()[::-1]
        month = _MONTHS.index(month_text.lower()[:3]) + 1
        try:
            day = date(today.year, month, int(day_text))
        except ValueError:
            return None
        if day > today:
            day = day.replace(year=today.year - 1)
        return day, day
    if name == "iso":
        try:
            day = date.fromisoformat(match.group(1))
        except ValueError:
            return None
        return day, day
    return None
