"""Curation jobs that keep source text out of the durable job queue."""

from __future__ import annotations

import json

from assistant.agent import jobs as agent_jobs
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.study_coach.letters import read_pending_reply, teach
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import evening_checkin, evening_slot
from assistant.study_coach.traces import CoachTrace

SOURCE_CHARS = 24_000
SKIPPED = {"skipped": "no_live_model"}
UNREPORTED_FEEDBACK = (
    "Your previous draft claimed or implied an outcome for today's work, but the learner "
    "has not reported on it. Rewrite it without saying or presupposing that they started, "
    "finished, kept up, struggled with or missed the work."
)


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
        trace=_trace(coach, job, "milestone_extract"),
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
    contact = occasion in {"reset", "weekly"} and track["status"] == "replan_needed"
    if track["revision"] != payload["track_revision"] or (
        track["status"] != "active" and not following_up and not contact
    ):
        return {"skipped": "stale"}
    document = coach.data(job.ctx)
    prepared = document["prepared"].get(payload["slot"]) or {}
    if (
        prepared.get("track_id") == track["id"] and prepared.get("revision") == track["revision"]
        and prepared.get("model_authored")
    ):
        return {"saved": True}
    day = payload["local_date"]
    unreported = occasion == "evening" and evening_checkin(document, track["id"], day) is None
    trace = _trace(coach, job, occasion)
    feedback = ""
    for attempt in range(2):
        lesson = await teach(
            coach, job.ctx, document, track, occasion=occasion, local_date=day,
            call=_teacher_call(job, runtime, feedback, attempt, trace),
        )
        if lesson is None:
            return SKIPPED
        if not unreported or lesson["data"]["move"] == "skip":
            break
        review = await agent_jobs.call_policy(
            job, runtime, "study_evening_grounding",
            "Check this draft for claims about the learner's unreported work.",
            volatile="Draft letter, as data:\n" + json.dumps(lesson["data"]["letter"]),
            trace=trace, **({"name_suffix": f"revision{attempt}"} if attempt else {}),
        )
        if review is None:
            return SKIPPED
        if not review.data["unsupported_progress"]:
            break
        feedback = UNREPORTED_FEEDBACK
    else:
        return {"skipped": "unverified_progress"}
    if occasion == "evening":
        latest = coach.data(job.ctx)
        if evening_slot(latest, track["id"], day) != payload["slot"] or any(
            item["track_id"] == track["id"] for item in latest["pending_replies"]
        ):
            return {"skipped": "new_progress"}
        lesson["data"]["grounded_evening"] = True
    lesson["data"]["authorship"] = {"trace_id": trace.run_id, "models": trace.models}
    saved = coach.save_teacher_letter(
        job.ctx, track["id"], lesson["data"], revision=track["revision"], slot=payload["slot"],
        occasion=occasion, local_date=payload["local_date"], links=lesson["links"],
        problems=lesson["problems"], request_id=job.id, scheduled=True,
    )
    return {"saved": saved}


def _teacher_call(job: Job, runtime: JobRuntime, feedback: str, attempt: int, trace):
    async def call(name, message, inputs, volatile):
        if feedback and name == "study_teacher":
            message = f"{message}\n\n{feedback}"
        retry = {"name_suffix": f"revision{attempt}"} if attempt else {}
        return await agent_jobs.call_policy(
            job, runtime, name, message, inputs=inputs, volatile=volatile, trace=trace,
            **retry,
        )

    return call


def _trace(coach: StudyCoachService, job: Job, kind: str) -> CoachTrace:
    return CoachTrace(coach.db, coach.clock, coach.vault, job.owner_id, f"job:{job.id}", kind)


register("study.teacher", Handler(run=_teach))


async def _read_reply(job: Job, runtime: JobRuntime) -> dict:
    """Read one unread reply with the light model. The reply text stays in the vault."""
    coach = StudyCoachService(runtime.service.db, runtime.service.clock)
    return await read_pending_reply(
        coach, job.ctx, job.payload["message_id"],
        call=lambda name, message, inputs, volatile: agent_jobs.call_policy(
            job, runtime, name, message, inputs=inputs, volatile=volatile,
            trace=_trace(coach, job, "reply_read"),
        ),
    )


register("study.reply.read", Handler(run=_read_reply))
