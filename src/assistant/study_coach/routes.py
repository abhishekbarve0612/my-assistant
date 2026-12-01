"""Authenticated study-coach API."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.sources.models import MAX_DOCUMENT_BYTES
from assistant.study_coach.delivery import StudyCoachDeliveries
from assistant.study_coach.email import StudyEmailService
from assistant.study_coach.practice_lists import file_kind, parse_practice_list, practices_from_link
from assistant.study_coach.service import StudyCoachService

RequestId = Field(min_length=1, max_length=128)


def study_coach(request: Request) -> StudyCoachService:
    return request.app.state.services.study_coach


def study_email(request: Request) -> StudyEmailService:
    return request.app.state.services.study_email


def study_deliveries(request: Request) -> StudyCoachDeliveries:
    return request.app.state.services.study_deliveries


router = APIRouter(prefix="/study-coach")


def redact_callback_query(record: logging.LogRecord) -> bool:
    args = record.args
    if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
        path = args[2].split("?", 1)[0]
        if path == "/api/v1/study-coach/email/callback":
            record.args = (*args[:2], path, *args[3:])
    return True


class RecoveryKey(BaseModel):
    recovery_key: str = Field(min_length=20, max_length=128)


class Mutation(BaseModel):
    request_id: str = RequestId


class StartCoaching(Mutation):
    track_id: str | None = None
    proposal_id: str | None = None


class SendStudyNote(Mutation):
    track_id: str | None = Field(default=None, max_length=64)
    discussion_id: str | None = Field(default=None, max_length=64)


class Subscription(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=160)
    expires_on: str | None = None
    url: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=1000)
    request_id: str = RequestId


class SubscriptionPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    provider: str | None = Field(default=None, max_length=120)
    subject: str | None = Field(default=None, max_length=160)
    expires_on: str | None = None
    url: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=1000)
    request_id: str = RequestId


class Track(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    goal: str = Field(min_length=1, max_length=1000)
    target_date: str | None = None
    workspace_id: str | None = None
    pace: Literal["sustainable", "balanced", "intensive"] = "balanced"
    tone: Literal["warm", "direct"] = "warm"
    study_preferences: str | None = Field(default=None, max_length=1000)
    weekly_minutes: int | None = Field(default=None, ge=1, le=4200)
    subscription_ids: list[str] = Field(default_factory=list, max_length=20)
    request_id: str = RequestId


class TrackPatch(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    goal: str | None = Field(default=None, max_length=1000)
    target_date: str | None = None
    workspace_id: str | None = None
    pace: Literal["sustainable", "balanced", "intensive"] | None = None
    tone: Literal["warm", "direct"] | None = None
    study_preferences: str | None = Field(default=None, max_length=1000)
    weekly_minutes: int | None = Field(default=None, ge=1, le=4200)
    subscription_ids: list[str] | None = Field(default=None, max_length=20)
    status: Literal["active", "paused", "completed"] | None = None
    request_id: str = RequestId


class Milestone(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    finish_condition: str = Field(min_length=1, max_length=500)
    smaller_version: str | None = Field(default=None, max_length=300)
    minutes: int = Field(ge=1, le=4200)
    target_date: str | None = None
    source_id: str | None = None
    quote: str | None = Field(default=None, max_length=500)
    request_id: str = RequestId


class MilestoneReview(BaseModel):
    state: Literal["accepted", "dismissed"]
    title: str | None = Field(default=None, max_length=200)
    finish_condition: str | None = Field(default=None, max_length=500)
    smaller_version: str | None = Field(default=None, max_length=300)
    minutes: int | None = Field(default=None, ge=1, le=4200)
    target_date: str | None = None
    request_id: str = RequestId


class RecoveryPreferences(BaseModel):
    enabled: bool = False
    allowed: list[str] = Field(default_factory=list, max_length=10)
    excluded: list[str] = Field(default_factory=list, max_length=20)


class StudySettings(BaseModel):
    enabled: bool | None = None
    morning_time: str | None = None
    evening_time: str | None = None
    channels: dict[str, bool] | None = None
    availability: dict[str, int] | None = None
    recovery: RecoveryPreferences | None = None


class StudySettingsUpdate(StudySettings):
    request_id: str = RequestId


class CheckIn(BaseModel):
    local_date: str
    track_id: str
    milestone_id: str | None = None
    state: Literal["completed", "partial", "too_much", "blocked", "not_today"]
    note: str | None = Field(default=None, max_length=1000)
    adjustment: Literal["shrink", "defer", "replace", "pause", "drop"] | None = None
    request_id: str = RequestId


class Discuss(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    track_id: str | None = None
    discussion_id: str | None = Field(default=None, max_length=64)
    request_id: str = RequestId


@router.get("/email")
def email_status(ctx: Owner, request: Request) -> dict:
    return study_email(request).status(ctx)


@router.post("/email/connect")
def connect_email(body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_email(request).start_connect(ctx, body.request_id)


@router.get("/email/callback", response_class=HTMLResponse)
def email_callback(
    ctx: Owner,
    request: Request,
    state: str = "",
    code: str | None = None,
    error: str | None = None,
) -> str:
    if error or not code:
        raise DomainError("invalid", "Google did not grant Study Coach Gmail access.")
    study_email(request).finish_connect(ctx, state, code)
    return (
        "<!doctype html><title>Study Coach Gmail connected</title>"
        "<p>Study notes and replies are connected to your verified Gmail account. "
        "You can close this tab.</p>"
    )


@router.delete("/email")
def disconnect_email(body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_email(request).disconnect(ctx, body.request_id)


@router.get("/deliveries")
def delivery_status(ctx: Owner, request: Request) -> list[dict]:
    return study_deliveries(request).recent(ctx)


@router.post("/deliveries/send-now")
async def send_now(body: SendStudyNote, ctx: Owner, request: Request) -> dict:
    return await study_deliveries(request).prepare_and_send_now(
        ctx, body.track_id, body.request_id, discussion_id=body.discussion_id,
    )


@router.post("/deliveries/{delivery_id}/retry")
def retry_delivery(delivery_id: str, body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_deliveries(request).retry(ctx, delivery_id, body.request_id)


@router.get("")
def get_status(ctx: Owner, request: Request) -> dict:
    return study_coach(request).status(ctx)


@router.post("/vault", status_code=201)
def setup(body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_coach(request).setup(ctx, body.request_id)


@router.post("/vault/confirm-recovery")
def confirm_recovery(body: RecoveryKey, ctx: Owner, request: Request) -> dict:
    return study_coach(request).confirm_recovery(ctx, body.recovery_key)


@router.post("/vault/unlock")
def unlock(body: RecoveryKey, ctx: Owner, request: Request) -> dict:
    return study_coach(request).unlock(ctx, body.recovery_key)


@router.post("/vault/rotate-recovery")
def rotate_recovery(body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_coach(request).rotate_recovery(ctx, body.request_id)


@router.delete("/vault")
def destroy(body: Mutation, ctx: Owner, request: Request) -> dict:
    study_email(request).disconnect(ctx, body.request_id)
    return study_coach(request).destroy(ctx, body.request_id)


@router.get("/data")
def get_data(ctx: Owner, request: Request) -> dict:
    return study_coach(request).data(ctx)


@router.get("/discussion")
def get_discussion(ctx: Owner, request: Request) -> list[dict]:
    return study_coach(request).discussion(ctx)


@router.post("/discussion/new")
def new_discussion(body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_coach(request).new_discussion(ctx, body.request_id)


@router.post("/discuss")
async def discuss(body: Discuss, ctx: Owner, request: Request) -> dict:
    scope = (
        {"expected_discussion": body.discussion_id}
        if "discussion_id" in body.model_fields_set else {}
    )
    return await request.app.state.services.study_coach_chat.respond(
        ctx, body.text, body.request_id, body.track_id,
        auto_select_track="track_id" not in body.model_fields_set,
        **scope,
    )


@router.post("/start-coaching")
def start_coaching(body: StartCoaching, ctx: Owner, request: Request) -> dict:
    return study_coach(request).start_coaching(
        ctx,
        track_id=body.track_id,
        proposal_id=body.proposal_id,
        request_id=body.request_id,
    )


@router.post("/practice-lists", status_code=201)
async def add_practice_list(
    ctx: Owner,
    request: Request,
    request_id: Annotated[str, Form(min_length=1, max_length=128)],
    track_id: Annotated[str | None, Form(max_length=64)] = None,
    discussion_id: Annotated[str | None, Form(max_length=64)] = None,
    title: Annotated[str | None, Form(max_length=200)] = None,
    url: Annotated[str | None, Form(max_length=2000)] = None,
    text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> dict:
    if sum(value is not None for value in (url, text, file)) != 1:
        raise DomainError("invalid", "Choose one file, public link, or pasted list.")
    coach = study_coach(request)
    if track_id is not None:
        coach.track(ctx, track_id)
    elif coach.data(ctx).get("discussion_id") != discussion_id:
        raise DomainError("conflict", "The discussion changed. Add the list again here.")
    if url is not None:
        inferred, url, problems = await practices_from_link(url)
    elif file is not None:
        inferred = (file.filename or "Practice list")[:200]
        problems = await run_in_threadpool(
            parse_practice_list, file_kind(file.filename or ""),
            await file.read(MAX_DOCUMENT_BYTES + 1),
        )
    else:
        inferred = "Pasted practice list"
        problems = await run_in_threadpool(parse_practice_list, "text", (text or "").encode())
    return coach.add_practice_list(
        ctx, track_id=track_id, discussion_id=discussion_id, title=title or inferred, url=url,
        problems=problems, request_id=request_id,
    )


@router.delete("/practice-lists/{list_id}")
def delete_practice_list(list_id: str, body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_coach(request).delete_practice_list(ctx, list_id, body.request_id)


@router.get("/today")
def get_today(ctx: Owner, request: Request) -> dict:
    return study_coach(request).today(ctx)


@router.get("/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return study_coach(request).settings(ctx)


@router.patch("/settings")
def update_settings(body: StudySettingsUpdate, ctx: Owner, request: Request) -> dict:
    values = body.model_dump(exclude_unset=True, exclude={"request_id"})
    return study_coach(request).settings(ctx, values)


@router.post("/subscriptions", status_code=201)
def create_subscription(body: Subscription, ctx: Owner, request: Request) -> dict:
    return study_coach(request).create_subscription(
        ctx, body.model_dump(exclude={"request_id"}), body.request_id
    )


@router.delete("/subscriptions/{subscription_id}")
def delete_subscription(subscription_id: str, body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_coach(request).delete_subscription(ctx, subscription_id, body.request_id)


@router.patch("/subscriptions/{subscription_id}")
def update_subscription(
    subscription_id: str, body: SubscriptionPatch, ctx: Owner, request: Request
) -> dict:
    values = body.model_dump(exclude_unset=True, exclude={"request_id"})
    return study_coach(request).update_subscription(ctx, subscription_id, values, body.request_id)


@router.post("/tracks", status_code=201)
def create_track(body: Track, ctx: Owner, request: Request) -> dict:
    return study_coach(request).create_track(
        ctx, body.model_dump(exclude={"request_id"}), body.request_id
    )


@router.patch("/tracks/{track_id}")
def update_track(track_id: str, body: TrackPatch, ctx: Owner, request: Request) -> dict:
    values = body.model_dump(exclude_unset=True, exclude={"request_id"})
    return study_coach(request).update_track(ctx, track_id, values, body.request_id)


@router.delete("/tracks/{track_id}")
def delete_track(track_id: str, body: Mutation, ctx: Owner, request: Request) -> dict:
    return study_coach(request).delete_track(ctx, track_id, body.request_id)


@router.delete("/tracks/{track_id}/sources/{source_id}")
def delete_source(
    track_id: str, source_id: str, body: Mutation, ctx: Owner, request: Request
) -> dict:
    return study_coach(request).delete_source(ctx, track_id, source_id, body.request_id)


@router.post("/tracks/{track_id}/sources/{source_id}/extract", status_code=202)
def extract_milestones(
    track_id: str, source_id: str, body: Mutation, ctx: Owner, request: Request
) -> dict:
    job = study_coach(request).queue_milestone_extraction(ctx, track_id, source_id, body.request_id)
    return job.to_json()


@router.post("/tracks/{track_id}/milestones", status_code=201)
def propose_milestone(track_id: str, body: Milestone, ctx: Owner, request: Request) -> dict:
    return study_coach(request).propose_milestone(
        ctx, track_id, body.model_dump(exclude={"request_id"}), body.request_id
    )


@router.patch("/milestones/{milestone_id}")
def review_milestone(
    milestone_id: str, body: MilestoneReview, ctx: Owner, request: Request
) -> dict:
    values = body.model_dump(exclude_unset=True, exclude={"request_id"})
    return study_coach(request).review_milestone(ctx, milestone_id, values, body.request_id)


@router.post("/checkins", status_code=201)
def checkin(body: CheckIn, ctx: Owner, request: Request) -> dict:
    return study_coach(request).checkin(
        ctx, body.model_dump(exclude={"request_id"}), body.request_id
    )
