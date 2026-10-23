"""Dates and amounts from one email (V4 task J3).

With a live model, the mail_extract policy reads the message; every item must quote a line
that is really in it. Without one (demo mode), a rule finds lines that name a bill, a
renewal, an interview or a deadline next to a date. Either way the body is used here once
and never stored.
"""

from __future__ import annotations

import re
from datetime import date

KINDS = ("bill", "renewal", "interview", "deadline")
KEYWORDS = {
    "bill": ("bill", "payment due", "amount due", "pay by", "invoice"),
    "renewal": ("renew", "renewal", "expires", "expiry", "subscription"),
    "interview": ("interview",),
    "deadline": ("deadline", "due by", "due on", "submit by", "last date"),
}
MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(20\d\d)\b")
MONTH_DAY = re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)\b")
AMOUNT = re.compile(r"(?:₹|Rs\.?|INR|\$|USD|€|£)\s?\d[\d,]*(?:\.\d{1,2})?", re.IGNORECASE)
MAX_ITEMS = 3


def squash(text: str) -> str:
    return " ".join(text.split())


def find_date(line: str) -> date | None:
    for pattern, order in ((ISO, "ymd"), (DAY_MONTH, "dmy"), (MONTH_DAY, "mdy")):
        match = pattern.search(line)
        if not match:
            continue
        a, b, c = match.groups()
        try:
            if order == "ymd":
                return date(int(a), int(b), int(c))
            if order == "dmy" and b[:3].lower() in MONTHS:
                return date(int(c), MONTHS[b[:3].lower()], int(a))
            if order == "mdy" and a[:3].lower() in MONTHS:
                return date(int(c), MONTHS[a[:3].lower()], int(b))
        except ValueError:
            continue
    return None


def rule_items(subject: str, body: str) -> list[dict]:
    """Lines naming one of KINDS next to a date, quoted exactly."""
    items: list[dict] = []
    for raw in body.splitlines():
        line = squash(raw)
        if not line or len(line) > 400:
            continue
        lowered = line.lower()
        kind = next((k for k in KINDS if any(w in lowered for w in KEYWORDS[k])), None)
        due = find_date(line)
        if kind is None or due is None:
            continue
        amount = AMOUNT.search(line)
        items.append(
            {
                "kind": kind,
                "title": f"{kind.capitalize()}: {squash(subject) or 'from your mail'}"[:200],
                "due_date": due.isoformat(),
                "amount": amount.group(0) if amount else "",
                "quote": line,
            }
        )
        if len(items) == MAX_ITEMS:
            break
    return items
