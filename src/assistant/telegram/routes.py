"""Telegram link routes: whether a chat is linked, a one-time code to link one, unlink."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.telegram.service import TelegramLinks

router = APIRouter()


class Unlink(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)


def links(request: Request) -> TelegramLinks:
    return request.app.state.services.telegram_links


@router.get("/telegram")
def telegram_status(ctx: Owner, request: Request) -> dict:
    configured = request.app.state.services.telegram_bot is not None
    return {"configured": configured, **links(request).status(ctx)}


@router.post("/telegram/link-code", status_code=201)
def telegram_link_code(ctx: Owner, request: Request) -> dict:
    if request.app.state.services.telegram_bot is None:
        raise DomainError(
            "conflict", "Telegram isn't set up: add ASSISTANT_TELEGRAM_BOT_TOKEN to .env."
        )
    return links(request).new_code(ctx)


@router.post("/telegram/unlink")
def telegram_unlink(body: Unlink, ctx: Owner, request: Request) -> dict:
    links(request).unlink(ctx.owner_id)
    return {"linked": False}
