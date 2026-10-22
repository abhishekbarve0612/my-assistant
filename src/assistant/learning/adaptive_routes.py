"""V3 adaptive learning routes: misconceptions. Bodies carry the request ID."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.learning.misconceptions import Misconceptions

RequestId = Field(min_length=1, max_length=128)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewMisconception(Body):
    statement: str
    topic: str = ""
    request_id: str = RequestId


class MisconceptionChanges(Body):
    statement: str | None = None
    topic: str | None = None
    request_id: str = RequestId


class MisconceptionDecision(Body):
    action: Literal["accept", "dismiss", "resolve", "reopen"]
    request_id: str = RequestId


class Merge(Body):
    other_id: str
    request_id: str = RequestId


class Scan(Body):
    request_id: str = RequestId


def misconceptions(request: Request) -> Misconceptions:
    return request.app.state.services.misconceptions


router = APIRouter()


@router.get("/workspaces/{workspace_id}/misconceptions")
def list_misconceptions(
    workspace_id: str, ctx: Owner, request: Request, state: str | None = None
) -> dict:
    return {"items": misconceptions(request).list(ctx, workspace_id, state)}


@router.post("/workspaces/{workspace_id}/misconceptions", status_code=201)
def add_misconception(
    workspace_id: str, body: NewMisconception, ctx: Owner, request: Request
) -> dict:
    return misconceptions(request).create(
        ctx, workspace_id, body.statement, body.topic, body.request_id
    )


@router.post("/workspaces/{workspace_id}/misconceptions/scan", status_code=202)
def scan_misconceptions(workspace_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    job = misconceptions(request).scan(ctx, workspace_id, body.request_id)
    return {"job": job.to_json() if job else None}


@router.get("/misconceptions/{misconception_id}")
def get_misconception(misconception_id: str, ctx: Owner, request: Request) -> dict:
    return misconceptions(request).get(ctx, misconception_id)


@router.patch("/misconceptions/{misconception_id}")
def change_misconception(
    misconception_id: str, body: MisconceptionChanges, ctx: Owner, request: Request
) -> dict:
    return misconceptions(request).update(
        ctx, misconception_id, body.request_id, statement=body.statement, topic=body.topic
    )


@router.post("/misconceptions/{misconception_id}/decide")
def decide_misconception(
    misconception_id: str, body: MisconceptionDecision, ctx: Owner, request: Request
) -> dict:
    return misconceptions(request).decide(ctx, misconception_id, body.action, body.request_id)


@router.post("/misconceptions/{misconception_id}/merge")
def merge_misconceptions(misconception_id: str, body: Merge, ctx: Owner, request: Request) -> dict:
    return misconceptions(request).merge(ctx, misconception_id, body.other_id, body.request_id)
