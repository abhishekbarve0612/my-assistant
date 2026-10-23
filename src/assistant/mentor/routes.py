"""Me: routine items and nudges, practices, suggestions, signals, and reflections."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from assistant.coaching.models import ActionDraft
from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.mentor.service import MentorService

RequestId = Field(min_length=1, max_length=128)
LocalDate = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfigureRoutine(Body):
    kind: Literal["eye_break", "stretch", "lunch", "wind_down", "custom"]
    enabled: bool
    schedule: dict = Field(default_factory=dict)
    request_id: str = RequestId


class EnableRoutine(Body):
    enabled: bool
    request_id: str = RequestId


class AddPractice(Body):
    goal_id: str
    title: str
    minutes: int
    smaller_version: str
    smaller_minutes: int
    request_id: str = RequestId


class Decide(Body):
    request_id: str = RequestId


class Suggest(Body):
    local_date: str | None = LocalDate
    request_id: str = RequestId


class Report(Body):
    kind: Literal["tired", "pain", "illness", "stop"]
    goal_id: str | None = None
    note: str | None = None
    request_id: str = RequestId


class OnboardingTurn(Body):
    message: str
    request_id: str = RequestId


class PersonalTodo(Body):
    title: str
    due_local: datetime | None = None
    request_id: str = RequestId


class Reflect(Body):
    message: str
    next_step: str | None = None
    request_id: str = RequestId


def mentor(request: Request) -> MentorService:
    return request.app.state.services.mentor


def _today(ctx, request: Request) -> str:
    timezone = request.app.state.services.settings.get(ctx)["timezone"]
    return request.app.state.clock.local_date(timezone).isoformat()


router = APIRouter()


@router.get("/me/space")
def get_personal_space(ctx: Owner, request: Request) -> dict:
    return {"space": request.app.state.services.workspaces.find_personal_space(ctx)}


@router.post("/me/space")
def personal_space(body: Decide, ctx: Owner, request: Request) -> dict:
    return request.app.state.services.workspaces.personal_space(ctx, body.request_id)


@router.post("/me/todos", status_code=201)
def personal_todo(body: PersonalTodo, ctx: Owner, request: Request) -> dict:
    services = request.app.state.services
    space = services.workspaces.personal_space(ctx, f"{body.request_id}:space")
    due = body.due_local
    if due is not None:
        if due.tzinfo is not None:
            raise DomainError("invalid", "Choose a local due time in your configured time zone.")
        due = due.replace(tzinfo=ZoneInfo(services.settings.get(ctx)["timezone"]))
    return services.coaching.create(
        ctx,
        space["workspace_id"],
        ActionDraft(
            kind="todo",
            goal_id=None,
            title=body.title,
            reason="",
            minutes=0,
            finish_condition="",
            smaller_version=None,
            origin_message_id=None,
            due_at=due,
        ),
        body.request_id,
    )


@router.get("/routine-items")
def list_routine(ctx: Owner, request: Request) -> dict:
    return {"items": [item.to_json() for item in mentor(request).routine(ctx)]}


@router.post("/routine-items")
def configure_routine(body: ConfigureRoutine, ctx: Owner, request: Request) -> dict:
    return (
        mentor(request)
        .configure(ctx, body.kind, body.enabled, body.schedule, body.request_id)
        .to_json()
    )


@router.get("/routine-items/nudges")
def routine_nudges(
    ctx: Owner,
    request: Request,
    date: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
) -> dict:
    local_date = date or _today(ctx, request)
    return {"local_date": local_date, "items": mentor(request).nudges(ctx, local_date)}


@router.patch("/routine-items/{item_id}")
def enable_routine(item_id: str, body: EnableRoutine, ctx: Owner, request: Request) -> dict:
    return mentor(request).set_enabled(ctx, item_id, body.enabled, body.request_id).to_json()


@router.get("/me/practices")
def list_practices(ctx: Owner, request: Request) -> dict:
    return {"items": mentor(request).practices(ctx)}


@router.post("/me/practices", status_code=201)
def add_practice(body: AddPractice, ctx: Owner, request: Request) -> dict:
    return mentor(request).add_practice(
        ctx,
        body.goal_id,
        body.title,
        body.minutes,
        body.smaller_version,
        body.smaller_minutes,
        body.request_id,
    )


@router.post("/me/practices/{practice_id}/{action}")
def set_practice(
    practice_id: str,
    action: Literal["pause", "resume"],
    body: Decide,
    ctx: Owner,
    request: Request,
) -> dict:
    service = mentor(request)
    change = service.pause_practice if action == "pause" else service.resume_practice
    return change(ctx, practice_id, body.request_id)


@router.post("/me/suggestions")
async def suggest(body: Suggest, ctx: Owner, request: Request) -> dict:
    # The choice is deterministic; a paid model only words new practice suggestions, once.
    local_date = body.local_date or _today(ctx, request)
    items = await run_in_threadpool(mentor(request).suggest, ctx, local_date)
    items = await request.app.state.services.suggestion_wording.reword(ctx, items)
    return {"local_date": local_date, "items": [item.to_json() for item in items]}


@router.post("/me/suggestions/{suggestion_id}/{decision}")
def decide_suggestion(
    suggestion_id: str,
    decision: Literal["accept", "skip", "done"],
    body: Decide,
    ctx: Owner,
    request: Request,
) -> dict:
    return mentor(request).decide(ctx, suggestion_id, decision, body.request_id)


@router.post("/me/signals", status_code=201)
def report(body: Report, ctx: Owner, request: Request) -> dict:
    return mentor(request).report(ctx, body.kind, body.goal_id, body.note, body.request_id)


@router.get("/reflections")
def list_reflections(ctx: Owner, request: Request) -> dict:
    return {"items": [r.to_json() for r in mentor(request).reflections(ctx)]}


@router.post("/reflections", status_code=201)
def reflect(body: Reflect, ctx: Owner, request: Request) -> dict:
    return mentor(request).reflect(ctx, body.message, body.request_id, body.next_step).to_json()


@router.get("/onboarding/turns")
def onboarding_history(ctx: Owner, request: Request) -> dict:
    return {"items": request.app.state.services.onboarding.history(ctx)}


@router.post("/onboarding/turns", status_code=201)
async def onboarding_turn(body: OnboardingTurn, ctx: Owner, request: Request) -> dict:
    return await request.app.state.services.onboarding.turn(ctx, body.message, body.request_id)
