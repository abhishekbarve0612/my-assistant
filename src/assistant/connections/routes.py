"""Connections health (scope review item 15): what each outside service is doing, and a free
test for the ones that have one."""

from typing import Literal

from fastapi import APIRouter, Request

from assistant.connections.service import Connections, Ports
from assistant.identity.routes import Owner

router = APIRouter()


def connections(request: Request) -> Connections:
    state = request.app.state
    services = state.services
    return Connections(
        state.db,
        state.clock,
        Ports(
            settings=state.settings,
            speech=services.speech,
            calendar=services.calendar,
            mail=services.mail,
            telegram_bot=getattr(services, "telegram_bot", None),
            searxng=services.web_research.engines.get("searxng"),
        ),
    )


@router.get("/connections")
def list_connections(ctx: Owner, request: Request) -> dict:
    return connections(request).status(ctx)


@router.post("/connections/{key}/test")
async def test_connection(
    key: Literal["ollama", "speech", "calendar", "gmail", "telegram", "search"],
    ctx: Owner,
    request: Request,
) -> dict:
    return await connections(request).test(ctx, key)
