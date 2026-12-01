"""Scheduled contact limits. Only days with a delivered check-in count as silence."""

from datetime import date, timedelta


def should_replan(document: dict, today: str, since: str, last_practiced: str = "") -> bool:
    reports = [
        report
        for report in document["checkins"]
        if report["local_date"] < today and report["created_at"] >= since
    ]
    last_response = max(
        last_practiced,
        document["settings"].get("last_reply_date", ""),
        max((report["local_date"] for report in reports), default=""),
    )
    silent_days = {
        item["local_date"]
        for item in document["deliveries"]
        if item["kind"] == "evening"
        and item["state"] == "sent"
        and item["created_at"] >= since
        and last_response < item["local_date"] < today
    }
    if len(silent_days) >= 10:
        return True
    # Multiple reports from a single day cannot trigger replanning.
    by_day = {report["local_date"]: report for report in reports}
    recent = [by_day[day] for day in sorted(by_day)[-3:]]
    return (
        len(recent) == 3
        and len({report["track_id"] for report in recent}) == 1
        and all(report["state"] in {"too_much", "blocked"} for report in recent)
    )


def next_contact(document: dict, track: dict, today: str) -> tuple[str | None, bool]:
    """Return the next reset/weekly slot and whether the reconnection period has ended."""
    prefix = f"replan:{track['id']}:{track['replan_key']}:"
    contacts = sorted(
        (item for item in document["deliveries"] if item["key"].startswith(prefix)),
        key=lambda item: item["local_date"],
    )
    if not contacts:
        return "reset", False
    if track.get("replan_discussion_started"):
        return None, False
    if len(contacts) >= 5 and contacts[-1]["state"] != "dispatching":
        return None, True
    if date.fromisoformat(today) < date.fromisoformat(contacts[-1]["local_date"]) + timedelta(
        days=7
    ):
        return None, False
    if len(contacts) >= 5:
        return None, True
    return f"weekly_{len(contacts)}", False
