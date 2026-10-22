"""Look-back routes: the schedule he chose, and the look-backs made so far."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from assistant.coaching.lookback import LookBacks
from assistant.identity.routes import Owner


class Every(BaseModel):
    model_config = ConfigDict(extra="forbid")
    every_days: Literal[0, 7, 14, 30]


class NewLookBack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: Literal[7, 14, 30] | None = None


def lookbacks(request: Request) -> LookBacks:
    return request.app.state.services.lookbacks


router = APIRouter()


@router.get("/lookbacks/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return lookbacks(request).settings(ctx)


@router.put("/lookbacks/settings")
def put_settings(body: Every, ctx: Owner, request: Request) -> dict:
    return lookbacks(request).set_every(ctx, body.every_days)


@router.get("/lookbacks")
def list_lookbacks(ctx: Owner, request: Request) -> dict:
    return {"items": lookbacks(request).list(ctx)}


@router.post("/lookbacks", status_code=201)
def create_lookback(body: NewLookBack, ctx: Owner, request: Request) -> dict:
    return lookbacks(request).create(ctx, body.days)
