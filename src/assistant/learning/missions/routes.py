"""Authenticated deterministic missions, gated with the visual capability."""

from fastapi import APIRouter, Request
from pydantic import Field

from assistant.identity.routes import Owner
from assistant.learning.activity_models import Strict
from assistant.learning.companion_routes import enabled
from assistant.learning.missions.models import MissionAction

router = APIRouter()


class Create(Strict):
    workspace_id: str
    catalog_id: str
    thread_id: str | None = None
    request_id: str = Field(min_length=1, max_length=128)


class Act(Strict):
    action: MissionAction
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


@router.get("/learning/missions/catalog")
def catalog(ctx: Owner, request: Request):
    return enabled(request, "visual").missions.catalog(ctx)


@router.post("/learning/missions", status_code=201)
def create(body: Create, ctx: Owner, request: Request):
    return enabled(request, "visual").missions.start(
        ctx,
        body.workspace_id,
        body.catalog_id,
        body.request_id,
        thread_id=body.thread_id,
    )


@router.get("/learning/missions/{run_id}")
def get(run_id: str, ctx: Owner, request: Request):
    return enabled(request, "visual").missions.get(ctx, run_id)


@router.post("/learning/missions/{run_id}/actions")
def act(run_id: str, body: Act, ctx: Owner, request: Request):
    return enabled(request, "visual").missions.act(
        ctx,
        run_id,
        body.action,
        body.expected_revision,
        body.request_id,
    )
