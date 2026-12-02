"""Choose today's direction and compute the study time available to its teacher."""

from datetime import date, time


def schedule_kind(local_time: time, morning: str, evening: str) -> str | None:
    time_value = local_time.strftime("%H:%M")
    if time_value < morning:
        return None
    return "morning" if time_value < evening else "evening"


def select_today(document: dict, day: date, contexts: dict | None = None) -> dict:
    local_date = day.isoformat()
    availability = document["settings"]["availability"]
    minutes = availability.get(("mon", "tue", "wed", "thu", "fri", "sat", "sun")[day.weekday()], 0)
    result = dict(
        local_date=local_date, track=None, milestone=None, available_minutes=minutes, checkin=None
    )
    active = [
        t
        for t in document["tracks"]
        if t["status"] == "active" and (t.get("scheduled_from") or "") <= local_date
    ]
    if not active:
        upcoming = [
            track["scheduled_from"]
            for track in document["tracks"]
            if track["status"] == "active" and track.get("scheduled_from")
        ]
        if upcoming:
            result["reason"] = f"Your new study direction starts on {min(upcoming)}."
        return result
    reports = [r for r in document["checkins"] if r["local_date"] <= local_date]
    last_contact = dict.fromkeys((t["id"] for t in active), "")
    delivered = [item for item in document["deliveries"] if item["state"] == "sent"]
    for entry in [*reports, *delivered]:
        track_id = entry["track_id"]
        if track_id in last_contact and entry["local_date"] < local_date:
            last_contact[track_id] = max(last_contact[track_id], entry["local_date"])
    requests = {
        track["id"]: request
        for track in active
        if (request := track.get("next_session"))
        and request["local_date"] == local_date
        and (request.get("max_minutes") is not None or request["revision"] == track["revision"])
        and (contexts or {}).get(track["id"], {}).get("remaining_minutes", minutes) > 0
    }
    track = min(
        active,
        key=lambda t: (
            t["id"] not in requests,
            last_contact[t["id"]],
            t["target_date"] or "9999",
            t["created_at"],
        ),
    )
    signal = (contexts or {}).get(track["id"], {})
    request = requests.get(track["id"], {})
    result["track"] = {
        k: track.get(k) for k in ("id", "title", "goal", "target_date", "tone", "revision")
    }
    history = sorted(
        (r for r in reports if r["track_id"] == track["id"]), key=lambda r: r["local_date"]
    )
    if history and history[-1]["local_date"] == local_date:
        result["checkin"] = history[-1]
    if not minutes:
        return {**result, "reason": "No study time is scheduled for today."}
    minutes = min(minutes, signal.get("remaining_minutes", minutes))
    if not minutes:
        return {**result, "reason": "Your study time is already spoken for today."}
    if track["weekly_minutes"]:
        minutes = min(
            minutes,
            max(1, round(track["weekly_minutes"] / sum(v > 0 for v in availability.values()))),
        )
    pace = track.get("pace", "balanced")
    previous = [r for r in history if r["local_date"] < local_date]
    successes = len({r["local_date"] for r in previous[-6:] if r["state"] == "completed"})
    if pace == "sustainable":
        cap = 20 if max(successes, signal.get("practice_days", 0)) >= 3 else 12
    else:
        cap = {"balanced": 40, "intensive": 90}[pace]
    minutes = min(minutes, cap)
    cap = request.get("max_minutes")
    if cap is not None:
        minutes = min(minutes, cap)
    result["session_minutes"] = minutes
    # Keep reviewed course work visible. New assignments come from the teacher.
    reviewed = next((
        item for item in document["milestones"]
        if item["track_id"] == track["id"] and item["state"] == "accepted"
        and not item.get("generated_for")
    ), None)
    if reviewed:
        result["milestone"] = {
            **{key: value for key, value in reviewed.items() if key != "quote"},
            "suggested_minutes": min(minutes, reviewed["minutes"]),
            "suggested_smaller_version": reviewed["smaller_version"],
        }
    return result
