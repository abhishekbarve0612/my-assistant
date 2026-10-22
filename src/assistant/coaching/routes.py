"""Goal, action, daily-plan, and weekly check-in routes. Bodies carry the request ID."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.coaching.daily import DailyPlanner
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.coaching.weekly import WeeklyCheckIns
from assistant.identity.routes import Owner

RequestId = Field(min_length=1, max_length=128)


class CreateGoal(BaseModel):
    title: str
    personal: bool = False
    request_id: str = RequestId


class GoalTransition(BaseModel):
    state: str
    expected_revision: str
    request_id: str = RequestId


class Ref(BaseModel):
    kind: str
    id: str


class CreateAction(BaseModel):
    kind: Literal["suggestion", "commitment", "open_question", "todo"]
    goal_id: str | None = None
    title: str
    reason: str = ""
    minutes: int = 0
    finish_condition: str = ""
    smaller_version: str | None = None
    smaller_minutes: int | None = None
    due_at: datetime | None = None
    refs: list[Ref] = Field(default_factory=list)
    request_id: str = RequestId

    def draft(self) -> ActionDraft:
        return ActionDraft(
            kind=self.kind,
            goal_id=self.goal_id,
            title=self.title,
            reason=self.reason,
            minutes=self.minutes,
            finish_condition=self.finish_condition,
            smaller_version=self.smaller_version,
            origin_message_id=None,
            due_at=self.due_at,
            smaller_minutes=self.smaller_minutes,
            refs=[ref.model_dump() for ref in self.refs],
        )


class Corrections(BaseModel):
    title: str | None = None
    minutes: int | None = None
    finish_condition: str | None = None


class ActionTransition(BaseModel):
    state: str
    expected_revision: str
    deferred_until: str | None = None
    changes: Corrections | None = None
    request_id: str = RequestId


class Shrink(BaseModel):
    expected_revision: str
    request_id: str = RequestId


class Reschedule(BaseModel):
    due_at: datetime | None
    expected_revision: str
    request_id: str = RequestId


class SavePlan(BaseModel):
    local_date: str | None = None
    available_minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    expected_revision: str | None = None
    request_id: str = RequestId


class RequestOnly(BaseModel):
    request_id: str = RequestId


def coaching(request: Request) -> CoachingService:
    return request.app.state.services.coaching


def planner(request: Request) -> DailyPlanner:
    return request.app.state.services.daily_plans


def checkins(request: Request) -> WeeklyCheckIns:
    return request.app.state.services.weekly_checkins


router = APIRouter()


@router.get("/workspaces/{workspace_id}/goals")
def list_goals(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": coaching(request).list_goals(ctx, workspace_id)}


@router.post("/workspaces/{workspace_id}/goals", status_code=201)
def create_goal(workspace_id: str, body: CreateGoal, ctx: Owner, request: Request) -> dict:
    return coaching(request).create_goal(
        ctx, workspace_id, body.title, body.personal, body.request_id
    )


@router.post("/goals/{goal_id}/transitions")
def transition_goal(goal_id: str, body: GoalTransition, ctx: Owner, request: Request) -> dict:
    return coaching(request).transition_goal(
        ctx, goal_id, body.state, body.expected_revision, body.request_id
    )


@router.get("/actions")
def list_all_actions(ctx: Owner, request: Request, state: str | None = None) -> dict:
    return {"items": coaching(request).list_actions(ctx, None, state)}


@router.get("/workspaces/{workspace_id}/actions")
def list_actions(workspace_id: str, ctx: Owner, request: Request, state: str | None = None) -> dict:
    return {"items": coaching(request).list_actions(ctx, workspace_id, state)}


@router.post("/workspaces/{workspace_id}/actions", status_code=201)
def create_action(workspace_id: str, body: CreateAction, ctx: Owner, request: Request) -> dict:
    return coaching(request).create(ctx, workspace_id, body.draft(), body.request_id)


@router.post("/actions/{action_id}/transitions")
def transition_action(action_id: str, body: ActionTransition, ctx: Owner, request: Request) -> dict:
    changes = body.changes.model_dump(exclude_none=True) if body.changes else None
    return coaching(request).transition(
        ctx,
        action_id,
        body.state,
        body.expected_revision,
        body.request_id,
        deferred_until=body.deferred_until,
        changes=changes,
    )


@router.post("/actions/{action_id}/shrink")
def shrink_action(action_id: str, body: Shrink, ctx: Owner, request: Request) -> dict:
    return coaching(request).shrink(ctx, action_id, body.expected_revision, body.request_id)


@router.post("/actions/{action_id}/reschedule")
def reschedule_action(action_id: str, body: Reschedule, ctx: Owner, request: Request) -> dict:
    return coaching(request).reschedule(
        ctx, action_id, body.due_at, body.expected_revision, body.request_id
    )


@router.post("/workspaces/{workspace_id}/daily-plans", status_code=201)
def save_plan(workspace_id: str, body: SavePlan, ctx: Owner, request: Request) -> dict:
    if body.local_date is None and body.available_minutes is None:
        return planner(request).open_today(ctx, workspace_id).to_json()
    local_date = (
        body.local_date
        or request.app.state.clock.local_date(
            request.app.state.services.settings.get(ctx)["timezone"]
        ).isoformat()
    )
    return (
        planner(request)
        .save(
            ctx,
            workspace_id,
            local_date,
            body.available_minutes,
            [],
            body.expected_revision,
            body.request_id,
        )
        .to_json()
    )


@router.get("/workspaces/{workspace_id}/daily-plans/{local_date}")
def get_plan(workspace_id: str, local_date: str, ctx: Owner, request: Request) -> dict:
    return planner(request).get(ctx, workspace_id, local_date).to_json()


@router.post("/weekly-checkins", status_code=201)
def create_checkin(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return checkins(request).create(ctx, body.request_id)


@router.get("/weekly-checkins/{checkin_id}")
def get_checkin(checkin_id: str, ctx: Owner, request: Request) -> dict:
    return checkins(request).get(ctx, checkin_id)


@router.post("/weekly-checkins/{checkin_id}/proposals/{proposal_id}/accept")
def accept_proposal(
    checkin_id: str, proposal_id: str, body: RequestOnly, ctx: Owner, request: Request
) -> dict:
    return checkins(request).accept_proposal(ctx, checkin_id, proposal_id, body.request_id)


@router.post("/weekly-checkins/{checkin_id}/proposals/{proposal_id}/decline")
def decline_proposal(
    checkin_id: str, proposal_id: str, body: RequestOnly, ctx: Owner, request: Request
) -> dict:
    return checkins(request).decline_proposal(ctx, checkin_id, proposal_id, body.request_id)
