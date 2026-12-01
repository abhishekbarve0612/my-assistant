"""The teacher's working state inside the study vault: assignments, topic outline, notebook,
unread replies and prepared letters. Pure functions over the decrypted document; the model
interprets and decides, these functions record and apply only typed, validated results."""

from __future__ import annotations

import re
import uuid
from datetime import date

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
OPEN_STATES = {"assigned", "partial", "not_done"}
REPORTED = {"done": "done", "partial": "partial", "not_done": "not_done"}
OUTLINE_LIMIT = 30
INBOX_LIMIT = 20
PREPARED_LIMIT = 20
ASSIGNMENT_LIMIT = 300
_URL = re.compile(r"(?:https?://|www\.)", re.IGNORECASE)


def checkin_state(outcome: str, reason: str) -> str | None:
    """The legacy check-in state a report maps to, for history views and silence tracking."""
    if outcome == "done":
        return "completed"
    if outcome == "partial":
        return "partial"
    if outcome == "not_done":
        if reason == "too_much":
            return "too_much"
        return "blocked" if reason in {"difficulty", "understanding"} else "not_today"
    return None


def open_assignment(document: dict, track_id: str) -> dict | None:
    return next(
        (
            item for item in reversed(document["assignments"])
            if item["track_id"] == track_id and item["kind"] == "daily"
            and item["state"] in OPEN_STATES
        ),
        None,
    )


def morning_delivery(document: dict, track_id: str, local_date: str) -> dict | None:
    return next(
        (
            item for item in reversed(document["deliveries"])
            if item["track_id"] == track_id and item["local_date"] == local_date
            and item["kind"] == "morning" and item["state"] == "sent"
        ),
        None,
    )


def delivery_work(document: dict, delivery: dict) -> tuple[str | None, dict | None]:
    assignment_id = delivery.get("assignment_id")
    milestone = delivery.get("milestone")
    if assignment_id is None and not (milestone or {}).get("id") and delivery["kind"] == "evening":
        morning = morning_delivery(document, delivery["track_id"], delivery["local_date"]) or {}
        return morning.get("assignment_id"), morning.get("milestone") or milestone
    return assignment_id, milestone


def evening_work(document: dict, track_id: str, local_date: str) -> tuple[str | None, dict | None]:
    morning = morning_delivery(document, track_id, local_date)
    if morning:
        return morning.get("assignment_id"), morning.get("milestone")
    # The owner can complete work from the app even if the morning letter never went out.
    report = next(
        (
            item for item in reversed(document["checkins"])
            if item["track_id"] == track_id and item["local_date"] == local_date
            and item.get("assignment_id")
        ),
        {},
    )
    return report.get("assignment_id"), None


def evening_checkin(document: dict, track_id: str, local_date: str) -> dict | None:
    assignment_id, milestone = evening_work(document, track_id, local_date)
    milestone_id = (milestone or {}).get("id")
    return next(
        (
            item for item in reversed(document["checkins"])
            if item["track_id"] == track_id and item["local_date"] == local_date
            and item.get("assignment_id") == assignment_id
            and (assignment_id or item.get("milestone_id") == milestone_id)
        ),
        None,
    )


def record_report(
    document: dict,
    track: dict,
    *,
    outcome: str,
    reason: str,
    reason_text: str,
    source: str,
    local_date: str,
    now: str,
    assignment_id: str | None,
    milestone_id: str | None = None,
) -> dict | None:
    state = checkin_state(outcome, reason)
    if state is None:
        return None
    assignment = next(
        (
            item for item in document["assignments"]
            if item["id"] == assignment_id and item["track_id"] == track["id"]
        ),
        None,
    )
    note = (reason_text or "").strip()[:1000] or None
    if assignment is not None:
        assignment["reports"].append({
            "outcome": outcome, "reason": reason, "note": note, "source": source,
            "local_date": local_date, "created_at": now,
        })
        if assignment["state"] in OPEN_STATES or outcome == "done":
            assignment["state"] = REPORTED[outcome]
        assignment["updated_at"] = now
    entry = {
        "id": uuid.uuid4().hex,
        "local_date": local_date,
        "track_id": track["id"],
        "milestone_id": milestone_id if not assignment else None,
        "assignment_id": assignment["id"] if assignment else None,
        "state": state,
        "outcome": outcome,
        "reason": reason,
        "note": note,
        "adjustment": None,
        "created_at": now,
    }
    document["checkins"].append(entry)
    return entry


def apply_requests(document: dict, track: dict, requests: list[dict], now: str) -> list[dict]:
    """Apply explicit, well-typed setting changes. Returns the requests that were applied;
    everything else is for the teacher to weigh."""
    applied = []
    caps = []
    for request in requests:
        if not request.get("explicit"):
            continue
        kind = request["kind"]
        if kind == "pause" and track["status"] in {"active", "replan_needed"}:
            track["status"] = "paused"
        elif kind == "resume" and track["status"] in {"paused", "replan_needed"}:
            track["status"] = "active"
            track.pop("awaiting_start", None)
            document["settings"].update(engagement_paused=False, engagement_since=now)
        elif kind == "deadline" and _valid_date(request.get("date")):
            track["target_date"] = request["date"]
        elif kind == "pace" and request.get("pace"):
            track["pace"] = request["pace"]
        elif kind == "tone" and request.get("tone"):
            track["tone"] = request["tone"]
        elif kind == "availability" and request.get("weekday") in WEEKDAYS:
            minutes = request.get("minutes", 0)
            if not 0 <= minutes <= 1440:
                continue
            document["settings"]["availability"][request["weekday"]] = minutes
        elif kind == "availability" and 0 < request.get("minutes", 0) <= 4200:
            track["weekly_minutes"] = request["minutes"]
        elif kind == "goal" and (request.get("goal") or "").strip():
            track["goal"] = request["goal"].strip()[:1000]
            if (request.get("title") or "").strip():
                track["title"] = request["title"].strip()[:160]
            track["outline"] = []
            for item in document["milestones"]:
                if item["track_id"] == track["id"] and item["state"] in {
                    "accepted", "proposed", "needs_review",
                }:
                    item["state"] = "stale"
        elif kind == "time_cap" and _valid_date(request.get("date")) and (
            0 < request.get("minutes", 0) <= 1440
        ):
            caps.append(request)
            applied.append(request)
            continue
        else:
            continue
        applied.append(request)
    if applied:
        track["revision"] += 1
        track["updated_at"] = now
    for cap in caps:
        track["next_session"] = {
            "local_date": cap["date"], "revision": track["revision"], "max_minutes": cap["minutes"],
        }
    return applied


def apply_reading(
    document: dict,
    track: dict,
    reading: dict,
    *,
    source: str,
    local_date: str,
    now: str,
    assignment_id: str | None = None,
    milestone_id: str | None = None,
) -> dict:
    report = record_report(
        document, track, outcome=reading["outcome"], reason=reading["reason"],
        reason_text=reading["reason_text"], source=source, local_date=local_date, now=now,
        assignment_id=assignment_id, milestone_id=milestone_id,
    )
    applied = apply_requests(document, track, reading.get("requests", []), now)
    remember(track, {
        "date": local_date,
        "source": source,
        "summary": reading.get("summary", ""),
        "outcome": reading["outcome"],
        "reason": reading["reason"],
        "reason_text": reading["reason_text"],
        "requests": [
            {"kind": item["kind"], "detail": item["detail"]}
            for item in reading.get("requests", []) if item not in applied
        ],
        "applied": [item["kind"] for item in applied],
        "wants_conversation": reading.get("wants_conversation", False),
    })
    settings = document["settings"]
    settings["last_reply_date"] = max(settings.get("last_reply_date") or "", local_date)
    if track["status"] == "replan_needed":
        track["replan_discussion_started"] = True
    return {"report": report, "applied": [item["kind"] for item in applied]}


def remember(track: dict, note: dict) -> None:
    track["inbox"] = [*track.get("inbox", []), note][-INBOX_LIMIT:]


def teacher_problems(data: dict, inputs: dict) -> list[str]:
    problems = []
    assignment = data["assignment"]
    move = data["move"]
    has_assignment = bool(assignment["title"].strip())
    deferring = move == "continue" and inputs.get("allows_defer")
    limit = inputs.get("session_minutes", 0)
    if inputs.get("allows_extra"):
        limit = max(limit, 1)  # An explicitly requested note can offer a one-minute extra.
    if move == "carry_over":
        if assignment["carry_over_id"] not in inputs.get("open_ids", []):
            problems.append("carry_over needs carry_over_id from open_assignment_id.")
        elif not inputs.get("needs_assignment"):
            problems.append("Only a morning note can re-issue a daily assignment.")
        elif inputs["open_assignment_minutes"] > limit:
            problems.append(
                "The open assignment exceeds session_minutes. Reframe it, defer, or check in."
            )
        if any(assignment[key] for key in (
            "title", "what", "finish_condition", "minutes", "resource_ids", "problem_ids",
        )):
            problems.append("Carry-over uses the saved assignment; only set carry_over_id.")
    elif move == "check_in":
        if has_assignment:
            problems.append("A check_in letter has no assignment; leave its fields empty.")
    elif inputs.get("needs_assignment") and not has_assignment and not deferring:
        problems.append("This morning note needs an assignment, or choose check_in.")
    elif has_assignment and not (inputs.get("needs_assignment") or inputs.get("allows_extra")):
        problems.append("This note issues no new assignment; leave its fields empty.")
    if not has_assignment and move != "carry_over" and assignment["problem_ids"]:
        problems.append("Leave problem_ids empty when the note issues no assignment.")
    if not inputs.get("needs_assignment") and assignment["set_aside_ids"]:
        problems.append("Only the daily assignment can set earlier work aside.")
    if has_assignment and move != "carry_over":
        if not assignment["what"].strip() or not assignment["finish_condition"].strip():
            problems.append("Give the assignment what to do and a finish condition.")
        if not 1 <= assignment["minutes"] <= limit:
            problems.append(f"Assignment minutes must be between 1 and {limit}.")
        if any(_URL.search(assignment[key]) for key in ("title", "what", "finish_condition")):
            problems.append("Leave URLs out of the assignment; use resource_ids or problem_ids.")
    for key, allowed in (
        ("resource_ids", "resource_ids"), ("problem_ids", "problem_ids"),
        ("set_aside_ids", "assignment_ids"),
    ):
        unknown = set(assignment[key]) - set(inputs.get(allowed, []))
        if unknown or len(assignment[key]) != len(set(assignment[key])):
            problems.append(f"Use only supplied ids in {key}, with no repeats.")
    letter = data["letter"]
    if not letter["subject"].strip() or len(letter["subject"].splitlines()) != 1:
        problems.append("Write a non-empty subject on one line.")
    if _URL.search(letter["body"]) or _URL.search(letter["subject"]):
        problems.append("Leave URLs out of the letter; the app appends resource links.")
    return problems


def save_teacher_result(
    document: dict,
    track: dict,
    data: dict,
    *,
    revision: int,
    slot: str,
    occasion: str,
    local_date: str,
    links: list[dict],
    problems: list[dict],
    now: str,
) -> bool:
    prepared = document["prepared"].get(slot) or {}
    if track["revision"] != revision or (
        prepared.get("track_id") == track["id"] and prepared.get("revision") == revision
    ):
        return False
    if occasion in {"morning", "evening"} and any(
        item["track_id"] == track["id"] and item["local_date"] == local_date
        and item["kind"] in {occasion, "reset"}
        for item in document["deliveries"]
    ):
        return False
    proposed = data["assignment"]
    move = data["move"]
    previous = open_assignment(document, track["id"])
    set_aside = set(proposed["set_aside_ids"]) if occasion == "morning" else set()
    for item in document["assignments"]:
        if item["track_id"] == track["id"] and item["id"] in set_aside:
            item.update(state="set_aside", updated_at=now)
    assignment_id = None
    milestone = None
    if occasion == "evening":
        assignment_id, milestone = evening_work(document, track["id"], local_date)
    if move == "carry_over":
        carried = next(
            item for item in document["assignments"] if item["id"] == proposed["carry_over_id"]
        )
        carried.update(state="assigned", updated_at=now, problems=problems)
        carried["issued"].append(local_date)
        assignment_id = carried["id"]
    elif proposed["title"].strip() and move != "check_in":
        kind = "extra" if occasion in {"evening", "requested"} else "daily"
        if kind == "daily" and previous and previous["id"] not in set_aside:
            previous.update(state="replaced", updated_at=now)
        assignment_id = uuid.uuid4().hex
        milestone = None
        document["assignments"].append({
            "id": assignment_id,
            "track_id": track["id"],
            "kind": kind,
            "move": move,
            "parent_id": previous["id"] if previous and move in {"reframe", "step_back"} else None,
            "topic": proposed["topic"],
            "title": proposed["title"].strip(),
            "what": proposed["what"].strip(),
            "finish_condition": proposed["finish_condition"].strip(),
            "minutes": proposed["minutes"],
            "resource_ids": list(proposed["resource_ids"]),
            "problems": problems,
            "state": "assigned",
            "reports": [],
            "issued": [local_date],
            "created_at": now,
            "updated_at": now,
        })
        document["assignments"] = document["assignments"][-ASSIGNMENT_LIMIT:]
    _update_outline(track, data["outline"])
    if data["notebook"].strip():
        track["notebook"] = data["notebook"].strip()
    track["inbox"] = []
    if move == "check_in" and occasion == "morning":
        track.update(
            status="replan_needed", revision=track["revision"] + 1, updated_at=now,
            replan_key=uuid.uuid4().hex, replan_discussion_started=False,
        )
    elif occasion == "morning" and assignment_id and track["status"] == "replan_needed":
        track.update(status="active", updated_at=now, replan_discussion_started=False)
        document["settings"].update(engagement_paused=False, engagement_since=now)
    document["prepared"][slot] = {
        "track_id": track["id"],
        "revision": track["revision"],
        "occasion": occasion,
        "move": move,
        "assignment_id": assignment_id,
        "milestone": milestone,
        "grounded_evening": data.get("grounded_evening", False),
        "subject": data["letter"]["subject"].strip(),
        "body": data["letter"]["body"].strip(),
        "links": links,
        "local_date": local_date,
        "created_at": now,
    }
    for key in list(document["prepared"])[:-PREPARED_LIMIT]:
        del document["prepared"][key]
    return True


def letter_text(prepared: dict, app_url: str) -> str:
    parts = [prepared["body"]]
    parts.extend(
        f"{link['title']}\n{link['url']}" if link["url"] else link["title"]
        for link in prepared["links"]
    )
    parts.append(f"Open Study Coach\n{app_url}")
    return "\n\n".join(parts)


def outline_from_topics(topics: list) -> list[dict]:
    outline = []
    for topic in topics or []:
        if isinstance(topic, str) and topic.strip() and not _has_topic(outline, topic):
            outline.append({"topic": topic.strip()[:120], "status": "planned"})
    return outline[:OUTLINE_LIMIT]


def teacher_context(
    document: dict,
    track: dict | None,
    *,
    occasion: str,
    local_date: str,
    session_minutes: int,
    resources: dict[str, dict],
    practice: dict[str, dict],
) -> tuple[dict, dict]:
    track_id = track["id"] if track else None
    history = [item for item in document["assignments"] if item["track_id"] == track_id]
    current = open_assignment(document, track_id) if track else None
    current_minutes = current["minutes"] if current else 0
    allows_extra = occasion == "requested" and track is not None
    letters = [
        item for item in document["deliveries"]
        if item["track_id"] == track_id and item["state"] == "sent" and item["channel"] == "email"
    ]
    discussion = [
        item for item in document.get("discussion", []) if item.get("track_id") == track_id
        and (track_id or item.get("discussion_id") == document.get("discussion_id"))
    ]
    recovery = document["settings"]["recovery"]
    context = {
        "occasion": occasion,
        "today": local_date,
        "weekday": WEEKDAYS[date.fromisoformat(local_date).weekday()],
        "direction": {
            key: track.get(key) for key in (
                "title", "goal", "pace", "tone", "target_date", "weekly_minutes",
                "study_preferences", "status",
            )
        } if track else None,
        "direction_draft": next(
            (item["direction_draft"] for item in reversed(discussion)
             if item.get("direction_draft")),
            None,
        ) if not track else None,
        "session_minutes": session_minutes,
        "outline": track.get("outline", []) if track else [],
        "open_assignment_id": current["id"] if current else None,
        "assignments": [
            {
                key: item.get(key) for key in (
                    "id", "kind", "move", "topic", "title", "what", "finish_condition",
                    "minutes", "state", "issued", "parent_id",
                )
            } | {
                "reports": item["reports"][-3:],
                "problems": [
                    {key: problem.get(key) for key in ("id", "title")}
                    for problem in item.get("problems", [])
                ],
            }
            for item in history[-10:]
        ],
        "set_aside": [
            {"id": item["id"], "title": item["title"], "topic": item["topic"]}
            for item in history if item["state"] == "set_aside"
        ][-5:],
        "readings": track.get("inbox", []) if track else [],
        "unread_replies": [
            item["text"] for item in document["pending_replies"] if item["track_id"] == track_id
        ][-3:],
        "notebook": track.get("notebook", "") if track else "",
        "recent_letters": [item["body"][:1500] for item in letters[-3:]],
        "recent_discussion": [
            {"role": item["role"], "text": item["text"][:800]} for item in discussion[-8:]
        ],
        "candidate_material": [
            {key: item.get(key) for key in ("title", "finish_condition", "why_now", "minutes")}
            for item in document["milestones"]
            if item["track_id"] == track_id and item["state"] in {"proposed", "accepted"}
            and item.get("source_id")
        ][:12],
        "resources": [{"id": key, "title": item["title"]} for key, item in resources.items()],
        "practice_problems": [
            {
                key: item[key] for key in (
                    "id", "title", "difficulty", "topics", "last_practiced", "practice_sessions",
                ) if key in item
            }
            for item in practice.values()
        ],
        "break_ideas": [
            item for item in recovery["allowed"]
            if item.casefold() not in {value.casefold() for value in recovery["excluded"]}
        ] if recovery["enabled"] else [],
    }
    if track and occasion == "evening":
        assignment_id, milestone = evening_work(document, track_id, local_date)
        report = evening_checkin(document, track_id, local_date)
        morning_minutes = next(
            (item["minutes"] for item in history if item["id"] == assignment_id),
            (milestone or {}).get("suggested_minutes", 0),
        )
        session_minutes = max(0, session_minutes - morning_minutes)
        allows_extra = bool(report and session_minutes)
        context["session_minutes"] = session_minutes
        context["evening_check_in"] = {
            "assignment_id": assignment_id,
            "report": {
                key: report.get(key) for key in ("outcome", "state", "reason", "note")
            } if report else None,
        }
        if milestone and not assignment_id:
            context["evening_check_in"]["milestone"] = {
                key: milestone.get(key) for key in ("title", "finish_condition")
            }
    inputs = {
        "resource_ids": list(resources),
        "problem_ids": list(practice),
        "assignment_ids": [item["id"] for item in history],
        "open_ids": [current["id"]] if current else [],
        "open_assignment_minutes": current_minutes,
        "session_minutes": session_minutes,
        "needs_assignment": occasion == "morning" and track is not None,
        "allows_extra": allows_extra,
        "allows_defer": (
            occasion == "morning" and track is not None and track["status"] == "active"
            and (session_minutes == 0 or current_minutes > session_minutes)
        ),
    }
    return context, inputs


def _update_outline(track: dict, change: dict) -> None:
    outline = [
        item for item in track.get("outline", [])
        if not any(_same(item["topic"], topic) for topic in change["drop"])
    ]
    for topic in change["add"]:
        if not _has_topic(outline, topic):
            outline.append({"topic": topic.strip()[:120], "status": "planned"})
    for mark in change["mark"]:
        for item in outline:
            if _same(item["topic"], mark["topic"]):
                item["status"] = mark["status"]
    track["outline"] = outline[:OUTLINE_LIMIT]


def _has_topic(outline: list[dict], topic: str) -> bool:
    return any(_same(item["topic"], topic) for item in outline)


def _same(left: str, right: str) -> bool:
    return " ".join(left.casefold().split()) == " ".join(right.casefold().split())


def _valid_date(value) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False
