"""Shared helpers for the V3 tests: an app with services, scripted models, and weak points."""

from __future__ import annotations

import asyncio
import json

from assistant.core.clock import Clock
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.learning.models import AttemptInput
from assistant.learning.service import insert_attempt, insert_feedback

HEADERS = {"X-Assistant-Request": "1"}


def live(app, clock, ctx, agent_jobs, *replies):
    """Script the background and conversation models with JSON replies, in order."""
    from model_fakes import DONE, GatedModel, set_budget, text, usage

    set_budget(app.state.db, clock, ctx)
    calls = [[text(json.dumps(r)), usage(900, 300), DONE] for r in replies]
    model = GatedModel(*calls, paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


def run_jobs(services) -> None:
    async def drain():
        while await run_once(services.jobs, HANDLERS, "test-worker"):
            pass

    asyncio.run(drain())


def weak_feedback(app, ctx, clock: Clock, workspace: str, prompt: str, answer: str, text: str):
    """An attempt with model feedback, as V1's feedback job leaves it. Returns
    (attempt_id, feedback_id)."""
    with app.state.db.write() as conn:
        attempt_id = insert_attempt(
            conn,
            ctx,
            clock,
            workspace,
            None,
            AttemptInput(None, prompt, answer, 0, []),
            "rubric_reviewed",
        )
        feedback_id = insert_feedback(conn, ctx, clock, attempt_id, text, None, "model")
    return attempt_id, feedback_id


def prompt_of(model, index: int = 0) -> str:
    return model.requests[index].messages[0].content[0]["text"]
