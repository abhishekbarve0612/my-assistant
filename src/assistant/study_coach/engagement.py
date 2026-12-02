"""Scheduled contact limits. Only days with a delivered check-in count as silence; repeated
difficulty is the teacher's judgement (its check_in move), not a counter here."""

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
    return len(silent_days) >= 10


def next_contact(document: dict, track: dict, today: str) -> tuple[str | None, bool]:
    """Return the next reset/weekly slot and whether the reconnection period has ended."""
    prefix = f"replan:{track['id']}:{track['replan_key']}:"
    contacts = [
        item for item in document["deliveries"]
        if item["key"].startswith(prefix) and item["state"] != "failed"
    ] + [
        item for key, item in document["prepared"].items()
        if key.startswith(prefix) and item["move"] == "skip"
    ]
    contacts.sort(key=lambda item: item["local_date"])
    if not contacts:
        return "reset", False
    if track.get("replan_discussion_started"):
        return None, False
    if len(contacts) >= 5 and contacts[-1].get("state") != "dispatching":
        return None, True
    if date.fromisoformat(today) < date.fromisoformat(contacts[-1]["local_date"]) + timedelta(
        days=7
    ):
        return None, False
    if len(contacts) >= 5:
        return None, True
    return f"weekly_{len(contacts)}", False
