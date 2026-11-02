"""Turn routes. A reply streams as server-sent events read from stored turn events."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from assistant.conversations.events import sse_frame
from assistant.conversations.service import ConversationService
from assistant.identity.routes import Owner
from assistant.workspaces.service import ThreadRole

RequestId = Field(min_length=1, max_length=128)


class StartTurn(BaseModel):
    text: str
    role: ThreadRole | None = None
    request_id: str = RequestId
    # Said aloud in live voice mode: the reply is spoken back, so it is written to be heard.
    spoken: bool = False
    # How long the owner spoke for this turn (live voice), for interview delivery notes.
    spoken_seconds: float | None = Field(default=None, ge=0, le=3600)
    rehearsal_expected_revision: int | None = Field(default=None, ge=1, strict=True)


class RecoverTurn(BaseModel):
    request_id: str = RequestId
    mode: Literal["retry", "continue"]


class StopTurn(BaseModel):
    request_id: str = RequestId


def conversations(request: Request) -> ConversationService:
    return request.app.state.services.conversations


router = APIRouter()


@router.get("/threads/{thread_id}/messages")
def list_messages(thread_id: str, ctx: Owner, request: Request) -> dict:
    return conversations(request).messages(ctx, thread_id)


# Async routes: turns start on, and are woken from, the server's event loop.
@router.post("/threads/{thread_id}/turns", status_code=201)
async def start_turn(thread_id: str, body: StartTurn, ctx: Owner, request: Request) -> dict:
    return conversations(request).start(
        ctx,
        thread_id,
        body.text,
        body.request_id,
        role=body.role,
        spoken=body.spoken,
        spoken_seconds=body.spoken_seconds if body.spoken else None,
        rehearsal_expected_revision=body.rehearsal_expected_revision,
    )


@router.get("/turns/{turn_id}")
async def get_turn(turn_id: str, ctx: Owner, request: Request) -> dict:
    return conversations(request).get_turn(ctx, turn_id)


@router.get("/turns/{turn_id}/events")
async def turn_events(
    turn_id: str, ctx: Owner, request: Request, after_seq: int = Query(0, ge=0)
) -> StreamingResponse:
    stream = conversations(request).events(ctx, turn_id, after_seq)

    async def frames():
        async for event in stream:
            yield sse_frame(event)

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/turns/{turn_id}/stop")
async def stop_turn(turn_id: str, body: StopTurn, ctx: Owner, request: Request) -> dict:
    return conversations(request).stop(ctx, turn_id, body.request_id)


@router.post("/turns/{turn_id}/recover", status_code=201)
async def recover_turn(turn_id: str, body: RecoverTurn, ctx: Owner, request: Request) -> dict:
    return conversations(request).recover(ctx, turn_id, body.request_id, body.mode)
