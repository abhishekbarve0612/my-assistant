"""Calendar connection routes: status, Google sign-in, its callback, and disconnect."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from assistant.calendar.port import CalendarSync
from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner

RequestId = Field(min_length=1, max_length=128)


class RequestOnly(BaseModel):
    request_id: str = RequestId


def calendar(request: Request) -> CalendarSync:
    return request.app.state.services.calendar


router = APIRouter()


@router.get("/calendar")
def status(ctx: Owner, request: Request) -> dict:
    return calendar(request).status(ctx)


@router.post("/calendar/connect")
def connect(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return calendar(request).start_connect(ctx, body.request_id)


@router.get("/calendar/callback", response_class=HTMLResponse)
def callback(
    ctx: Owner,
    request: Request,
    state: str = "",
    code: str | None = None,
    error: str | None = None,
) -> str:
    """Google sends the browser here after sign-in. The state proves this owner asked."""
    if error or not code:
        raise DomainError("invalid", "Google did not grant calendar access.")
    calendar(request).finish_connect(ctx, state, code)
    return (
        "<!doctype html><title>Calendar connected</title>"
        "<p>Your Assistant calendar is connected. You can close this tab.</p>"
    )


@router.delete("/calendar")
def disconnect(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return calendar(request).disconnect(ctx, body.request_id)
