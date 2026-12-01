"""Run the teacher: gather the owner's study state, ask the model for one decision and one
letter, and resolve the resources it picked into links. Scheduled notes run it in a job;
a requested note runs it inline."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime

from assistant.agent.contracts import ModelMessage, ModelPort, is_live, model_for
from assistant.agent.policies import OutputRejected, policy
from assistant.agent.structured import StructuredResult, run_policy
from assistant.core.contracts import DomainError, OwnerContext
from assistant.dsa.leetcode import HOST
from assistant.study_coach.dsa import is_dsa_direction, practice_candidates
from assistant.study_coach.practice_lists import ordered_problems, practice_lists_for
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import letter_text, open_assignment, teacher_context
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService

POLICY = "study_teacher"
PolicyCall = Callable[[str, str, dict, str], Awaitable[StructuredResult | None]]


async def teach(
    coach: StudyCoachService,
    ctx: OwnerContext,
    document: dict,
    track: dict | None,
    *,
    occasion: str,
    local_date: str,
    call: PolicyCall,
) -> dict | None:
    """The teacher's validated decision and letter with resolved links, or None without a model."""
    track_id = track["id"] if track else None
    session_minutes = 0
    if track:
        zone = coach._timezone(ctx.owner_id)
        plan = coach.today(
            ctx, datetime.fromisoformat(local_date).replace(hour=12, tzinfo=zone),
            track_id=track_id, allow_replan=occasion == "morning",
        )
        session_minutes = plan.get("session_minutes", 0) if plan["track"] else 0
    resources = _resources(document, track)
    curated = ordered_problems(document, practice_lists_for(document, track_id), local_date)
    if track and (curated or is_dsa_direction(track)):
        practice = practice_candidates(coach.db, ctx, track, curated)
    else:
        practice = {problem["id"]: problem for problem in curated[:60]}
    context, inputs = teacher_context(
        document, track, occasion=occasion, local_date=local_date,
        session_minutes=session_minutes, resources=resources, practice=practice,
    )
    context["practice_pool"] = "owner practice lists" if curated else "catalog" if practice else ""
    result = await call(
        POLICY,
        f"Prepare the {occasion} note.",
        inputs,
        "Study state, as data:\n" + json.dumps(context, ensure_ascii=False),
    )
    if result is None:
        return None
    chosen = result.data["assignment"]
    if result.data["move"] == "carry_over":
        previous = open_assignment(document, track_id)
        # Older letters gave linkless entries a LeetCode URL based on their hashed ID.
        invented_links = {
            f"https://{HOST}/problems/{item['id']}/" for item in curated if not item.get("url")
        }
        problems = [
            {**problem, "url": None} if problem.get("url") in invented_links else problem
            for problem in previous.get("problems", [])
        ]
        resource_ids = previous.get("resource_ids", [])
    else:
        problems = [
            {
                "id": key,
                "title": practice[key]["title"],
                "difficulty": practice[key].get("difficulty"),
                "url": practice[key].get("url", f"https://{HOST}/problems/{key}/"),
            }
            for key in chosen["problem_ids"]
        ]
        resource_ids = chosen["resource_ids"]
    links = [resources[key] for key in resource_ids if key in resources] + [
        {"title": item["title"], "url": item["url"]} for item in problems
    ]
    return {"data": result.data, "links": links, "problems": problems}


async def write_requested_note(
    coach: StudyCoachService,
    ctx: OwnerContext,
    models: Mapping[str, ModelPort],
    document: dict,
    track: dict | None,
    now: datetime,
    request_id: str,
    app_url: str,
) -> dict:
    """A note the owner asked for. It may add optional extra work, never replacing the day's."""
    settings = SettingsService(coach.db, coach.clock).get(ctx)
    rules = policy(POLICY, settings)
    model = model_for(models, rules.tier, rules.name)
    if not is_live(model):
        raise DomainError(
            "model_not_configured",
            "A live chat model is needed to write your fresh note. Check model settings and retry.",
        )
    session = StudySessions(coach.db, coach.clock).current(ctx)

    async def call(name: str, message: str, inputs: dict, volatile: str) -> StructuredResult:
        request = rules.request(
            [ModelMessage.text("user", message)],
            volatile=volatile,
            attribution={"owner_id": ctx.owner_id, "study_session_id": session, "kind": name},
        )
        try:
            return await run_policy(
                ctx, rules, request, model, budgets=BudgetService(coach.db, coach.clock),
                study_session_id=session, request_id=f"study-note:{request_id}", inputs=inputs,
            )
        except OutputRejected as exc:
            raise DomainError(
                exc.code, "The coach couldn't prepare a usable note. Try requesting it again.",
                retryable=True,
            ) from exc

    local_date = now.date().isoformat()
    lesson = await teach(
        coach, ctx, document, track, occasion="requested", local_date=local_date, call=call,
    )
    letter = lesson["data"]["letter"]
    prepared = {"body": letter["body"].strip(), "links": lesson["links"]}
    assignment_id = None
    if track and coach.save_teacher_letter(
        ctx, track["id"], lesson["data"], revision=track["revision"],
        slot=f"on-demand:{request_id}", occasion="requested", local_date=local_date,
        links=lesson["links"], problems=lesson["problems"], request_id=f"requested:{request_id}",
    ):
        assignment_id = coach.data(ctx)["prepared"][f"on-demand:{request_id}"]["assignment_id"]
    return {
        "subject": letter["subject"].strip(),
        "body": letter_text(prepared, app_url),
        "assignment_id": assignment_id,
    }


def _resources(document: dict, track: dict | None) -> dict[str, dict]:
    if track is None:
        return {}
    resources = {}
    for item in document["subscriptions"]:
        if item["id"] in track.get("subscription_ids", []) and item.get("url"):
            resources[f"resource:{item['id']}"] = {
                "title": item.get("name") or item.get("provider") or "Course", "url": item["url"],
            }
    for item in document["sources"]:
        if (
            item.get("track_id") == track["id"] and item.get("url")
            and not item.get("excluded_from_fallback")
        ):
            resources[f"resource:{item['id']}"] = {
                "title": item.get("title") or item["url"], "url": item["url"],
            }
    return resources
