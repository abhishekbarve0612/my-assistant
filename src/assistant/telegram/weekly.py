"""The Sunday summary of the week (scope review item 18), sent to the linked Telegram chat.

At the weekly check-in time (reminder settings: Sunday 19:00 by default; off when the day is
unset), this week's check-in is made (the same one Plan > Check-in shows) and sent with the week in numbers:
practice of each kind, days with any practice, and last week's total beside it. With a live
model it waits up to NOTE_WAIT for the check-in's note. Counts only, no model needed, so demo
mode has it too. Personal (Me) goals are left out, as in the daily messages.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import stamp
from assistant.core.contracts import OwnerContext


# (key, label, table, when column, extra condition): practice counted in a week.
COUNTS = [
    ("attempts", "answers practised", "attempts", "created_at", ""),
    ("recall", "recall questions reviewed", "recall_reviews", "created_at", ""),
    ("interviews", "mock interviews", "interview_sessions", "ended_at", " AND state = 'ended'"),
    ("dsa", "DSA problems worked", "dsa_sessions", "created_at", ""),
    ("labs", "lab runs", "lab_runs", "created_at", ""),
    ("projects", "project tasks finished", "practice_sessions", "ended_at",
     " AND state = 'finished'"),
]  # fmt: skip


def week_bounds(week_start: date, zone: ZoneInfo) -> tuple[str, str]:
    start = datetime.combine(week_start, time(), zone)
    return stamp(start), stamp(start + timedelta(days=7))


def week_numbers(conn, ctx: OwnerContext, week_start: date, zone: ZoneInfo) -> dict:
    """What was practised in the local week starting `week_start` (a Monday), as counts."""
    start, end = week_bounds(week_start, zone)
    counts, stamps = {}, []
    for key, _, table, column, extra in COUNTS:
        rows = conn.execute(
            f"SELECT {column} FROM {table} WHERE owner_id = ? AND {column} >= ?"
            f" AND {column} < ?{extra}",
            (ctx.owner_id, start, end),
        ).fetchall()
        counts[key] = len(rows)
        stamps += [row[0] for row in rows]
    days = {datetime.fromisoformat(at).astimezone(zone).date() for at in stamps}
    return {**counts, "days": len(days), "total": sum(counts.values())}


def is_time(now: datetime, zone: ZoneInfo, settings: dict) -> bool:
    """At or after the weekly check-in time, on its day (owner reminder settings)."""
    day, at = settings.get("weekly_checkin_day"), settings.get("weekly_checkin_time")
    local = now.astimezone(zone)
    if day is None or at is None or local.weekday() != day:
        return False
    return local.time() >= time.fromisoformat(at)


def weekly_text(checkin: dict, numbers: dict, before: dict) -> str:
    lines = ["📅 Your week"]
    if checkin["note"]:
        lines += ["", checkin["note"]]
    practised = [f"• {numbers[key]} {label}" for key, label, *_ in COUNTS if numbers.get(key)]
    if practised:
        lines += ["", f"Practice on {numbers['days']} of 7 days", *practised]
        if before["total"]:
            change = numbers["total"] - before["total"]
            if change:
                direction = "more" if change > 0 else "fewer"
                lines.append(f"{abs(change)} {direction} than last week ({before['total']}).")
            else:
                lines.append("The same as last week.")
    else:
        lines += ["", "No practice recorded this week. One small session tomorrow is plenty."]
    summary = checkin["summary"]
    for goal in summary["goals"]:
        if goal["personal"] or not (goal["completed"] or goal["dropped"]):
            continue
        lines += ["", goal["title"]]
        lines += [f"✓ {title}" for title in goal["completed"]]
        lines += [f"✗ dropped: {title}" for title in goal["dropped"]]
    if summary["todos"]["completed"]:
        lines += ["", "To-dos", *[f"✓ {title}" for title in summary["todos"]["completed"]]]
    titles = {g["goal_id"]: g["title"] for g in summary["goals"] if not g["personal"]}
    focus = [titles[g] for g in summary["focus"] if g in titles]
    if focus:
        lines += ["", "Next week: " + ", ".join(focus)]
    if any(p["state"] == "suggested" for p in checkin["proposals"]):
        lines += ["", "The check-in in the app has a suggested change to a goal."]
    return "\n".join(lines)
