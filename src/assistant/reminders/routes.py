"""Reminder, catch-up, and reminder-settings routes. Bodies carry the request ID."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.identity.routes import Owner
from assistant.reminders.scheduler import ReminderScheduler

RequestId = Field(min_length=1, max_length=128)


class RequestOnly(BaseModel):
    request_id: str = RequestId


class Snooze(BaseModel):
    minutes: int = 15
    request_id: str = RequestId


class PatchSettings(BaseModel):
    quiet_start: str | None = None
    quiet_end: str | None = None
    max_action_reminders: int | None = None
    browser_notifications: bool | None = None
    morning_prompt: str | None = None
    weekly_checkin_day: int | None = None
    weekly_checkin_time: str | None = None
    commission_time: str | None = None
    evening_summary_time: str | None = None
    request_id: str = RequestId


def reminders(request: Request) -> ReminderScheduler:
    return request.app.state.services.reminders


def now(request: Request):
    return request.app.state.clock.now()


router = APIRouter()


@router.get("/reminders")
def list_reminders(ctx: Owner, request: Request, state: str | None = None) -> dict:
    return {"items": [r.to_json() for r in reminders(request).list(ctx, state)]}


@router.post("/reminders")
def plan_reminders(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    """Reconcile reminders now (the worker also does this every minute)."""
    return {"items": [r.to_json() for r in reminders(request).plan(ctx, now(request))]}


@router.get("/reminders/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return reminders(request).settings(ctx)


@router.patch("/reminders/settings")
def patch_settings(body: PatchSettings, ctx: Owner, request: Request) -> dict:
    # Sent fields are applied as given, so morning_prompt: null turns the prompt off.
    changes = body.model_dump(exclude_unset=True, exclude={"request_id"})
    return reminders(request).update_settings(ctx, changes, body.request_id)


@router.get("/reminders/catch-up")
def catch_up(ctx: Owner, request: Request) -> dict:
    return {"card": reminders(request).catch_up(ctx, now(request))}


@router.post("/reminders/catch-up/{card_id}/dismiss")
def dismiss(card_id: str, body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return reminders(request).dismiss_catch_up(ctx, card_id, body.request_id)


@router.post("/reminders/catch-up/{card_id}/items/{reminder_id}/dismiss")
def dismiss_item(
    card_id: str, reminder_id: str, body: RequestOnly, ctx: Owner, request: Request
) -> dict:
    return reminders(request).dismiss_catch_up_item(ctx, card_id, reminder_id, body.request_id)


@router.post("/reminders/{reminder_id}/snooze")
def snooze(reminder_id: str, body: Snooze, ctx: Owner, request: Request) -> dict:
    return reminders(request).snooze(ctx, reminder_id, body.minutes, body.request_id).to_json()


@router.post("/reminders/{reminder_id}/skip")
def skip(reminder_id: str, body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return reminders(request).skip(ctx, reminder_id, body.request_id).to_json()
