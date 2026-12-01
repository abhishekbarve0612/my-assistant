"""Compose an individual study email from the owner's current coaching context."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timedelta

from assistant.agent.contracts import ModelMessage, ModelPort, is_live, model_for
from assistant.agent.policies import OutputRejected, policy
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError, OwnerContext
from assistant.study_coach.dsa import is_dsa_direction, practice_candidates
from assistant.study_coach.practice_lists import ordered_problems, practice_lists_for
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.subscriptions import latest_subscription
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService

POLICY = "study_requested_email"


async def write_requested_email(
    coach: StudyCoachService,
    ctx: OwnerContext,
    models: Mapping[str, ModelPort],
    document: dict,
    track: dict | None,
    now: datetime,
    request_id: str,
    app_url: str,
) -> tuple[str, str]:
    settings = SettingsService(coach.db, coach.clock).get(ctx)
    rules = policy(POLICY, settings)
    model = model_for(models, rules.tier, rules.name)
    if not is_live(model):
        raise DomainError(
            "model_not_configured",
            "A live chat model is needed to write your fresh note. Check model settings and retry.",
        )
    context, references = _context(coach, ctx, document, track, now)
    session = StudySessions(coach.db, coach.clock).current(ctx)
    request = rules.request(
        [ModelMessage.text("user", "Write a fresh study email for me based on where I am now.")],
        volatile=json.dumps(context, ensure_ascii=False),
        attribution={
            "owner_id": ctx.owner_id, "study_session_id": session, "kind": POLICY,
        },
    )
    try:
        result = await run_policy(
            ctx, rules, request, model, budgets=BudgetService(coach.db, coach.clock),
            study_session_id=session, request_id=f"study-note:{request_id}",
            inputs={"reference_ids": list(references)},
        )
    except OutputRejected as exc:
        raise DomainError(
            exc.code, "The coach couldn't prepare a usable email. Try requesting a fresh note.",
            retryable=True,
        ) from exc
    subject = result.data["subject"].strip()
    body = [result.data["body"].strip()]
    links = [
        f"{references[key]['title']}\n{references[key]['url']}"
        for key in result.data["reference_ids"] if references[key]["url"]
    ]
    if links:
        body.append("\n\n".join(links))
    body.append(f"Open Study Coach\n{app_url}")
    return subject, "\n\n".join(body)


def _context(
    coach: StudyCoachService, ctx: OwnerContext, document: dict, track: dict | None, now: datetime,
) -> tuple[dict, dict[str, dict]]:
    track_id = track["id"] if track else None
    day = now.date().isoformat()
    discussion_id = document.get("discussion_id")
    lists = practice_lists_for(document, track_id)
    curated = ordered_problems(document, lists, day)
    problems = curated[:35]
    if not problems and track and is_dsa_direction(track):
        problems = list(practice_candidates(coach.db, ctx, track).values())[:35]
    references = {
        f"problem:{item['id']}": {
            **item,
            "url": item.get("url", f"https://leetcode.com/problems/{item['id']}/"),
        }
        for item in problems
    }
    subscriptions = [
        item for item in document["subscriptions"]
        if track and item["id"] in track.get("subscription_ids", [])
    ]
    for item in [*subscriptions, *document["sources"]]:
        if item.get("url") and (item in subscriptions or (
            item.get("track_id") == track_id and not item.get("excluded_from_fallback")
        )):
            references[f"resource:{item['id']}"] = {
                "title": item.get("title") or item["name"], "url": item["url"],
            }
    discussion = [
        item for item in document["discussion"] if item.get("track_id") == track_id
    ]
    draft_subscription = latest_subscription(discussion) or {}
    checkins = [
        item for item in document["checkins"]
        if item["track_id"] == track_id and item["local_date"] <= day
    ]
    milestone_titles = {
        item["id"]: item["title"] for item in document["milestones"] if item["track_id"] == track_id
    }
    today = coach.today(ctx, now, track_id=track_id) if track else None
    next_session = None
    if track:
        for offset in range(1, 8):
            plan = coach.today(ctx, now + timedelta(days=offset), track_id=track_id)
            if plan["milestone"]:
                next_session = _summarize_plan(plan)
                break
    context = {
        "local_date": day,
        "direction": {
            key: track.get(key) for key in (
                "title", "goal", "pace", "tone", "study_preferences", "weekly_minutes",
                "status", "scheduled_from", "target_date",
            )
        } if track else None,
        "today": _summarize_plan(today, milestone_titles) if today else None,
        "next_session": next_session,
        "checkins": [
            {key: item.get(key) for key in ("local_date", "state", "note", "adjustment")}
            | {"reported_step": milestone_titles.get(item.get("milestone_id"))}
            for item in checkins[-6:]
        ],
        "recent_discussion": [
            {"role": item["role"], "text": item["text"][:1600]} for item in discussion[-10:]
        ],
        "direction_draft": next(
            (item["direction_draft"] for item in reversed(discussion)
             if item.get("direction_draft")),
            None,
        ),
        "subscriptions": [
            {key: item.get(key) for key in ("name", "provider", "subject", "notes", "expires_on")}
            for item in subscriptions
        ],
        "subscription_mentioned_in_discussion": draft_subscription.get("draft") or None,
        "recent_notes": [
            {key: item[key] for key in ("local_date", "kind", "subject")}
            | {"excerpt": item["body"][:650], "step": (item.get("milestone") or {}).get("title")}
            for item in document["deliveries"]
            if item.get("state") == "sent" and not item.get("erased")
            and item["track_id"] == track_id
            and (track_id is not None or item.get("discussion_id") == discussion_id)
        ][-5:],
        "practice_pool": "owner practice lists" if curated else "catalog",
        "references": [
            {
                "id": key, "title": item["title"],
                "topics": item.get("topics"), "difficulty": item.get("difficulty"),
                "can_link": bool(item["url"]),
            }
            for key, item in references.items()
        ],
    }
    return context, references


def _summarize_plan(plan: dict, milestone_titles: dict | None = None) -> dict:
    step = plan.get("milestone")
    report = plan.get("checkin")
    return {
        "local_date": plan["local_date"],
        "reason": plan.get("reason"),
        "step": {
            key: step.get(key) for key in (
                "title", "finish_condition", "suggested_minutes", "suggested_smaller_version",
            )
        } | {"problems": [item["title"] for item in step.get("problems", [])]} if step else None,
        "checkin": {
            key: report.get(key) for key in ("state", "note", "adjustment")
        } | {"reported_step": (milestone_titles or {}).get(report.get("milestone_id"))}
        if report else None,
    }
