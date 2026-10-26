"""Attempts, disputes, repair proposals, usefulness signals, and recall items."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.learning.models import AttemptInput
from assistant.learning.recall import RecallService
from assistant.learning.recall_from import RecallFrom
from assistant.learning.service import LearningService

RequestId = Field(min_length=1, max_length=128)


class Body(BaseModel):
    # Unknown fields are refused, so a client cannot claim, say, an evidence type.
    model_config = ConfigDict(extra="forbid")


class RecordAttempt(Body):
    action_id: str | None = None
    prompt: str
    answer: str
    hints_used: int = Field(default=0, ge=0)
    source_refs: list[dict] = Field(default_factory=list)
    request_id: str = RequestId


class Dispute(Body):
    reason: str
    request_id: str = RequestId


class Decide(Body):
    request_id: str = RequestId


class Signal(Body):
    target_kind: str
    target_id: str
    useful: bool
    request_id: str = RequestId


class ProposeRecall(Body):
    items: list[dict]
    origin: dict
    request_id: str = RequestId


class RecallResult(Body):
    # V1 sends `passed`; V3 sends `result`, with the hints used and how sure he felt.
    passed: bool | None = None
    result: Literal["right", "partly", "wrong"] | None = None
    hints: int = Field(default=0, ge=0, le=10)
    confidence: Literal["low", "ok", "high"] = "ok"
    request_id: str = RequestId


class Pin(Body):
    pinned: bool
    request_id: str = RequestId


def learning(request: Request) -> LearningService:
    return request.app.state.services.learning


def recall(request: Request) -> RecallService:
    return request.app.state.services.recall


router = APIRouter()


@router.post("/workspaces/{workspace_id}/attempts", status_code=201)
def record_attempt(workspace_id: str, body: RecordAttempt, ctx: Owner, request: Request) -> dict:
    attempt = AttemptInput(
        action_id=body.action_id,
        prompt=body.prompt,
        answer=body.answer,
        hints_used=body.hints_used,
        source_refs=body.source_refs,
    )
    return learning(request).record(ctx, workspace_id, attempt, body.request_id).to_json()


@router.get("/workspaces/{workspace_id}/attempts")
def list_attempts(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": learning(request).list_attempts(ctx, workspace_id)}


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: str, ctx: Owner, request: Request) -> dict:
    return learning(request).get_attempt(ctx, attempt_id)


@router.post("/attempts/{attempt_id}/feedback")
def request_feedback(attempt_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    """Ask for model feedback on an attempt. Demo mode says so and never invents a review."""
    from assistant.agent.jobs import queue_attempt_feedback

    attempt = learning(request).get_attempt(ctx, attempt_id)
    job = queue_attempt_feedback(
        request.app.state.services.jobs, ctx, attempt["workspace_id"], attempt_id, None
    )
    if job is None:
        return {
            "job": None,
            "mode": "demo",
            "message": "No model is set up, so feedback was not requested.",
        }
    return {"job": job.to_json(), "mode": "live", "message": "Feedback is on its way."}


@router.post("/attempt-feedback/{feedback_id}/dispute", status_code=201)
def dispute_feedback(feedback_id: str, body: Dispute, ctx: Owner, request: Request) -> dict:
    return learning(request).dispute(
        ctx, "attempt_feedback", feedback_id, body.reason, body.request_id
    )


@router.get("/workspaces/{workspace_id}/repairs")
def list_repairs(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": learning(request).list_repairs(ctx, workspace_id)}


@router.post("/repairs/{repair_id}/{decision}")
def decide_repair(
    repair_id: str,
    decision: Literal["accept", "dismiss"],
    body: Decide,
    ctx: Owner,
    request: Request,
) -> dict:
    return learning(request).decide_repair(ctx, repair_id, decision, body.request_id)


@router.post("/feedback")
def usefulness(body: Signal, ctx: Owner, request: Request) -> dict:
    return learning(request).signal(
        ctx, body.target_kind, body.target_id, body.useful, body.request_id
    )


@router.post("/workspaces/{workspace_id}/recall-items", status_code=201)
def propose_recall(workspace_id: str, body: ProposeRecall, ctx: Owner, request: Request) -> dict:
    items = recall(request).propose(ctx, workspace_id, body.items, body.origin, body.request_id)
    return {"items": [item.to_json() for item in items]}


class RecallFromMaterial(Body):
    kind: Literal["note", "source"]
    id: str = Field(min_length=1, max_length=128)
    request_id: str = RequestId


@router.post("/workspaces/{workspace_id}/recall-items/from", status_code=202)
def recall_from(workspace_id: str, body: RecallFromMaterial, ctx: Owner, request: Request) -> dict:
    """Queue 3-5 recall questions from one note or source, proposed for the owner's OK."""
    services = request.app.state.services
    made = RecallFrom(services.recall.db, services.recall.clock, services.jobs)
    return made.queue(ctx, workspace_id, body.kind, body.id, body.request_id)


@router.get("/workspaces/{workspace_id}/recall-items")
def list_recall(
    workspace_id: str,
    ctx: Owner,
    request: Request,
    state: Literal["proposed", "active", "dismissed"] | None = None,
) -> dict:
    items = recall(request).list(ctx, workspace_id, state)
    return {"items": [item.to_json() for item in items]}


@router.get("/recall-items/due")
def due_recall(ctx: Owner, request: Request, workspace_id: str | None = None) -> dict:
    return {"items": [item.to_json() for item in recall(request).due(ctx, workspace_id)]}


@router.post("/recall-items/{item_id}/accept")
def accept_recall(item_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return recall(request).accept(ctx, item_id, body.request_id).to_json()


@router.post("/recall-items/{item_id}/dismiss")
def dismiss_recall(item_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return recall(request).dismiss(ctx, item_id, body.request_id).to_json()


@router.post("/recall-items/{item_id}/results")
def recall_result(item_id: str, body: RecallResult, ctx: Owner, request: Request) -> dict:
    item = recall(request).record_result(
        ctx,
        item_id,
        body.passed,
        body.request_id,
        result=body.result,
        hints=body.hints,
        confidence=body.confidence,
    )
    return item.to_json()


@router.post("/recall-items/{item_id}/pin")
def pin_recall(item_id: str, body: Pin, ctx: Owner, request: Request) -> dict:
    return recall(request).pin(ctx, item_id, body.pinned, body.request_id).to_json()


@router.post("/recall-items/{item_id}/slow-down")
def slow_recall(item_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return recall(request).slow_down(ctx, item_id, body.request_id).to_json()


@router.post("/recall-items/{item_id}/retire")
def retire_recall(item_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return recall(request).retire(ctx, item_id, body.request_id).to_json()
