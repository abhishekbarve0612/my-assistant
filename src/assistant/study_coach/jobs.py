"""Curation jobs that keep source text out of the durable job queue."""

from __future__ import annotations

from assistant.agent import jobs as agent_jobs
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.study_coach.letters import read_pending_reply, teach
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import evening_checkin, evening_work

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
        latest = coach.data(job.ctx)
        day = payload["local_date"]
        if (
            evening_work(latest, track["id"], day) != evening_work(document, track["id"], day)
            or evening_checkin(latest, track["id"], day)
            != evening_checkin(document, track["id"], day)
            or any(item["track_id"] == track["id"] for item in latest["pending_replies"])
        ):
            return {"skipped": "new_progress"}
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
    return await read_pending_reply(
        coach, job.ctx, job.payload["message_id"],
        call=lambda name, message, inputs, volatile: agent_jobs.call_policy(
            job, runtime, name, message, inputs=inputs, volatile=volatile,
        ),
    )


register("study.reply.read", Handler(run=_read_reply))
