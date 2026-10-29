"""Today's session routes: the day's planned sitting, moving through its parts, closing it."""

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.coaching.session import MAX_MINUTES, MIN_MINUTES, DailySessions
from assistant.identity.routes import Owner


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done: int = Field(ge=0, le=20)


class Close(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=1000)


def sessions(request: Request) -> DailySessions:
    return request.app.state.services.daily_sessions


router = APIRouter()


@router.get("/today/session")
def today(
    ctx: Owner,
    request: Request,
    workspace_id: str | None = None,
    minutes: int | None = Query(default=None, ge=MIN_MINUTES, le=MAX_MINUTES),
) -> dict:
    return sessions(request).today(ctx, workspace_id, minutes)


@router.post("/today/session/{session_id}/start")
def start(session_id: str, ctx: Owner, request: Request) -> dict:
    return sessions(request).start(ctx, session_id)


@router.post("/today/session/{session_id}/step")
def step(session_id: str, body: Step, ctx: Owner, request: Request) -> dict:
    return sessions(request).step(ctx, session_id, body.done)


@router.post("/today/session/{session_id}/close")
def close(session_id: str, body: Close, ctx: Owner, request: Request) -> dict:
    return sessions(request).close(ctx, session_id, body.note)
