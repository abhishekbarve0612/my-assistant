"""Session purpose routes: thread intentions and parked tangents. Bodies carry the request ID."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.focus.decisions import Decisions
from assistant.focus.preferences import Preferences
from assistant.focus.service import FocusService
from assistant.identity.routes import Owner

RequestId = Field(min_length=1, max_length=128)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Intention(Body):
    text: str
    request_id: str = RequestId


class CloseIntention(Body):
    status: Literal["met", "partly", "not_met"]
    request_id: str = RequestId


class Park(Body):
    text: str
    message_id: str | None = None
    request_id: str = RequestId


class TangentDecision(Body):
    action: Literal["park", "dismiss", "done"]
    request_id: str = RequestId


class Convert(Body):
    to: Literal["todo", "thread"]
    request_id: str = RequestId


class NewPreference(Body):
    preset: str | None = None
    text: str | None = None
    message_id: str | None = None
    request_id: str = RequestId


class PreferenceDecision(Body):
    action: Literal["confirm", "dismiss", "remove"]
    request_id: str = RequestId


class NewDecision(Body):
    question: str
    assumptions: list[str]
    options: list[str]
    chosen: str
    experiment: str = ""
    expected: str = ""
    review_on: str | None = None
    thread_id: str | None = None
    request_id: str = RequestId


class Review(Body):
    outcome: str
    assumptions_held: list[bool]
    request_id: str = RequestId


def decisions(request: Request) -> Decisions:
    return request.app.state.services.decisions


def preferences(request: Request) -> Preferences:
    return request.app.state.services.preferences


def focus(request: Request) -> FocusService:
    return request.app.state.services.focus


router = APIRouter()


@router.get("/threads/{thread_id}/intention")
def get_intention(thread_id: str, ctx: Owner, request: Request) -> dict:
    return {"intention": focus(request).intention(ctx, thread_id)}


@router.put("/threads/{thread_id}/intention")
def set_intention(thread_id: str, body: Intention, ctx: Owner, request: Request) -> dict:
    return focus(request).set_intention(ctx, thread_id, body.text, body.request_id)


@router.post("/threads/{thread_id}/intention/close")
def close_intention(thread_id: str, body: CloseIntention, ctx: Owner, request: Request) -> dict:
    return focus(request).close_intention(ctx, thread_id, body.status, body.request_id)


@router.post("/threads/{thread_id}/tangents", status_code=201)
def park_tangent(thread_id: str, body: Park, ctx: Owner, request: Request) -> dict:
    return focus(request).park(ctx, thread_id, body.message_id, body.text, body.request_id)


@router.get("/workspaces/{workspace_id}/tangents")
def list_tangents(
    workspace_id: str, ctx: Owner, request: Request, thread_id: str | None = None
) -> dict:
    return {"items": focus(request).tangents(ctx, workspace_id, thread_id)}


@router.post("/tangents/{tangent_id}/decide")
def decide_tangent(tangent_id: str, body: TangentDecision, ctx: Owner, request: Request) -> dict:
    return focus(request).decide(ctx, tangent_id, body.action, body.request_id)


@router.post("/tangents/{tangent_id}/convert")
def convert_tangent(tangent_id: str, body: Convert, ctx: Owner, request: Request) -> dict:
    return focus(request).convert(ctx, tangent_id, body.to, body.request_id)


@router.get("/workspaces/{workspace_id}/preferences")
def list_preferences(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": preferences(request).list(ctx, workspace_id)}


@router.post("/workspaces/{workspace_id}/preferences", status_code=201)
def propose_preference(
    workspace_id: str, body: NewPreference, ctx: Owner, request: Request
) -> dict:
    return preferences(request).propose(
        ctx,
        workspace_id,
        body.request_id,
        preset=body.preset,
        text=body.text,
        message_id=body.message_id,
    )


@router.post("/preferences/{preference_id}/decide")
def decide_preference(
    preference_id: str, body: PreferenceDecision, ctx: Owner, request: Request
) -> dict:
    return preferences(request).decide(ctx, preference_id, body.action, body.request_id)


@router.get("/workspaces/{workspace_id}/decisions")
def list_decisions(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": decisions(request).list(ctx, workspace_id)}


@router.post("/workspaces/{workspace_id}/decisions", status_code=201)
def save_decision(workspace_id: str, body: NewDecision, ctx: Owner, request: Request) -> dict:
    fields = body.model_dump(exclude={"request_id"})
    return decisions(request).create(ctx, workspace_id, body.request_id, **fields)


@router.get("/decisions/{decision_id}")
def get_decision(decision_id: str, ctx: Owner, request: Request) -> dict:
    return decisions(request).get(ctx, decision_id)


@router.post("/decisions/{decision_id}/review")
def review_decision(decision_id: str, body: Review, ctx: Owner, request: Request) -> dict:
    return decisions(request).review(
        ctx, decision_id, body.outcome, body.assumptions_held, body.request_id
    )
