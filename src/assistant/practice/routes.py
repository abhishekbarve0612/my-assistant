"""Project task routes: the catalogue (read-only, originals included), the codebase map,
drafted tasks, sessions and wishes."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.practice.service import PracticeService


class NewSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str
    task_id: str
    request_id: str = Field(min_length=1, max_length=200)


class NewWish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    closest_task_id: str | None = None


class NewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str
    module_id: str
    ask: str
    request_id: str = Field(min_length=1, max_length=200)


class WishState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["open", "done", "dropped"]


def practice(request: Request) -> PracticeService:
    return request.app.state.services.practice


router = APIRouter(prefix="/practice")


@router.get("/projects")
def projects(ctx: Owner, request: Request) -> dict:
    return {"items": practice(request).projects()}


@router.get("/projects/{project_id}")
def project(project_id: str, ctx: Owner, request: Request) -> dict:
    return practice(request).project(project_id)


@router.get("/projects/{project_id}/files")
def files(project_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": practice(request).files(project_id)}


@router.get("/projects/{project_id}/file")
def original_file(project_id: str, path: str, ctx: Owner, request: Request) -> dict:
    return practice(request).original_file(project_id, path)


@router.get("/projects/{project_id}/map")
def project_map(project_id: str, ctx: Owner, request: Request, module: str | None = None) -> dict:
    return practice(request).map(project_id, module)


@router.get("/modules/{module_id}")
def module(module_id: str, ctx: Owner, request: Request) -> dict:
    return practice(request).module(module_id)


@router.get("/tasks")
def tasks(
    ctx: Owner,
    request: Request,
    about: str = "",
    kind: str | None = None,
    project: str | None = None,
    limit: int = 50,
) -> dict:
    found = practice(request).find(
        ctx, about, kind=kind, project_id=project, limit=max(1, min(limit, 100))
    )
    return {"items": found}


@router.get("/sessions")
def sessions(ctx: Owner, request: Request, limit: int = 20) -> dict:
    return {"items": practice(request).list(ctx, limit), "active": practice(request).active(ctx)}


@router.post("/sessions", status_code=201)
def start(body: NewSession, ctx: Owner, request: Request) -> dict:
    return practice(request).start(ctx, body.workspace_id, body.task_id, body.request_id)


@router.get("/sessions/{session_id}")
def session(session_id: str, ctx: Owner, request: Request) -> dict:
    return practice(request).get(ctx, session_id)


@router.post("/sessions/{session_id}/end")
def end(session_id: str, ctx: Owner, request: Request) -> dict:
    return practice(request).end(ctx, session_id)


@router.get("/drafts")
def drafts(ctx: Owner, request: Request, limit: int = 20) -> dict:
    return {"items": practice(request).drafts(ctx, limit)}


@router.post("/drafts", status_code=201)
def draft(body: NewDraft, ctx: Owner, request: Request) -> dict:
    return practice(request).draft(
        ctx, body.workspace_id, body.module_id, body.ask, body.request_id
    )


@router.get("/drafts/{draft_id}")
def get_draft(draft_id: str, ctx: Owner, request: Request) -> dict:
    return practice(request).get_draft(ctx, draft_id)


@router.post("/drafts/{draft_id}/drop")
def drop_draft(draft_id: str, ctx: Owner, request: Request) -> dict:
    return practice(request).drop_draft(ctx, draft_id)


@router.get("/wishes")
def wishes(ctx: Owner, request: Request) -> dict:
    return {"items": practice(request).wishes(ctx)}


@router.post("/wishes", status_code=201)
def wish(body: NewWish, ctx: Owner, request: Request) -> dict:
    return practice(request).wish(ctx, body.text, body.closest_task_id)


@router.put("/wishes/{wish_id}")
def set_wish(wish_id: str, body: WishState, ctx: Owner, request: Request) -> dict:
    return practice(request).set_wish(ctx, wish_id, body.state)
