"""Choose today's track and its study minutes. The step picked here is only the template
fallback's content; the teacher call decides the real assignment."""

import re
from datetime import date, time

from assistant.study_coach.dsa import is_dsa_direction, is_legacy_auto_proposal
from assistant.study_coach.practice_lists import ordered_problems, practice_lists_for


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
    lighten = bool(previous and previous[-1]["state"] in {"too_much", "blocked"})
    if lighten:
        minutes = max(1, minutes // 2)
    lists = practice_lists_for(document, track["id"])
    dsa = bool(lists) or is_dsa_direction(track)
    candidates = [
        m
        for m in document["milestones"]
        if m["track_id"] == track["id"]
        and m["state"] in {"accepted", "proposed"}
        and not m.get("generated_for")
    ]
    blocker = request.get("blocker")
    if blocker:
        topic = f" {_topic_words(blocker)} "
        candidates = [
            item
            for item in candidates
            if any(
                topic in f" {_topic_words(item[field])} "
                for field in ("title", "finish_condition", "smaller_version")
                if item.get(field)
            )
        ]
    if dsa:
        preferred = [item for item in candidates if not is_legacy_auto_proposal(item)]
        candidates = preferred if lists else preferred or candidates
    why = f"This gives you practice toward your goal: {track['goal']}."
    if candidates:
        # Prefer an unoffered step, then the teaching order within equally good fits.
        last_problem = previous[-1]["milestone_id"] if lighten else None
        offered = {}
        for message in delivered:
            if message["local_date"] < local_date and (sent := message.get("milestone")):
                offered[sent["id"]] = max(offered.get(sent["id"], ""), message["local_date"])
        step = min(
            candidates,
            key=lambda m: (
                m["id"] == last_problem and previous[-1]["state"] == "blocked",
                m["minutes"] > minutes,
                m["minutes"] if lighten else 0,
                offered.get(m["id"], ""),
            ),
        )
        why = step.get("why_now") or why
    elif lists:
        problem = ordered_problems(document, lists, local_date)[0]
        effort = min(minutes, 20)
        problem_minutes = effort
        why = "This problem comes from your practice list. Use the approach set for this track."
        step = {
            "id": None,
            "title": f"Attempt {problem['title']}",
            "finish_condition": "Write down your approach and where you got stuck, if you did.",
            "smaller_version": "Write your first approach and test it on one example.",
            "minutes": effort,
            "target_date": None,
            "source_id": None,
            "state": "proposed",
            "problems": [{
                **{key: problem[key] for key in ("title", "url", "difficulty")},
                "minutes": problem_minutes,
            }],
        }
    elif blocker:
        step = {
            "id": None,
            "title": "Work through the part that blocked you",
            "finish_condition": "Explain where you got stuck and write down one way forward.",
            "smaller_version": "Write one question about the part that blocked you.",
            "minutes": min(minutes, 15),
            "target_date": None,
            "source_id": None,
            "state": "proposed",
        }
    else:
        step, why = _fallback(document, track, history, minutes)
    effort = min(minutes, step["minutes"])
    smaller = step["smaller_version"] or f"Spend {max(1, effort // 2)} minutes on one example."
    focus = dict(step)
    focus.pop("quote", None)
    if lighten or step["minutes"] > minutes:
        focus["finish_condition"] = step["smaller_version"] or (
            "Work through one example and note where you'd pick up next."
        )
    if blocker:
        progress = "got partway through the last exercise and " if request.get("progress") else ""
        topic = f" on {blocker}" if candidates else ""
        why = f"You said you {progress}got stuck{topic}. " + (
            step.get("why_now")
            or "One small example gives us a chance to see exactly where it gets tricky."
        )
    elif lighten:
        why = "Let's give one example some room this time. We can see where it starts to get hard."
    result["milestone"] = {
        **focus,
        "suggested_minutes": effort,
        "suggested_smaller_version": smaller,
        "why_now": why,
    }
    result["why_now"] = why
    return result


def _topic_words(text: str) -> str:
    words = re.findall(r"[\w#+]+", text.casefold())
    return " ".join(word[:-3] + "y" if word.endswith("ies") else word for word in words)


def _fallback(document, track, history, minutes):
    sources = [
        s
        for s in document["sources"]
        if s["track_id"] == track["id"]
        and s["state"] == "captured"
        and not s.get("excluded_from_fallback")
    ]
    progress = sum(r["state"] == "completed" for r in history)
    source = sources[progress % len(sources)] if sources else None
    subscription = next(
        (
            item
            for item in document["subscriptions"]
            if item["id"] in track["subscription_ids"] and item.get("url")
        ),
        None,
    )
    subject = source["title"] if source else track["title"]
    exercises = [
        (
            f"Explain one idea from {subject}",
            "Write a two-sentence explanation and give one example.",
        ),
        (
            f"Practice one example from {subject}",
            "Work through one example and check your reasoning.",
        ),
        (f"Recall a trade-off in {subject}", "Describe two choices and when you would use each."),
    ]
    title, finish = exercises[progress % len(exercises)]
    return (
        {
            "id": None,
            "title": title,
            "finish_condition": finish,
            "smaller_version": "Write down one idea you remember.",
            "minutes": min(minutes, 20),
            "target_date": None,
            "source_id": source["id"] if source else None,
            "source_url": source["url"]
            if source
            else subscription["url"]
            if subscription
            else None,
            "state": "proposed",
        },
        f"This gives you a starting point for {track['goal']}.",
    )
