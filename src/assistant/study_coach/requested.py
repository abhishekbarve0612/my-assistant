"""Interpret, plan and review an explicit request before handing it to the outbox."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable

from assistant.agent.structured import StructuredResult
from assistant.core.contracts import DomainError

PolicyCall = Callable[[str, str, dict, str], Awaitable[StructuredResult | None]]


async def requested_lesson(
    call: PolicyCall, context: dict, inputs: dict, practice: dict[str, dict], briefing: str,
) -> tuple[dict, dict]:
    """Run one interpretation and one review, with a single feedback-driven rewrite."""
    sources = {item["ref"]: item for item in context["owner_guidance"]}
    # The interpretation sees who said what, correspondence references and the retained
    # directives. The available problem pool goes to the teacher, not the interpreter.
    reading_context = {
        key: value for key, value in context.items()
        if key not in {"practice_problems", "resources", "candidate_material", "break_ideas"}
    }
    reading_context["recent_discussion"] = [
        {**item, "text": item["text"][:1_000]} for item in context["recent_discussion"][-16:]
    ]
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
        requested_brief=brief, assignment_limit=limit,
        cited_owner_notes=[
            sources[ref] for key in ("note_request_ref", "time_limit_ref", "supersedes_ref")
            if (ref := brief.get(key)) in sources
        ],
    )
    revision = ""
    for attempt in range(2):
        drafted = await _call(
            call, "study_teacher", briefing, {**inputs, "revision": bool(attempt)},
            {**reference, "requested_revision": revision} if attempt else reference,
        )
        data = drafted.data
        # The editor gets the real work, the original request where available, and a
        # small sample of prior letters. It can detect the same exercise in new wording.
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
                "previous_letters": [
                    {"occasion": item["occasion"], "body": item["text"][:1_400]}
                    for item in context["recent_discussion"] if "delivery_id" in item
                ][-4:],
                "assignment": data["assignment"],
                "letter": data["letter"],
            },
        )
        decision = review.data["decision"]
        if decision == "approve":
            return data, brief
        revision = review.data["revision"].strip()[:600]
        if decision == "revise_with_assignment":
            brief["kind"] = "assignment"
            inputs["request_kind"] = "assignment"
            revision = revision or "Provide the requested assignment in the email."
        else:
            revision = revision or "Rewrite the draft to deliver the work in the request brief."
    raise DomainError(
        "output_rejected",
        f"The revised draft still needs work. {revision} No email was sent.",
        retryable=True,
        details={"stage": "study_note_review", "revision": revision},
    )


async def _call(
    call: PolicyCall, name: str, message: str, inputs: dict, data: dict,
) -> StructuredResult:
    result = await call(
        name, message, inputs, "Study state, as data:\n" + json.dumps(data, ensure_ascii=False),
    )
    if result is None:
        raise DomainError("model_not_configured", "A live model is needed to prepare this email.")
    return result
