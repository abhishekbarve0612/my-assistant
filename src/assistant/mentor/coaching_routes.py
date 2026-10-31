"""Authenticated, capability-gated personal habit experiment endpoints."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field

from assistant.identity.routes import Owner
from assistant.learning.companion_routes import enabled
from assistant.mentor.habit_models import HabitInput, HabitReport, Strict

router = APIRouter()
RequestId = Field(min_length=1, max_length=128)
Revision = Field(ge=1, strict=True)


class NewHabit(HabitInput):
    request_id: str = RequestId


class Decision(Strict):
    decision: Literal["accept", "dismiss"]
    expected_revision: int = Revision
    request_id: str = RequestId


class CheckIn(HabitReport):
    expected_revision: int = Revision
    request_id: str = RequestId


class Transition(Strict):
    state: Literal["paused", "active", "dropped", "completed"]
    expected_revision: int = Revision
    request_id: str = RequestId


def habits(request):
    return enabled(request, "personal").habits


@router.post("/me/habits", status_code=201)
def propose(body: NewHabit, ctx: Owner, request: Request):
    return habits(request).propose(
        ctx, HabitInput(**body.model_dump(exclude={"request_id"})), body.request_id
    )


@router.get("/me/habits")
def list_habits(ctx: Owner, request: Request):
    return {"items": habits(request).list(ctx)}


@router.get("/me/habits/{experiment_id}")
def get_habit(experiment_id: str, ctx: Owner, request: Request):
    return habits(request).get(ctx, experiment_id)


@router.post("/me/habits/{experiment_id}/decision")
def decide(experiment_id: str, body: Decision, ctx: Owner, request: Request):
    return habits(request).decide(
        ctx, experiment_id, body.decision, body.expected_revision, body.request_id
    )


@router.post("/me/habits/{experiment_id}/check-ins", status_code=201)
def check_in(experiment_id: str, body: CheckIn, ctx: Owner, request: Request):
    return habits(request).check_in(
        ctx,
        experiment_id,
        HabitReport(**body.model_dump(exclude={"expected_revision", "request_id"})),
        body.expected_revision,
        body.request_id,
    )


@router.post("/me/habits/{experiment_id}/state")
def transition(experiment_id: str, body: Transition, ctx: Owner, request: Request):
    return habits(request).transition(
        ctx, experiment_id, body.state, body.expected_revision, body.request_id
    )


# Rehearsals use the ordinary streamed turn API for replies, including stop/reconnect.
from assistant.mentor.rehearsal_models import RehearsalInput  # noqa: E402


class NewRehearsal(RehearsalInput):
    request_id: str = RequestId


class RehearsalReply(Strict):
    message: str = Field(min_length=1, max_length=20_000)
    expected_revision: int = Revision
    request_id: str = RequestId


class RehearsalRevision(Strict):
    expected_revision: int = Revision
    request_id: str = RequestId


class RehearsalState(RehearsalRevision):
    state: Literal["active", "paused", "ended"]


def rehearsals(request):
    return enabled(request, "personal").rehearsals


@router.post("/me/rehearsals", status_code=201)
def start_rehearsal(body: NewRehearsal, ctx: Owner, request: Request):
    return rehearsals(request).start(
        ctx, RehearsalInput(**body.model_dump(exclude={"request_id"})), body.request_id
    )


@router.get("/me/rehearsals")
def list_rehearsals(ctx: Owner, request: Request):
    return {"items": rehearsals(request).list(ctx)}


@router.get("/me/rehearsals/{rehearsal_id}")
def get_rehearsal(rehearsal_id: str, ctx: Owner, request: Request):
    return rehearsals(request).get(ctx, rehearsal_id)


@router.post("/me/rehearsals/{rehearsal_id}/replies", status_code=201)
async def reply_rehearsal(rehearsal_id: str, body: RehearsalReply, ctx: Owner, request: Request):
    return rehearsals(request).reply(
        ctx, rehearsal_id, body.message, body.expected_revision, body.request_id
    )


@router.post("/me/rehearsals/{rehearsal_id}/finish")
def finish_rehearsal(rehearsal_id: str, body: RehearsalRevision, ctx: Owner, request: Request):
    return rehearsals(request).finish(ctx, rehearsal_id, body.expected_revision, body.request_id)


@router.post("/me/rehearsals/{rehearsal_id}/state")
def state_rehearsal(rehearsal_id: str, body: RehearsalState, ctx: Owner, request: Request):
    return rehearsals(request).transition(
        ctx, rehearsal_id, body.state, body.expected_revision, body.request_id
    )


@router.post("/me/rehearsals/{rehearsal_id}/feedback")
def feedback_rehearsal(rehearsal_id: str, body: RehearsalRevision, ctx: Owner, request: Request):
    return rehearsals(request).request_debrief(
        ctx, rehearsal_id, body.expected_revision, body.request_id
    )


@router.post("/me/rehearsals/{rehearsal_id}/feedback/cancel")
def cancel_feedback_rehearsal(
    rehearsal_id: str, body: RehearsalRevision, ctx: Owner, request: Request
):
    return rehearsals(request).cancel_debrief(
        ctx, rehearsal_id, body.expected_revision, body.request_id
    )
