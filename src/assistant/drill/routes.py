"""Drill routes: where the current drill in a thread stands, and a way to end it."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.drill.service import DrillService
from assistant.identity.routes import Owner

router = APIRouter()


class EndDrill(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)


def drill(request: Request) -> DrillService:
    return request.app.state.services.drill


@router.get("/threads/{thread_id}/drill")
def get_drill(thread_id: str, ctx: Owner, request: Request) -> dict:
    return {"drill": drill(request).state(ctx, thread_id)}


@router.post("/threads/{thread_id}/drill/end")
def end_drill(thread_id: str, body: EndDrill, ctx: Owner, request: Request) -> dict:
    return {"drill": drill(request).end(ctx, thread_id)}
