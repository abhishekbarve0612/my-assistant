"""Authenticated companion resources. Disabled capabilities expose no mutations."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.learning.activity_catalog import catalog
from assistant.learning.activity_models import ActivityAction, Strict
from assistant.learning.stuck import StuckInput

router = APIRouter()


def enabled(request, feature="learning"):
    if not getattr(request.app.state.settings, f"companion_{feature}_enabled"):
        raise DomainError("not_found", "This companion capability is not enabled.")
    return request.app.state.services


class NewActivity(Strict):
    workspace_id: str
    kind: Literal[
        "choose",
        "order",
        "predict",
        "spot_mistake",
        "explain",
        "compare",
        "complete_diagram",
        "teach_back",
    ]
    topic_id: str | None = None
    thread_id: str | None = None
    fixture_id: str | None = None
    target_kind: Literal["misconception", "recall_item"] | None = None
    target_id: str | None = None
    request_id: str = Field(min_length=1, max_length=128)


class Act(Strict):
    action: ActivityAction
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


@router.get("/learning/companion-capabilities")
def capabilities(ctx: Owner, request: Request):
    config = request.app.state.settings
    return {
        name: getattr(config, f"companion_{name}_enabled")
        for name in ("learning", "visual", "personal")
    }


@router.get("/learning/activity-catalog")
def activity_catalog(ctx: Owner, request: Request):
    enabled(request)
    return {"items": catalog()}


@router.post("/learning/activities", status_code=201)
def new_activity(body: NewActivity, ctx: Owner, request: Request):
    services = enabled(request)
    return services.activities.request(
        ctx,
        body.workspace_id,
        body.kind,
        body.request_id,
        topic_id=body.topic_id,
        thread_id=body.thread_id,
        fixture_id=body.fixture_id,
        target_kind=body.target_kind,
        target_id=body.target_id,
    )


@router.get("/learning/activities/{run_id}")
def activity(run_id: str, ctx: Owner, request: Request):
    return enabled(request).activities.get(ctx, run_id)


@router.post("/learning/activities/{run_id}/actions")
def activity_action(run_id: str, body: Act, ctx: Owner, request: Request):
    return enabled(request).activities.act(
        ctx, run_id, body.action, body.expected_revision, body.request_id
    )


class NewStuck(StuckInput):
    request_id: str = Field(min_length=1, max_length=128)


class Intervention(Strict):
    intervention: str
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


class Outcome(Strict):
    outcome: Literal["helped", "not_yet", "paused", "dismissed"]
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


@router.post("/learning/stuck", status_code=201)
def start_stuck(body: NewStuck, ctx: Owner, request: Request):
    return enabled(request).stuck.start(
        ctx, body.model_dump(exclude={"request_id"}), body.request_id
    )


@router.get("/learning/stuck/{episode_id}")
def stuck(episode_id: str, ctx: Owner, request: Request):
    return enabled(request).stuck.get(ctx, episode_id)


@router.post("/learning/stuck/{episode_id}/intervention")
def stuck_intervention(episode_id: str, body: Intervention, ctx: Owner, request: Request):
    return enabled(request).stuck.choose(
        ctx, episode_id, body.intervention, body.expected_revision, body.request_id
    )


@router.post("/learning/stuck/{episode_id}/outcome")
def stuck_outcome(episode_id: str, body: Outcome, ctx: Owner, request: Request):
    return enabled(request).stuck.finish(
        ctx, episode_id, body.outcome, body.expected_revision, body.request_id
    )


@router.get("/map-nodes/{topic_id}/assistance")
def assistance(topic_id: str, ctx: Owner, request: Request):
    return enabled(request).assistance.suggest(ctx, topic_id)


@router.get("/threads/{thread_id}/learning-state")
def learning_state(thread_id: str, ctx: Owner, request: Request):
    services = enabled(request)
    with request.app.state.db.read() as conn:
        if not conn.execute(
            "SELECT 1 FROM threads WHERE id = ? AND owner_id = ?", (thread_id, ctx.owner_id)
        ).fetchone():
            raise DomainError("not_found", "That thread was not found.")
        run = conn.execute(
            "SELECT id FROM learning_activity_runs WHERE thread_id = ?"
            " AND owner_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (thread_id, ctx.owner_id),
        ).fetchone()
        episode = conn.execute(
            "SELECT id FROM stuck_episodes WHERE thread_id = ?"
            " AND owner_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (thread_id, ctx.owner_id),
        ).fetchone()
    return {
        "activity": services.activities.get(ctx, run[0]) if run else None,
        "stuck": services.stuck.get(ctx, episode[0]) if episode else None,
        "learn": services.learn.for_thread(ctx, thread_id),
        "board": services.boards.for_thread(ctx, thread_id),
        "mission": services.missions.for_thread(ctx, thread_id),
    }


class FinishCheckpoint(Strict):
    finished: Literal["warm_up", "explain", "check", "wrap"]
    activity_run_id: str | None = None
    checkpoint_id: str | None = None
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


@router.post("/threads/{thread_id}/learn/finish")
def finish_checkpoint(thread_id: str, body: FinishCheckpoint, ctx: Owner, request: Request):
    services = enabled(request)
    if body.finished == "check" and not body.activity_run_id:
        raise DomainError("invalid", "Submit this checkpoint's activity before continuing.")
    return services.learn.finish_step(
        ctx,
        thread_id,
        body.finished,
        activity_run_id=body.activity_run_id,
        checkpoint_id=body.checkpoint_id,
        expected_revision=body.expected_revision,
        request_id=body.request_id,
    )
