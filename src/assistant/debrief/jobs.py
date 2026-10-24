"""The `debrief.write` job: compose, word (model or template), store, place tasks."""

from __future__ import annotations

import logging

from assistant.agent.jobs import call_policy
from assistant.coaching.daily import DailyPlanner
from assistant.continuity.profile import ProfileService
from assistant.core.contracts import DomainError
from assistant.debrief import writer
from assistant.debrief.service import WRITE_JOB, Debriefs
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.learning.exercises import Exercises
from assistant.workspaces.service import SettingsService

log = logging.getLogger(__name__)


def service(db, clock, jobs) -> Debriefs:
    availability = ProfileService(db, clock, SettingsService(db, clock))
    return Debriefs(db, clock, jobs, DailyPlanner(db, clock, availability=availability))


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    debriefs = service(db, clock, runtime.service)
    try:
        composed = debriefs.compose(job.ctx, job.payload["id"])
    except DomainError as exc:
        if exc.code == "not_found":
            return {"gone": True}
        raise
    if composed["row"]["state"] != "writing":
        return {"gone": True}
    draft, planned = composed["draft"], composed["tasks"]
    wording, reason = "template", None
    analysis = composed["analysis"]
    if analysis["entries"] and (draft["went_well"] or draft["noticed"] or planned):
        message, inputs = writer.model_message(analysis, planned, draft, composed["row"]["tone"])
        try:
            result = await call_policy(job, runtime, "debrief", message, inputs=inputs)
        except DomainError as exc:  # a refused budget or an answer that failed its checks
            result, reason = None, f"Kept the plain wording: {exc.message}"
        if result is not None:
            draft, planned = writer.apply(analysis, draft, planned, result.data)
            wording = "model"
    stored = debriefs.finish(job.ctx, composed, draft, planned, wording, reason)
    _prepare_repair(db, clock, runtime, job, stored)
    return {"state": stored["state"], "wording": stored["wording"], "tasks": len(stored["tasks"])}


def _prepare_repair(db, clock, runtime: JobRuntime, job: Job, stored: dict) -> None:
    """One repair exercise made ready overnight, when a task needs it and a model can write it."""
    from assistant.agent.jobs import live_model

    repair = next((t for t in stored["tasks"] if t["kind"] == "repair"), None)
    if repair is None or live_model("background", "exercise") is None:
        return
    misconception = next((r["id"] for r in repair["refs"] if r["kind"] == "misconception"), None)
    if misconception is None:
        return
    try:
        Exercises(db, clock, runtime.service).request(
            job.ctx, "misconception", misconception, f"debrief-exercise:{stored['id']}",
            no_rush=True,
        )  # fmt: skip
    except DomainError as exc:
        log.info("debrief exercise not prepared: %s", exc.message)


register(WRITE_JOB, Handler(run=_run))
