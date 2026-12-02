"""Gather the owner's study state, prepare the lesson and resolve its resource links."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from functools import partial

from assistant.agent.contracts import ModelMessage, ModelPort, is_live, model_for
from assistant.agent.policies import OutputRejected, policy
from assistant.agent.prompts import prompt
from assistant.agent.structured import StructuredResult, run_policy
from assistant.core.contracts import DomainError, OwnerContext
from assistant.dsa.leetcode import HOST
from assistant.study_coach.dsa import practice_candidates
from assistant.study_coach.practice_lists import practice_entries, practice_lists_for
from assistant.study_coach.requested import PolicyCall, requested_lesson
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import (
    delivery_work,
    letter_text,
    open_assignment,
    teacher_context,
)
from assistant.study_coach.traces import CoachTrace
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService

POLICY = "study_teacher"
RECENTLY_DONE_DAYS = 7
log = logging.getLogger(__name__)
REQUEST_STAGE_LABELS = {
    "study_message_filter": "sorting your Telegram messages",
    "study_request_read": "understanding your request",
    "study_teacher": "drafting your email",
    "study_note_review": "reviewing your email",
}


async def read_pending_reply(
    coach: StudyCoachService, ctx: OwnerContext, message_id: str, *, call: PolicyCall,
) -> dict:
    """Interpret an unread reply in the context of the exact note it answers."""
    document = coach.data(ctx)
    pending = next(
        (item for item in document["pending_replies"] if item["id"] == message_id), None,
    )
    if pending is None:
        return {"skipped": "already_read"}
    delivery = next(
        (item for item in document["deliveries"] if item["id"] == pending["delivery_id"]), {}
    )
    track = next((t for t in document["tracks"] if t["id"] == pending["track_id"]), {})
    assignment_id, milestone = delivery_work(document, delivery) if delivery else (None, None)
    assignment = next(
        (a for a in document["assignments"] if a["id"] == assignment_id), None
    )
    result = await _read_reply(
        coach, ctx, track, step=assignment or milestone, text=pending["text"],
        sent_at=pending["sent_at"], call=call, note={
            "occasion": delivery.get("kind"), "date": delivery.get("local_date"),
            "subject": delivery.get("subject"),
        },
    )
    if result is None:
        return {"skipped": "no_live_model"}
    outcome = coach.apply_reply_reading(ctx, message_id, result.data)
    return {"applied": outcome["applied"]}


async def _read_reply(
    coach: StudyCoachService, ctx: OwnerContext, track: dict, *, step: dict | None,
    text: str, sent_at: str, call: PolicyCall, note: dict,
) -> StructuredResult | None:
    timezone = coach._timezone(ctx.owner_id)
    now = coach.clock.now()
    sent = min(datetime.fromisoformat(sent_at), now)
    reference = {
        "today": now.astimezone(timezone).date().isoformat(),
        "reply_sent_date": sent.astimezone(timezone).date().isoformat(),
        "note": {
            **note,
            "assignment": {
                key: step.get(key) for key in ("title", "what", "finish_condition", "minutes")
            } | {
                "problems": [item["title"] for item in step.get("problems", [])],
            } if step else None,
        },
        "direction": {
            "title": track.get("title"),
            "goal": track.get("goal"),
            "topics": [item["topic"] for item in track.get("outline", [])],
        },
    }
    return await call(
        "study_reply_read", "Interpret the owner's reply in the data.", {},
        "Reference data:\n" + json.dumps(reference, ensure_ascii=False)
        + "\n<owner_reply>\n" + text + "\n</owner_reply>",
    )


async def teach(
    coach: StudyCoachService,
    ctx: OwnerContext,
    document: dict,
    track: dict | None,
    *,
    occasion: str,
    local_date: str,
    call: PolicyCall,
    history: tuple[list[dict], list[dict]] | None = None,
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
    lists = (
        practice_lists_for(document, track_id) if occasion in {"morning", "requested"} else []
    )
    curated = practice_entries(lists)
    practice = (
        practice_candidates(coach.db, ctx, track or {}, curated)
        if occasion in {"morning", "requested"} else {}
    )
    week_ago = (date.fromisoformat(local_date) - timedelta(days=RECENTLY_DONE_DAYS)).isoformat()
    recently_done = {
        problem.get("id")
        for item in document["assignments"]
        if item["track_id"] == track_id and item["state"] == "done" and any(
            report["outcome"] == "done" and report["local_date"] >= week_ago
            for report in item.get("reports", [])
        )
        for problem in item.get("problems", [])
    }
    practice = {key: item for key, item in practice.items() if key not in recently_done}
    schedule_changes = None
    if track_id:
        discussion, schedule_changes = history or coach.letter_history(
            ctx, track_id, local_date=local_date,
        )
        discussion = await _study_messages(discussion, call)
        if discussion is None:
            return None
        document = {**document, "discussion": discussion}
    context, inputs = teacher_context(
        document, track, occasion=occasion, local_date=local_date,
        session_minutes=session_minutes, resources=resources, practice=practice,
        schedule_changes=schedule_changes,
    )
    if practice:
        context["practice_pool"] = "owner practice lists" if lists else "optional DSA catalog"
        inputs["uses_owner_list"] = bool(lists)
    briefing = "reconnect" if occasion in {"reset", "weekly"} else occasion
    brief, review = {}, None
    if occasion == "requested":
        data, brief, review = await requested_lesson(
            call, context, inputs, practice, prompt("study_teacher_requested"),
        )
    else:
        result = await call(
            POLICY, prompt(f"study_teacher_{briefing}"), inputs,
            "Study state, as data:\n" + json.dumps(context, ensure_ascii=False),
        )
        if result is None:
            return None
        data = result.data
    chosen = data["assignment"]
    if data["move"] == "carry_over":
        previous = open_assignment(document, track_id)
        # Older letters gave linkless entries a LeetCode URL based on their hashed ID.
        invented_links = {
            f"https://{HOST}/problems/{item['id']}/"
            for item in curated if not item.get("url")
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
    return {
        "data": data, "links": links, "problems": problems, "requested_brief": brief,
        "review": review,
    }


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
    teacher = policy(POLICY, settings)
    teacher_model = model_for(models, teacher.tier, teacher.name)
    if not is_live(teacher_model):
        raise DomainError(
            "model_not_configured",
            getattr(
                teacher_model, "reason",
                "A live chat model is needed to write your fresh note. "
                "Check model settings and retry.",
            ),
        )
    session = StudySessions(coach.db, coach.clock).current(ctx)
    trace = CoachTrace(
        coach.db, coach.clock, coach.vault, ctx.owner_id, f"send-now:{request_id}", "requested",
    )

    async def call(
        name: str, message: str, inputs: dict, volatile: str, *, reply_id: str | None = None,
    ) -> StructuredResult | None:
        rules = teacher if name == POLICY else policy(name, settings)
        model = teacher_model if name == POLICY else model_for(models, rules.tier, rules.name)
        if not is_live(model):
            model = teacher_model
        request = rules.request(
            [ModelMessage.text("user", message)],
            volatile=volatile,
            attribution={"owner_id": ctx.owner_id, "study_session_id": session, "kind": name},
        )
        budget_id = f"study-note:{request_id}:{name}"
        if reply_id is not None:
            budget_id += f":{reply_id}"
        if inputs.get("revision"):
            budget_id += ":revision"
        try:
            return await run_policy(
                ctx, rules, request, model, budgets=BudgetService(coach.db, coach.clock),
                study_session_id=session, request_id=budget_id, inputs=inputs, trace=trace,
            )
        except OutputRejected as exc:
            log.warning("Study Coach output rejected stage=%s details=%s", name, exc.details)
            if reply_id is not None:
                return None  # The teacher still receives the unread reply with its anchor.
            stage = REQUEST_STAGE_LABELS[name]
            issues = exc.details.get("problems", [])
            issue = (issues[0] if issues else "the response did not match the format")[:240]
            raise DomainError(
                exc.code,
                f"The coach could not finish {stage} after a repair attempt. "
                f"The model output failed this check: {issue}. No email was sent.",
                retryable=True,
                details={"stage": name, "problems": issues},
            ) from exc
        except DomainError as exc:
            if reply_id is not None:
                raise
            stage = REQUEST_STAGE_LABELS[name]
            raise DomainError(
                exc.code,
                f"The coach stopped while {stage}. {exc.message} No email was sent.",
                retryable=exc.retryable,
                details={**exc.details, "stage": name},
            ) from exc

    local_date = now.date().isoformat()
    history = None
    if track:
        pending = sorted(
            (item for item in document["pending_replies"] if item["track_id"] == track["id"]),
            key=lambda item: datetime.fromisoformat(item["sent_at"]),
        )
        for item in pending:
            await read_pending_reply(
                coach, ctx, item["id"], call=partial(call, reply_id=item["id"]),
            )
        if pending:
            document = coach.data(ctx)
            track = coach.track(ctx, track["id"])

        history = coach.letter_history(ctx, track["id"], local_date=local_date)

    lesson = await teach(
        coach, ctx, document, track, occasion="requested", local_date=local_date, call=call,
        history=history,
    )
    data = lesson["data"]
    letter = data["letter"]
    assignment = None
    if track and data["assignment"]["title"].strip():
        assignment = {
            **data["assignment"], "move": data["move"], "problems": lesson["problems"],
            "supersedes_id": lesson["requested_brief"].get("supersedes_id"),
        }
    return {
        "subject": letter["subject"].strip(),
        "body": letter_text({**letter, "links": lesson["links"]}, app_url),
        "assignment": assignment,
        "problem_ids": data["assignment"]["problem_ids"],
        "track_revision": track["revision"] if track else None,
        "review": lesson["review"],
        "authorship": {"trace_id": trace.run_id, "models": trace.models},
    }


async def _study_messages(discussion: list[dict], call: PolicyCall) -> list[dict] | None:
    """Drop the learner's Telegram messages the light model reads as unrelated to study.

    Telegram is their general assistant too, so private messages arrive with study ones."""
    chat = [item for item in discussion if item.get("source") == "telegram"]
    if not chat:
        return discussion
    result = await call(
        "study_message_filter", "Choose the messages about the learner's study.",
        {"ids": [item["id"] for item in chat]},
        "Telegram messages, as data:\n" + json.dumps([
            {"id": item["id"], "at": item["created_at"], "text": item["text"][:2_000]}
            for item in chat
        ], ensure_ascii=False),
    )
    if result is None:
        return None
    keep = set(result.data["study_ids"])
    return [item for item in discussion if item.get("source") != "telegram" or item["id"] in keep]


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
