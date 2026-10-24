"""IDE link routes. Settings, pairing codes and watched folders need a signed-in session; the
editor's calls carry its key as a bearer header instead (never a cookie), and reach only the
links that editor made. Everything an editor can do, the web app can do too."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from assistant.conversations.events import sse_frame
from assistant.core.contracts import OwnerContext
from assistant.ide.watch import checked_root
from assistant.identity.routes import Owner, require_owner

RequestId = Field(min_length=1, max_length=128)
Target = Literal["workshop", "dsa", "interview", "thread"]


@dataclass(frozen=True)
class Actor:
    ctx: OwnerContext
    device_id: str | None  # None: the owner in the web app, who reaches every link


def actor(request: Request) -> Actor:
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        ctx, device_id = request.app.state.services.ide.authenticate(header)
        return Actor(ctx, device_id)
    return Actor(require_owner(request), None)


Editor = Annotated[Actor, Depends(actor)]


def services(request: Request):
    return request.app.state.services


class NewDevice(BaseModel):
    name: str = Field(default="My editor", max_length=100)


class Pair(BaseModel):
    code: str = Field(min_length=4, max_length=20)
    editor: str = Field(default="", max_length=60)


class SettingsBody(BaseModel):
    nudges: bool | None = None
    stuck_minutes: int | None = None
    hourly_cap: int | None = None
    excludes: list[str] | None = None
    keep_days: int | None = None


class NewLink(BaseModel):
    target_kind: Target
    target_id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=200)
    view: Literal["shared", "at_end"] | None = None
    excludes: list[str] | None = None
    request_id: str = RequestId


class NewWatch(NewLink):
    root_path: str = Field(min_length=1, max_length=1000)


class FileText(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    text: str = Field(max_length=400_000)


class Active(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    line: int | None = Field(default=None, ge=1)


class Problem(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    line: int = Field(default=0, ge=0)
    severity: str = Field(default="info", max_length=20)
    message: str = Field(default="", max_length=2000)


class Sync(BaseModel):
    files: list[FileText] = Field(default_factory=list, max_length=100)
    removed: list[str] = Field(default_factory=list, max_length=500)
    tree: list[str] | None = Field(default=None, max_length=2000)
    active: Active | None = None
    problems: list[Problem] | None = Field(default=None, max_length=200)


class Paste(BaseModel):
    path: str = Field(min_length=1, max_length=400)
    lines: int = Field(ge=1)


class Activity(BaseModel):
    signals: list[str] = Field(default_factory=list, max_length=5)
    edits: int = Field(default=0, ge=0)
    idle_seconds: int = Field(default=0, ge=0)
    path: str | None = Field(default=None, max_length=400)
    pastes: list[Paste] = Field(default_factory=list, max_length=20)


class Check(BaseModel):
    scope: Literal["step", "file", "class"] = "step"
    path: str | None = Field(default=None, max_length=400)
    symbol: str | None = Field(default=None, max_length=200)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    request_id: str = RequestId


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    path: str | None = Field(default=None, max_length=400)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    request_id: str = RequestId


class Answer(BaseModel):
    take: bool


router = APIRouter(prefix="/ide")


# Settings: editors, nudges, exclusions (signed in)


@router.get("/devices")
def devices(ctx: Owner, request: Request) -> list[dict]:
    return services(request).ide.devices(ctx)


@router.post("/devices", status_code=201)
def pair_code(body: NewDevice, ctx: Owner, request: Request) -> dict:
    return services(request).ide.pair_code(ctx, body.name)


@router.delete("/devices/{device_id}")
def unpair(device_id: str, ctx: Owner, request: Request) -> dict:
    return services(request).ide.revoke(ctx, device_id)


@router.post("/pair", status_code=201)
def pair(body: Pair, request: Request) -> dict:
    return services(request).ide.pair(body.code, body.editor)


@router.get("/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return services(request).ide.settings(ctx)


@router.put("/settings")
def put_settings(body: SettingsBody, ctx: Owner, request: Request) -> dict:
    return services(request).ide.update_settings(ctx, body.model_dump())


@router.post("/watch", status_code=201)
def watch(body: NewWatch, ctx: Owner, request: Request) -> dict:
    root = checked_root(body.root_path, request.app.state.settings.data_dir)
    return services(request).ide.link(
        ctx, body.request_id, target_kind=body.target_kind, target_id=body.target_id,
        label=body.label, mode="watch", root_path=str(root), view=body.view,
        excludes=body.excludes,
    )  # fmt: skip


@router.get("/links")
def links(ctx: Owner, request: Request, live: bool = False) -> list[dict]:
    return services(request).ide.links(ctx, live_only=live)


@router.get("/links/for/{kind}/{target_id}")
def link_for(kind: Target, target_id: str, ctx: Owner, request: Request) -> dict:
    return {"link": services(request).ide.for_target(ctx, kind, target_id)}


# The editor (or the web app)


@router.get("/targets")
def targets(who: Editor, request: Request) -> list[dict]:
    return services(request).ide.targets(who.ctx)


@router.post("/links", status_code=201)
def link(body: NewLink, who: Editor, request: Request) -> dict:
    return services(request).ide.link(
        who.ctx, body.request_id, target_kind=body.target_kind, target_id=body.target_id,
        label=body.label, device_id=who.device_id, view=body.view, excludes=body.excludes,
    )  # fmt: skip


@router.get("/links/{link_id}")
def get_link(link_id: str, who: Editor, request: Request) -> dict:
    return services(request).ide.get(who.ctx, link_id, who.device_id)


@router.get("/links/{link_id}/state")
def state(link_id: str, who: Editor, request: Request) -> dict:
    return services(request).ide_actions.state(who.ctx, link_id, who.device_id)


@router.post("/links/{link_id}/sync")
def sync(link_id: str, body: Sync, who: Editor, request: Request) -> dict:
    return services(request).ide.sync(
        who.ctx, link_id, device_id=who.device_id,
        files=[f.model_dump() for f in body.files], removed=body.removed, tree=body.tree,
        active=body.active.model_dump() if body.active else None,
        problems=[p.model_dump() for p in body.problems] if body.problems is not None else None,
    )  # fmt: skip


@router.post("/links/{link_id}/activity")
def activity(link_id: str, body: Activity, who: Editor, request: Request) -> dict:
    return services(request).ide_nudges.activity(
        who.ctx, link_id, device_id=who.device_id, signals=body.signals, edits=body.edits,
        idle_seconds=body.idle_seconds, path=body.path,
        pastes=[p.model_dump() for p in body.pastes],
    )  # fmt: skip


@router.post("/links/{link_id}/checks", status_code=201)
async def check(link_id: str, body: Check, who: Editor, request: Request) -> dict:
    return await services(request).ide_actions.check(
        who.ctx, link_id, body.request_id, device_id=who.device_id, scope=body.scope,
        path=body.path, symbol=body.symbol, start_line=body.start_line, end_line=body.end_line,
    )  # fmt: skip


@router.post("/links/{link_id}/messages", status_code=201)
async def ask(link_id: str, body: Ask, who: Editor, request: Request) -> dict:
    return services(request).ide_actions.ask(
        who.ctx, link_id, body.text, body.request_id, device_id=who.device_id, path=body.path,
        start_line=body.start_line, end_line=body.end_line,
    )  # fmt: skip


@router.get("/links/{link_id}/messages")
def messages(link_id: str, who: Editor, request: Request) -> dict:
    return services(request).ide_actions.messages(who.ctx, link_id, who.device_id)


@router.get("/links/{link_id}/turns/{turn_id}/events")
async def turn_events(
    link_id: str, turn_id: str, who: Editor, request: Request, after_seq: int = Query(0, ge=0)
) -> StreamingResponse:
    stream = services(request).ide_actions.turn_events(
        who.ctx, link_id, turn_id, after_seq, who.device_id
    )

    async def frames():
        async for event in stream:
            yield sse_frame(event)

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/links/{link_id}/offers/{offer_id}")
def answer_offer(link_id: str, offer_id: str, body: Answer, who: Editor, request: Request):
    return services(request).ide_nudges.answer(who.ctx, link_id, offer_id, body.take, who.device_id)


@router.post("/links/{link_id}/nudges", status_code=201)
def ask_nudge(link_id: str, who: Editor, request: Request) -> dict:
    return services(request).ide_nudges.ask(who.ctx, link_id, who.device_id)


@router.get("/links/{link_id}/files")
def files(link_id: str, who: Editor, request: Request) -> dict:
    ide = services(request).ide
    ide.get(who.ctx, link_id, who.device_id)
    with ide.db.read() as conn:
        return {"files": ide.tree(conn, link_id)}


@router.get("/links/{link_id}/file")
def file(link_id: str, who: Editor, request: Request, path: str = Query(max_length=400)) -> dict:
    ide = services(request).ide
    ide.get(who.ctx, link_id, who.device_id)
    with ide.db.read() as conn:
        found = ide.text(conn, link_id, path)
    if found is None:
        return {"found": False, "path": path}
    return {"found": True, "path": path, "text": found[0], "revision": found[1]}


# Declared last: the generic path would otherwise catch /checks, /messages and the rest.
@router.post("/links/{link_id}/{action}")
def change(
    link_id: str, action: Literal["pause", "resume", "end"], who: Editor, request: Request
) -> dict:
    state_ = {"pause": "paused", "resume": "linked", "end": "ended"}[action]
    return services(request).ide.set_state(who.ctx, link_id, state_, who.device_id)
