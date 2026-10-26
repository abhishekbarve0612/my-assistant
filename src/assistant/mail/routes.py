"""Mail routes (V4 task J): status, Google sign-in and its callback, the label, the
suggestions, a scan now, and disconnect."""

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.mail.service import MailService

RequestId = Field(min_length=1, max_length=128)


class Connect(BaseModel):
    label: str | None = Field(default=None, max_length=100)
    request_id: str = RequestId


class Label(BaseModel):
    label: str = Field(min_length=1, max_length=100)


class Accept(BaseModel):
    workspace_id: str = Field(min_length=1, max_length=64)
    request_id: str = RequestId


class Disconnect(BaseModel):
    keep_todos: bool = True
    request_id: str = RequestId


class RequestOnly(BaseModel):
    request_id: str = RequestId


def mail(request: Request) -> MailService:
    return request.app.state.services.mail


router = APIRouter()


@router.get("/mail")
def status(ctx: Owner, request: Request) -> dict:
    return mail(request).status(ctx)


@router.post("/mail/connect")
def connect(body: Connect, ctx: Owner, request: Request) -> dict:
    return mail(request).start_connect(ctx, body.label)


@router.get("/mail/callback", response_class=HTMLResponse)
def callback(
    ctx: Owner,
    request: Request,
    state: str = "",
    code: str | None = None,
    error: str | None = None,
) -> str:
    """Google sends the browser here after sign-in. The state proves this owner asked."""
    if error or not code:
        raise DomainError("invalid", "Google did not grant mail access.")
    mail(request).finish_connect(ctx, state, code)
    mail(request).queue_scan(ctx, f"connect:{state[:16]}")
    return (
        "<!doctype html><title>Gmail connected</title>"
        "<p>Gmail is connected, for one label only. You can close this tab.</p>"
    )


@router.patch("/mail")
def set_label(body: Label, ctx: Owner, request: Request) -> dict:
    return mail(request).set_label(ctx, body.label)


@router.post("/mail/scan", status_code=202)
def scan(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    mail(request).queue_scan(ctx, body.request_id, retry=True)
    return mail(request).status(ctx)


@router.get("/mail/items")
def items(
    ctx: Owner, request: Request, state: Literal["suggested", "accepted", "dismissed"] = "suggested"
) -> list[dict]:
    return mail(request).items(ctx, state)


@router.post("/mail/items/{item_id}/accept")
def accept(item_id: str, body: Accept, ctx: Owner, request: Request) -> dict:
    return mail(request).accept(ctx, item_id, body.workspace_id, body.request_id)


@router.post("/mail/items/{item_id}/dismiss")
def dismiss(item_id: str, ctx: Owner, request: Request) -> dict:
    return mail(request).dismiss(ctx, item_id)


@router.delete("/mail")
def disconnect(body: Disconnect, ctx: Owner, request: Request) -> dict:
    return mail(request).disconnect(ctx, body.keep_todos, body.request_id)
