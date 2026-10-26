"""Daily debrief routes: today's debrief, past ones, the feedback log, taps and settings."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from assistant.debrief.service import Debriefs
from assistant.identity.routes import Owner


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    write_after: str | None = None
    tone: Literal["gentle", "direct", "blunt"] | None = None
    max_tasks: int | None = None
    telegram: bool | None = None


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["not_right", "not_now", "too_much", "too_soft", "too_harsh"]
    # The line (a went-well id or finding key) or task key the tap is about.
    target: str | None = None


def debriefs(request: Request) -> Debriefs:
    return request.app.state.services.debriefs


router = APIRouter()


@router.get("/debriefs/today")
def today(ctx: Owner, request: Request) -> dict:
    return {"debrief": debriefs(request).today(ctx)}


@router.get("/debriefs")
def history(ctx: Owner, request: Request, limit: int = 30, before: str | None = None) -> dict:
    return debriefs(request).history_page(ctx, limit, before)


@router.get("/debriefs/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return debriefs(request).settings(ctx)


@router.put("/debriefs/settings")
def put_settings(body: Settings, ctx: Owner, request: Request) -> dict:
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    return debriefs(request).update_settings(ctx, changes)


@router.post("/debriefs/run", status_code=202)
def run_now(ctx: Owner, request: Request) -> dict:
    return debriefs(request).run_now(ctx)


@router.get("/debriefs/day/{local_date}")
def for_date(local_date: str, ctx: Owner, request: Request) -> dict:
    return {"items": debriefs(request).for_date(ctx, local_date)}


@router.get("/debriefs/{debrief_id}")
def get_debrief(debrief_id: str, ctx: Owner, request: Request) -> dict:
    return debriefs(request).get(ctx, debrief_id)


@router.post("/debriefs/{debrief_id}/dismiss")
def dismiss(debrief_id: str, ctx: Owner, request: Request) -> dict:
    return debriefs(request).dismiss(ctx, debrief_id)


@router.post("/debriefs/{debrief_id}/feedback")
def feedback(debrief_id: str, body: Feedback, ctx: Owner, request: Request) -> dict:
    return debriefs(request).feedback(ctx, debrief_id, body.kind, body.target)


@router.get("/evidence")
def evidence(
    ctx: Owner,
    request: Request,
    days: int = 21,
    topic: str | None = None,
    polarity: Literal["mistake", "strength"] | None = None,
) -> dict:
    return {"items": debriefs(request).evidence(ctx, days, topic, polarity)}


@router.get("/evidence/{kind}/{record_id}")
def exact_evidence(kind: str, record_id: str, ctx: Owner, request: Request) -> dict:
    return debriefs(request).resolve_evidence(ctx, kind, record_id)
