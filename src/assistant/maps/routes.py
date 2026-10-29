"""Learning map routes: starter maps, building one from sources, a map, a topic, his status
marks and links. Bodies carry the request ID."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.maps.builder import enqueue_build
from assistant.maps.seeds import catalogue
from assistant.maps.service import MapService

router = APIRouter()
RequestId = Field(min_length=1, max_length=128)


class AdoptSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str
    seed: str = Field(min_length=1, max_length=64)
    request_id: str = RequestId


class Build(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str
    subject: str = Field(min_length=1, max_length=200)
    source_ids: list[str] = Field(default_factory=list, max_length=50)
    request_id: str = RequestId


class Decide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = RequestId


class Status(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["new", "learning", "solid", "skip"]
    request_id: str = RequestId


class Learn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str | None = None
    request_id: str = RequestId


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_kind: Literal["recall_item", "dsa_problem", "interview_question", "lab", "misconception"]
    target_id: str = Field(min_length=1, max_length=200)
    request_id: str = RequestId


def maps(request: Request) -> MapService:
    return request.app.state.services.maps


@router.get("/maps/seeds")
def list_seeds(ctx: Owner) -> dict:
    return {"items": catalogue()}


@router.get("/maps")
def list_maps(ctx: Owner, request: Request, workspace_id: str) -> dict:
    return {"items": maps(request).list(ctx, workspace_id)}


@router.post("/maps/seed", status_code=201)
def adopt_seed(body: AdoptSeed, ctx: Owner, request: Request) -> dict:
    return maps(request).adopt_seed(ctx, body.workspace_id, body.seed, body.request_id)


@router.post("/maps/build", status_code=202)
def build_map(body: Build, ctx: Owner, request: Request) -> dict:
    jobs = request.app.state.services.jobs
    return enqueue_build(
        jobs, ctx, body.workspace_id, body.subject, body.request_id, body.source_ids
    )


@router.get("/maps/{map_id}")
def get_map(map_id: str, ctx: Owner, request: Request) -> dict:
    return maps(request).get(ctx, map_id)


@router.post("/maps/{map_id}/accept")
def accept_map(map_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return maps(request).accept(ctx, map_id, body.request_id)


@router.post("/maps/{map_id}/dismiss")
def dismiss_map(map_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return maps(request).dismiss(ctx, map_id, body.request_id)


@router.get("/map-nodes/{node_id}")
def get_node(node_id: str, ctx: Owner, request: Request) -> dict:
    return maps(request).node(ctx, node_id)


@router.post("/map-nodes/{node_id}/status")
def set_status(node_id: str, body: Status, ctx: Owner, request: Request) -> dict:
    return maps(request).set_status(ctx, node_id, body.status, body.request_id)


@router.post("/map-nodes/{node_id}/links")
def link(node_id: str, body: Link, ctx: Owner, request: Request) -> dict:
    return maps(request).link(ctx, node_id, body.target_kind, body.target_id, body.request_id)


@router.post("/map-nodes/{node_id}/learn", status_code=201)
def learn(node_id: str, body: Learn, ctx: Owner, request: Request) -> dict:
    """Learn mode on this topic, in the thread given or a new tutor thread."""
    return request.app.state.services.learn.start(ctx, node_id, body.request_id, body.thread_id)


@router.get("/threads/{thread_id}/learn")
def thread_learn(thread_id: str, ctx: Owner, request: Request) -> dict:
    return {"session": request.app.state.services.learn.for_thread(ctx, thread_id)}


@router.post("/threads/{thread_id}/learn/end")
def end_learn(thread_id: str, ctx: Owner, request: Request) -> dict:
    """Back to Answer mode."""
    return {"session": request.app.state.services.learn.end(ctx, thread_id)}
