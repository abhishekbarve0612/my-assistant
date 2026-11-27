"""Curation jobs that keep source text out of the durable job queue."""

from __future__ import annotations

from assistant.agent import jobs as agent_jobs
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.study_coach.service import StudyCoachService

SOURCE_CHARS = 24_000
SKIPPED = {"skipped": "no_live_model"}


async def _extract_milestones(job: Job, runtime: JobRuntime) -> dict:
    coach = StudyCoachService(runtime.service.db, runtime.service.clock)
    track_id = job.payload["track_id"]
    source_id = job.payload["source_id"]
    source = coach.source(job.ctx, track_id, source_id)
    source_text = source["text"][:SOURCE_CHARS]
    request_text = (
        "Propose ordered study milestones from the owner's captured page. "
        "Return only the structured proposals."
    )
    reference = (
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
