"""The teacher's working state inside the study vault: assignments, topic outline, notebook,
unread replies and prepared letters. Pure functions over the decrypted document; the model
interprets and decides, these functions record and apply only typed, validated results."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date, timedelta

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
OPEN_STATES = {"assigned", "partial", "not_done"}
REPORTED = {"done": "done", "partial": "partial", "not_done": "not_done"}
OUTLINE_LIMIT = 30
INBOX_LIMIT = 20
PREPARED_LIMIT = 20
ASSIGNMENT_LIMIT = 300
STATUS_HISTORY_LIMIT = 8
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
    delivered = next((
        item for item in reversed(document["deliveries"])
        if item["track_id"] == track_id and item["local_date"] == local_date
        and item["kind"] in {"morning", "on_demand"} and item["state"] == "sent"
        and (item.get("assignment_id") or item.get("milestone"))
    ), None)
    if delivered:
        return delivered.get("assignment_id"), delivered.get("milestone")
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


def evening_slot(document: dict, track_id: str, local_date: str) -> str:
    """New work, a report or a learner message since the draft means a fresh evening draft."""
    assignment_id, milestone = evening_work(document, track_id, local_date)
    report = evening_checkin(document, track_id, local_date) or {}
    latest_word = max((
        item.get("created_at") or "" for item in document.get("discussion", [])
        if item.get("track_id") == track_id and item["role"] == "user"
    ), default="")
    basis = "|".join((
        assignment_id or (milestone or {}).get("id") or "", report.get("id", ""), latest_word,
    ))
    return f"{local_date}:evening:{hashlib.sha256(basis.encode()).hexdigest()[:12]}"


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
        "source": source,
        "note": note,
        "adjustment": None,
        "created_at": now,
    }
    document["checkins"].append(entry)
    return entry


def set_track_status(track: dict, status: str, now: str) -> None:
    previous = track["status"]
    if previous == status:
        return
    change = {"previous_status": previous, "status": status, "at": now}
    track["status_history"] = [*track.get("status_history", []), change][-STATUS_HISTORY_LIMIT:]
    track["status"] = status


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
            set_track_status(track, "paused", now)
        elif kind == "resume" and track["status"] in {"paused", "replan_needed"}:
            set_track_status(track, "active", now)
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
    # Fill omitted bookkeeping fields after schema validation. Older complete outputs
    # and smaller responses go through the same state and ID checks.
    assignment = data.setdefault("assignment", {})
    for key in ("title", "what", "finish_condition", "topic", "carry_over_id"):
        assignment.setdefault(key, "")
    assignment.setdefault("minutes", 0)
    for key in ("resource_ids", "problem_ids", "set_aside_ids"):
        assignment.setdefault(key, [])
    outline = data.setdefault("outline", {})
    for key in ("add", "drop", "mark"):
        outline.setdefault(key, [])
    data.setdefault("notebook", "")

    move = data["move"]
    occasion = inputs.get("occasion")
    has_assignment = bool(assignment["title"].strip())
    limit = inputs.get("assignment_limit", inputs.get("session_minutes", 0))
    if occasion == "requested":
        if inputs.get("request_kind") == "assignment":
            if move not in {"new", "reframe", "step_back"} or not has_assignment:
                problems.append(
                    "The request needs a usable assignment now. Pick work and give it in the email."
                )
        elif inputs.get("request_kind") == "note" and move != "continue":
            problems.append("Deliver the requested note using continue without an assignment.")
        if any(outline.values()) or assignment["set_aside_ids"]:
            problems.append("A requested email cannot edit the outline or set aside earlier work.")
    if occasion in {"evening", "reset", "weekly"} and move not in {"continue", "skip"}:
        problems.append("Use continue to send this correspondence or skip to stay quiet.")
    if move in {"continue", "check_in", "skip"} and any(
        value for key, value in assignment.items() if key != "topic"
    ):
        problems.append(f"Leave assignment empty for move {move}.")
    if move != "carry_over" and assignment["carry_over_id"]:
        problems.append("Set carry_over_id only for move carry_over.")
    if move == "skip" and occasion != "requested":
        data["letter"] = {"subject": "", "body": ""}
        return problems
    deferring = move == "continue" and inputs.get("allows_defer")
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
    elif (
        move != "check_in" and inputs.get("needs_assignment")
        and not has_assignment and not deferring
    ):
        problems.append("This morning note needs an assignment, or choose check_in.")
    elif has_assignment and not (inputs.get("needs_assignment") or inputs.get("allows_extra")):
        problems.append("This note issues no new assignment; leave its fields empty.")
    if move in {"new", "reframe", "step_back"} and not has_assignment:
        problems.append("Provide an assignment title, or choose a move that issues no work.")
    if not has_assignment and move != "carry_over" and assignment["problem_ids"]:
        problems.append("Leave problem_ids empty when the note issues no assignment.")
    if not inputs.get("needs_assignment") and assignment["set_aside_ids"]:
        problems.append("Only the daily assignment can set earlier work aside.")
    unused = set(inputs.get("problem_ids", [])) - inputs.get("completed_problem_ids", set())
    for prior in inputs.get("dispatched_problem_sets", []):
        unused -= prior
    if has_assignment and move != "carry_over":
        if inputs.get("uses_owner_list") and unused and not assignment["problem_ids"]:
            problems.append(
                "Select at least one exact problem ID from the learner's practice list."
            )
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
    picks = set(assignment["problem_ids"])
    if picks & inputs.get("completed_problem_ids", set()):
        problems.append("Advance beyond the exercises the learner just reported completing.")
    if picks and any(picks <= prior for prior in inputs.get("dispatched_problem_sets", [])):
        problems.append("These exercises already went out today. Choose the actual next work.")
    letter = data.get("letter", {})
    body = letter.get("body", "").strip()
    if not body:
        problems.append("Write the message the learner should read in letter.body.")
    else:
        try:
            lines = body.splitlines()
            json_body = (
                "\n".join(lines[1:-1])
                if len(lines) >= 3 and lines[0] in {"```json", "```"} and lines[-1] == "```"
                else body
            )
            encoded = json.loads(json_body)
        except ValueError:
            encoded = None
        if isinstance(encoded, (dict, list)):
            problems.append("Write learner-facing prose in letter.body, without the JSON envelope.")
    subject = letter.get("subject", "")
    if not subject.strip() or len(subject.splitlines()) != 1:
        problems.append("Write a non-empty subject on one line.")
    if _URL.search(body) or _URL.search(subject):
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
        and prepared.get("model_authored")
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
    assignment_id = None
    milestone = None
    if occasion == "evening":
        assignment_id, milestone = evening_work(document, track["id"], local_date)
    draft = None
    if move == "carry_over" or (proposed["title"].strip() and move != "check_in"):
        draft = {
            **proposed, "move": move, "problems": problems,
            "kind": "extra" if occasion in {"evening", "requested"} else "daily",
            "set_aside_ids": proposed["set_aside_ids"] if occasion == "morning" else [],
        }
        milestone = None
    if occasion != "requested" and move != "skip":
        _update_outline(track, data["outline"])
    if occasion != "requested" and move != "skip" and data["notebook"].strip():
        track["notebook"] = data["notebook"].strip()
        track["notebook_updated_at"] = now
    if move != "skip":
        track["inbox"] = []
    if move == "check_in" and occasion == "morning":
        set_track_status(track, "replan_needed", now)
        track.update(
            revision=track["revision"] + 1, updated_at=now,
            replan_key=uuid.uuid4().hex, replan_discussion_started=False,
        )
    elif occasion == "morning" and draft and track["status"] == "replan_needed":
        set_track_status(track, "active", now)
        track.update(updated_at=now, replan_discussion_started=False)
        document["settings"].update(engagement_paused=False, engagement_since=now)
    document["prepared"][slot] = {
        "track_id": track["id"],
        "revision": track["revision"],
        "occasion": occasion,
        "move": move,
        "assignment_id": assignment_id,
        "assignment_draft": draft,
        "milestone": milestone,
        "grounded_evening": data.get("grounded_evening", False),
        "authorship": data.get("authorship"),
        "model_authored": True,
        "subject": data["letter"]["subject"].strip(),
        "body": data["letter"]["body"].strip(),
        "links": links,
        "local_date": local_date,
        "created_at": now,
    }
    for key in list(document["prepared"])[:-PREPARED_LIMIT]:
        del document["prepared"][key]
    return True


def new_assignment(
    document: dict, track_id: str, proposed: dict, *, move: str, kind: str,
    problems: list[dict], local_date: str, now: str, parent_id: str | None = None,
) -> dict:
    assignment = {
        "id": uuid.uuid4().hex,
        "track_id": track_id,
        "kind": kind,
        "move": move,
        "parent_id": parent_id,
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
    }
    document["assignments"] = [*document["assignments"], assignment][-ASSIGNMENT_LIMIT:]
    return assignment


def apply_assignment_draft(document: dict, delivery: dict, now: str) -> None:
    """Record a note's work once the learner can have received it."""
    draft = delivery.pop("assignment_draft", None)
    track = next((t for t in document["tracks"] if t["id"] == delivery["track_id"]), None)
    if not draft or track is None:
        return
    track_id, local_date, move = track["id"], delivery["local_date"], draft["move"]
    previous = open_assignment(document, track_id)
    set_aside = set(draft.get("set_aside_ids", []))
    for item in document["assignments"]:
        if item["track_id"] == track_id and item["id"] in set_aside:
            item.update(state="set_aside", updated_at=now, set_aside_on=local_date)
    if move == "carry_over":
        carried = next((
            item for item in document["assignments"]
            if item["track_id"] == track_id and item["id"] == draft["carry_over_id"]
        ), None)
        if carried:
            carried.update(state="assigned", updated_at=now, problems=draft["problems"])
            carried["issued"].append(local_date)
            delivery["assignment_id"] = carried["id"]
        return
    if draft.get("kind") == "daily":
        replaced = previous if previous and previous["id"] not in set_aside else None
        parent = previous if move in {"reframe", "step_back"} else None
        kind = "daily"
    else:
        replaced = next((
            item for item in document["assignments"]
            if item["track_id"] == track_id and item["id"] == draft.get("supersedes_id")
            and item["state"] in OPEN_STATES
        ), None) if track["revision"] == delivery.get("track_revision") else None
        parent = replaced
        kind = replaced["kind"] if replaced else "extra"
    if replaced:
        replaced.update(state="replaced", updated_at=now)
    assignment = new_assignment(
        document, track_id, draft, move=move, kind=kind, problems=draft["problems"],
        local_date=local_date, now=now, parent_id=parent["id"] if parent else None,
    )
    delivery["assignment_id"] = assignment["id"]


def letter_text(prepared: dict, app_url: str) -> str:
    parts = [prepared["body"]]
    parts.extend(
        f"{link['title']}\n{link['url']}" for link in prepared["links"] if link["url"]
    )
    parts.append(f"Open Study Coach\n{app_url}")
    return "\n\n".join(parts)


def outline_from_topics(topics: list) -> list[dict]:
    outline = []
    for topic in topics or []:
        if isinstance(topic, str) and topic.strip() and not _has_topic(outline, topic):
            outline.append({"topic": topic.strip()[:120], "status": "planned"})
    return outline[:OUTLINE_LIMIT]


def track_status_history(document: dict, track: dict) -> list[dict]:
    recorded = track.get("status_history", [])
    cutoff = recorded[0]["at"] if recorded else None
    observations = []
    previous = None
    for receipt in document["receipts"]:
        operation = receipt["id"].partition(":")[0]
        if operation not in {
            "track.create", "track.update", "direction.start",
            "direction.apply", "direction.resume",
        }:
            continue
        snapshot = receipt["result"]
        if snapshot.get("id") != track["id"]:
            continue
        status, at = snapshot.get("status"), snapshot.get("updated_at")
        if not status or not at or (cutoff and at >= cutoff):
            continue
        if status != previous and (previous is not None or status != "active"):
            observations.append({
                "previous_status": previous, "status": status, "at": at,
                "observed_in_snapshot": True,
            })
        previous = status
    return (observations + recorded)[-STATUS_HISTORY_LIMIT:]


def _study_history(
    document: dict, track: dict | None, history: list[dict], discussion: list[dict],
    current: dict | None, local_date: str, schedule_changes: list[dict],
) -> dict:
    """Rebuild a dated brief from retained records before asking the teacher to write."""
    track_id = track["id"] if track else None
    checkins = sorted(
        (
            row for row in document["checkins"]
            if row["track_id"] == track_id and row["local_date"] <= local_date
        ),
        key=lambda row: row["local_date"],
    )
    milestone_titles = {
        row["id"]: row.get("title") for row in document["milestones"]
        if row.get("track_id") == track_id
    }
    assignment_titles = {row["id"]: row["title"] for row in history}
    assignments_by_id = {row["id"]: row for row in history}
    yesterday = (date.fromisoformat(local_date) - timedelta(days=1)).isoformat()
    completed = {}
    for row in checkins:
        milestone_id = row.get("milestone_id")
        if row.get("state") == "completed" and milestone_id in milestone_titles:
            completed[milestone_id] = {
                "id": milestone_id, "title": milestone_titles[milestone_id],
                "reported_on": row["local_date"], "note": row.get("note"),
            }
    open_work = []
    open_daily = None
    set_aside = []
    for row in history:
        state = row["state"]
        details = {
            "id": row["id"], "title": row["title"], "state": state,
            "last_assigned_on": (row.get("issued") or [None])[-1],
        }
        reports = [
            detail for detail in row.get("reports", []) if detail["local_date"] <= local_date
        ]
        if reports:
            details["last_report"] = {
                key: reports[-1].get(key) for key in ("local_date", "outcome", "reason", "note")
            }
        if state == "done":
            done = next((detail for detail in reversed(reports) if detail["outcome"] == "done"), {})
            completed[row["id"]] = {
                **details, "reported_on": done.get("local_date"), "note": done.get("note"),
                "problems": [problem["title"] for problem in row.get("problems", [])],
            }
        elif state in OPEN_STATES and row is not current:
            open_work.append(details)
        if state == "set_aside" or row.get("set_aside_on"):
            set_aside.append({**details, "set_aside_on": row.get("set_aside_on")})
        if row is current:
            open_daily = details
    earlier = [row for row in discussion[:-8] if row["role"] == "user"]
    return {
        "as_of": local_date,
        "schedule": {
            "status": track["status"],
            "scheduled_from": track.get("scheduled_from"),
            "changes": schedule_changes,
        } if track else None,
        "completed": sorted(completed.values(), key=lambda row: row["reported_on"] or "")[-6:],
        "open": ([open_daily] if open_daily else []) + open_work[-3:],
        "set_aside": set_aside[-5:],
        "checkins": [
            {
                key: row.get(key) for key in (
                    "local_date", "assignment_id", "milestone_id",
                    "state", "outcome", "reason", "note", "source", "created_at",
                )
            } | {
                "work_title": assignment_titles.get(row.get("assignment_id"))
                or milestone_titles.get(row.get("milestone_id")),
                "problems": [
                    problem["title"] for problem in assignments_by_id.get(
                        row.get("assignment_id"), {},
                    ).get("problems", [])
                ],
            }
            for row in [row for row in checkins[:-6] if row["local_date"] >= yesterday]
            + checkins[-6:]
        ],
        "earlier_owner_notes": [
            {"at": row.get("created_at"), "text": row["text"][:800]}
            for row in earlier[:3] + earlier[3:][-8:]
        ],
    }


def teacher_context(
    document: dict,
    track: dict | None,
    *,
    occasion: str,
    local_date: str,
    session_minutes: int,
    resources: dict[str, dict],
    practice: dict[str, dict],
    schedule_changes: list[dict] | None = None,
) -> tuple[dict, dict]:
    track_id = track["id"] if track else None
    history = [item for item in document["assignments"] if item["track_id"] == track_id]
    current = open_assignment(document, track_id) if track else None
    current_minutes = current["minutes"] if current else 0
    follows_request = occasion == "requested"
    scoped_deliveries = [
        item for item in document["deliveries"]
        if item["track_id"] == track_id
        and (track_id is not None or item.get("discussion_id") == document.get("discussion_id"))
        and item["state"] in {"sent", "unknown", "dispatching"}
    ]
    discussion = [
        item for item in document["discussion"] if item.get("track_id") == track_id
        and (track_id or item.get("discussion_id") == document.get("discussion_id"))
    ]
    yesterday = (date.fromisoformat(local_date) - timedelta(days=1)).isoformat()
    timeline = [
        item for item in discussion[:-8]
        if (item.get("local_date") or item.get("created_at", "")[:10]) >= yesterday
    ] + discussion[-8:]
    assignments_by_id = {item["id"]: item for item in history}
    recent_letters = [item for item in scoped_deliveries if item["local_date"] >= yesterday]
    for item in recent_letters:
        assigned = assignments_by_id.get(item.get("assignment_id")) or item.get("milestone")
        timeline.append({
            "role": "assistant", "source": item["channel"], "occasion": item["kind"],
            "delivery_state": item["state"], "delivery_id": item["id"],
            "created_at": item.get("sent_at") or item.get("created_at"),
            "assignment_id": item.get("assignment_id"),
            "assigned_work": ({
                "title": assigned.get("title"), "what": assigned.get("what"),
                "finish_condition": assigned.get("finish_condition"),
                "problems": [problem.get("title") for problem in assigned.get("problems", [])],
            } if assigned else None),
            "text": item.get("body", ""),
        })
    timeline.sort(key=lambda item: item.get("created_at") or "")
    recovery = document["settings"]["recovery"]
    context = {
        "occasion": occasion,
        "today": local_date,
        "weekday": WEEKDAYS[date.fromisoformat(local_date).weekday()],
        "direction": {
            key: track.get(key) for key in (
                "title", "goal", "pace", "tone", "target_date", "weekly_minutes",
                "study_preferences", "status", "updated_at",
            )
        } if track else None,
        "direction_draft": next(
            (item["direction_draft"] for item in reversed(discussion)
             if item.get("direction_draft")),
            None,
        ) if not track else None,
        "session_minutes": session_minutes,
        "daily_availability": document["settings"]["availability"] if track else None,
        "explicit_time_cap": (track or {}).get("next_session"),
        "study_history": _study_history(
            document, track, history, discussion, current, local_date,
            schedule_changes if schedule_changes is not None else (track or {}).get(
                "status_history", [],
            ),
        ),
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
        "assignment_activity": [
            {
                "id": item["id"],
                "issued_on": sorted(set(item.get("issued") or [])),
                "confirmed_deliveries": sum(
                    delivery.get("assignment_id") == item["id"] and delivery["state"] == "sent"
                    for delivery in scoped_deliveries
                ),
                "learner_reports": [
                    {key: report.get(key) for key in ("local_date", "outcome", "reason")}
                    for report in item.get("reports", [])[-6:]
                ],
            }
            for item in history[-6:]
        ],
        "set_aside": [
            {"id": item["id"], "title": item["title"], "topic": item["topic"]}
            for item in history if item["state"] == "set_aside"
        ][-5:],
        "readings": track.get("inbox", []) if track else [],
        "unread_replies": [
            {
                "text": item["text"],
                "at": item.get("sent_at"),
                "reply_to": item["delivery_id"],
                "assignment_id": next((
                    record.get("assignment_id") for record in scoped_deliveries
                    if record["id"] == item["delivery_id"]
                ), None),
            }
            for item in document["pending_replies"] if item["track_id"] == track_id
        ][-3:],
        "notebook": track.get("notebook", "") if track else "",
        "notebook_updated_at": track.get("notebook_updated_at") if track else None,
        "recent_discussion": [
            {
                "from": "learner" if item["role"] == "user" else "coach",
                "role": item["role"], "text": item["text"][:4000],
                "at": item.get("created_at"), "source": item.get("source", "study_discussion"),
                **{key: item[key] for key in (
                    "occasion", "delivery_state", "delivery_id", "reply_to", "assignment_id",
                    "assigned_work",
                ) if key in item},
            }
            for item in timeline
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
                    "id", "title", "difficulty", "topics", "list_title",
                    "last_practiced", "practice_sessions",
                ) if key in item
            }
            for item in practice.values()
        ],
        "break_ideas": [
            item for item in recovery["allowed"]
            if item.casefold() not in {value.casefold() for value in recovery["excluded"]}
        ] if recovery["enabled"] else [],
    }
    if occasion == "requested":
        last_requested = max((
            item.get("sent_at") or item.get("created_at") or ""
            for item in scoped_deliveries if item["kind"] == "on_demand"
            and item["state"] == "sent"
        ), default="")
        owner_turns = [item for item in discussion if item["role"] == "user"]
        context["owner_guidance"] = [
            {
                "ref": f"owner-{index}", "text": item["text"][:1600],
                "at": item.get("created_at") or "",
                "since_last_requested_note": (item.get("created_at") or "") >= last_requested,
            }
            for index, item in enumerate(owner_turns[:6] + owner_turns[6:][-18:], start=1)
        ]
        for item in context["unread_replies"]:
            context["owner_guidance"].append({
                "ref": f"reply-{len(context['owner_guidance']) + 1}", "text": item["text"],
                "at": item["at"], "since_last_requested_note": (item["at"] or "") >= last_requested,
            })
        context["open_work_ids"] = [
            item["id"] for item in history[-10:] if item["state"] in OPEN_STATES
        ]
        context["recent_outbound_work"] = [
            {
                "date": item["local_date"],
                "state": item["state"],
                "assignment_id": item.get("assignment_id"),
                "problem_ids": item.get("problem_ids") or [
                    problem["id"]
                    for problem in (
                        assignments_by_id.get(item.get("assignment_id"))
                        or item.get("milestone") or {}
                    ).get("problems", [])
                    if problem.get("id")
                ],
            }
            for item in recent_letters
        ]
    if track and occasion == "evening":
        assignment_id, milestone = evening_work(document, track_id, local_date)
        report = evening_checkin(document, track_id, local_date)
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
        "allows_extra": follows_request,
        "occasion": occasion,
        "assignment_limit": session_minutes or (240 if follows_request else 0),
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
