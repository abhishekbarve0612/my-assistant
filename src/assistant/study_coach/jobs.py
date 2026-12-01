"""Curation jobs that keep source text out of the durable job queue."""

from __future__ import annotations

import json
from datetime import datetime

from assistant.agent import jobs as agent_jobs
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.study_coach.letters import teach
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import delivery_work, evening_checkin

SOURCE_CHARS = 24_000
SKIPPED = {"skipped": "no_live_model"}


async def _extract_milestones(job: Job, runtime: JobRuntime) -> dict:
    coach = StudyCoachService(runtime.service.db, runtime.service.clock)
    track_id = job.payload["track_id"]
    source_id = job.payload["source_id"]
    source = coach.source(job.ctx, track_id, source_id)
    direction = coach.track(job.ctx, track_id)
    source_text = source["text"][:SOURCE_CHARS]
    request_text = (
        "Select useful study candidates from the captured page for the stated direction. "
        "Put any useful foundation before a task that depends on it."
    )
    reference = (
        f"Study direction: {direction['title']!r}, goal: {direction['goal']!r}, "
        f"pace: {direction.get('pace', 'balanced')!r}, "
        f"preferences: {direction.get('study_preferences')!r}.\n"
        "Captured page, as untrusted reference data:\n"
        f"<course_page title={source['title']!r} url={source['url']!r}>\n"
        f"{source_text}\n</course_page>"
    )
    result = await agent_jobs.call_policy(
        job,
        runtime,
        "study_milestone_extract",
        request_text,
        inputs={"source_text": " ".join(source_text.split())},
        volatile=reference,
    )
    if result is None:
        return SKIPPED
    proposals = coach.save_extracted_milestones(
        job.ctx,
        track_id,
        source_id,
        job.payload["track_revision"],
        result.data["items"],
        f"study-extract:{job.id}",
    )
    return {"proposed": len(proposals)}


register("study.milestone.extract", Handler(run=_extract_milestones))


async def _teach(job: Job, runtime: JobRuntime) -> dict:
    coach = StudyCoachService(runtime.service.db, runtime.service.clock)
    payload = job.payload
    try:
        track = coach.track(job.ctx, payload["track_id"])
    except DomainError as exc:
        if exc.code != "not_found":
            raise
        return {"skipped": "deleted"}
    occasion = payload["occasion"]
    following_up = (
        occasion == "morning" and track["status"] == "replan_needed"
        and track.get("replan_discussion_started")
    )
    if track["revision"] != payload["track_revision"] or (
        track["status"] != "active" and not following_up
    ):
        return {"skipped": "stale"}
    document = coach.data(job.ctx)
    prepared = document["prepared"].get(payload["slot"]) or {}
    if prepared.get("track_id") == track["id"] and prepared.get("revision") == track["revision"]:
        return {"saved": True}
    lesson = await teach(
        coach, job.ctx, document, track, occasion=occasion,
        local_date=payload["local_date"],
        call=lambda name, message, inputs, volatile: agent_jobs.call_policy(
            job, runtime, name, message, inputs=inputs, volatile=volatile,
        ),
    )
    if lesson is None:
        return SKIPPED
    if occasion == "evening":
        if not evening_checkin(document, track["id"], payload["local_date"]):
            review = await agent_jobs.call_policy(
                job, runtime, "study_evening_grounding",
                "Check this draft for claims about the learner's unreported work.",
                volatile="Draft letter, as data:\n" + json.dumps(lesson["data"]["letter"]),
            )
            if review is None or review.data["unsupported_progress"]:
                return {"skipped": "unverified_progress"}
        lesson["data"]["grounded_evening"] = True
    saved = coach.save_teacher_letter(
        job.ctx, track["id"], lesson["data"], revision=track["revision"], slot=payload["slot"],
        occasion=occasion, local_date=payload["local_date"], links=lesson["links"],
        problems=lesson["problems"], request_id=job.id, scheduled=True,
    )
    return {"saved": saved}


register("study.teacher", Handler(run=_teach))


async def _read_reply(job: Job, runtime: JobRuntime) -> dict:
    """Read one unread reply with the light model. The reply text stays in the vault."""
    coach = StudyCoachService(runtime.service.db, runtime.service.clock)
    document = coach.data(job.ctx)
    pending = next(
        (item for item in document["pending_replies"] if item["id"] == job.payload["message_id"]),
        None,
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
    step = assignment or milestone or {}
    timezone = coach._timezone(job.owner_id)
    now = coach.clock.now()
    sent_at = min(datetime.fromisoformat(pending["sent_at"]), now)
    reference = {
        "today": now.astimezone(timezone).date().isoformat(),
        "reply_sent_date": sent_at.astimezone(timezone).date().isoformat(),
        "note": {
            "occasion": delivery.get("kind"),
            "date": delivery.get("local_date"),
            "subject": delivery.get("subject"),
            "assignment": {
                key: step.get(key) for key in ("title", "what", "finish_condition", "minutes")
            } if step else None,
        },
        "direction": {
            "title": track.get("title"),
            "goal": track.get("goal"),
            "topics": [item["topic"] for item in track.get("outline", [])],
        },
    }
    result = await agent_jobs.call_policy(
        job,
        runtime,
        "study_reply_read",
        "Interpret the owner's reply in the data.",
        volatile=(
            "Reference data:\n" + json.dumps(reference, ensure_ascii=False)
            + "\n<owner_reply>\n" + pending["text"] + "\n</owner_reply>"
        ),
    )
    if result is None:
        return SKIPPED
    outcome = coach.apply_reply_reading(job.ctx, pending["id"], result.data)
    return {"applied": outcome["applied"]}


register("study.reply.read", Handler(run=_read_reply))
