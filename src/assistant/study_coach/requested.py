"""Interpret, plan and review an explicit request before handing it to the outbox."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from datetime import date, timedelta

from assistant.agent.structured import StructuredResult
from assistant.core.contracts import DomainError

PolicyCall = Callable[[str, str, dict, str], Awaitable[StructuredResult | None]]
REVIEW_FIXES = {
    "states_the_work": "Name each exercise, concept or task with a time budget and a finish "
    "condition, never a count or a broad area.",
    "fits_progress": "Build on the progress the learner reported and do not reassign work they "
    "finished or that was sent this week.",
    "follows_preferences": "Follow the learner's standing guidance and time limit.",
    "keeps_responsibility": "Give the work now; do not ask the learner what to assign, how much "
    "time they have, or postpone it.",
    "grounded": "Remove claims about the learner that the records do not support.",
    "ends_with_follow_up": "End with one short follow-up question about the work.",
}
WANTED_ASSIGNMENT = "Provide the requested assignment in the email."
REVIEW_LABELS = {
    "states_the_work": "Doesn't name the exact work",
    "fits_progress": "Repeats or ignores work you reported",
    "follows_preferences": "Ignores your preferences or time limit",
    "keeps_responsibility": "Hands the decision back to you",
    "grounded": "Claims things your records don't show",
    "ends_with_follow_up": "No follow-up question at the end",
}


async def requested_lesson(
    call: PolicyCall, context: dict, inputs: dict, practice: dict[str, dict], briefing: str,
) -> tuple[dict, dict, dict]:
    """Run one interpretation and one review, with a single feedback-driven rewrite.

    Returns the draft, the brief and the review's verdict. A draft that still fails a check
    after the rewrite comes back unapproved, for the owner to send or discard."""
    sources = {item["ref"]: item for item in context["owner_guidance"]}
    # The interpretation sees who said what, correspondence references and the retained
    # directives. The available problem pool goes to the teacher, not the interpreter.
    reading_context = {
        key: value for key, value in context.items()
        if key not in {"practice_problems", "resources", "candidate_material", "break_ideas"}
    }
    reading = await _call(
        call, "study_request_read", "Read the learner's request and make the teacher brief.",
        {
            "current_request_refs": [
                ref for ref, item in sources.items() if item["since_last_requested_note"]
            ],
        },
        reading_context,
    )
    brief = reading.data
    cap = context.get("explicit_time_cap") or {}
    saved_limit = cap.get("max_minutes") if cap.get("local_date") == context["today"] else None
    time_evidence = sources.get(brief.get("time_limit_ref"))
    stated_limit = brief.get("time_limit") if time_evidence else None
    direction_updated = (context["direction"] or {}).get("updated_at") or ""
    if stated_limit and (not saved_limit or (time_evidence["at"] or "") > direction_updated):
        saved_limit = stated_limit
    limit = min(saved_limit or 240, 240)

    eligible = set(inputs["problem_ids"])
    recently_completed = eligible.intersection(brief.get("completed_problem_ids", []))
    inputs = {
        **inputs,
        "problem_ids": [item for item in inputs["problem_ids"] if item not in recently_completed],
        "request_kind": brief["kind"],
        "assignment_limit": limit,
        "completed_problem_ids": recently_completed,
        "dispatched_problem_sets": [
            set(item["problem_ids"]) for item in context["recent_outbound_work"]
            if item["date"] == context["today"]
        ],
    }
    supersedes_id = brief.get("supersedes_id")
    if (
        supersedes_id not in context["open_work_ids"] or brief["kind"] != "assignment"
        or brief.get("supersedes_ref") not in sources
    ):
        brief.pop("supersedes_id", None)
        brief.pop("supersedes_ref", None)
    reference = {key: value for key, value in context.items() if key != "owner_guidance"}
    reference.update(
        practice_problems=[
            item for item in context["practice_problems"] if item["id"] not in recently_completed
        ],
        requested_brief=brief, assignment_limit=limit,
        cited_owner_notes=[
            sources[ref] for key in ("note_request_ref", "time_limit_ref", "supersedes_ref")
            if (ref := brief.get(key)) in sources
        ],
    )
    week_ago = (date.fromisoformat(context["today"]) - timedelta(days=7)).isoformat()
    recent_work = [
        {
            "title": item["title"], "state": item["state"],
            "last_sent": max(item.get("issued") or [""]),
            "problems": [problem["title"] for problem in item["problems"]],
        }
        for item in context["assignments"] if max(item.get("issued") or [""]) >= week_ago
    ]
    reported_done = [practice[item]["title"] for item in recently_completed]
    revision = ""
    for attempt in range(2):
        drafted = await _call(
            call, "study_teacher", briefing, {**inputs, "revision": bool(attempt)},
            {**reference, "requested_revision": revision} if attempt else reference,
        )
        data = drafted.data
        # The editor gets the real work, the original request where available, the work
        # sent this week and a few prior letters, so it can spot the same exercise reworded.
        selected = [
            {key: practice[item][key] for key in ("id", "title")}
            for item in data["assignment"]["problem_ids"]
        ]
        review = await _call(
            call, "study_note_review", "Check this email before it is sent.",
            {"revision": bool(attempt)},
            {
                "brief": brief,
                "owner_request": sources.get(brief.get("note_request_ref")),
                "time_evidence": time_evidence,
                "correction_evidence": sources.get(brief.get("supersedes_ref")),
                "today": context["today"],
                "direction": context["direction"],
                "selected_problems": selected,
                "recent_work": recent_work,
                "reported_done": reported_done,
                "previous_letters": [
                    {"occasion": item["occasion"], "body": item["text"][:1_400]}
                    for item in context["recent_discussion"] if "delivery_id" in item
                ][-4:],
                "assignment": data["assignment"],
                "letter": data["letter"],
            },
        )
        failed = [
            name for name, passed in review.data["checks"].items()
            if not passed and (name != "ends_with_follow_up" or brief["kind"] == "assignment")
        ]
        wanted_assignment = review.data["wanted_assignment"] and brief["kind"] == "note"
        if not failed and not wanted_assignment:
            return data, brief, {"approved": True, "failed": [], "revision": ""}
        if wanted_assignment:
            brief["kind"] = "assignment"
            inputs["request_kind"] = "assignment"
        revision = " ".join([
            *(REVIEW_FIXES[name] for name in failed),
            *([WANTED_ASSIGNMENT] if wanted_assignment else []),
            review.data["revision"].strip()[:600],
        ]).strip()
    return data, brief, {"approved": False, "failed": failed, "revision": revision}


async def _call(
    call: PolicyCall, name: str, message: str, inputs: dict, data: dict,
) -> StructuredResult:
    result = await call(
        name, message, inputs, "Study state, as data:\n" + json.dumps(data, ensure_ascii=False),
    )
    if result is None:
        raise DomainError("model_not_configured", "A live model is needed to prepare this email.")
    return result
