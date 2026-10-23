"""Workspace, thread, and settings routes. Request bodies carry the request ID."""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

from assistant.identity.routes import Owner
from assistant.workspaces.service import (
    MAX_NAME,
    Detail,
    Directness,
    Initiative,
    Language,
    SettingsService,
    ThreadRole,
    Voice,
    WorkspaceService,
)

RequestId = Field(min_length=1, max_length=128)


class CreateWorkspace(BaseModel):
    title: str
    request_id: str = RequestId


class CreateThread(BaseModel):
    title: str
    # Study (tutor and coach in one) is the everyday role in a learning workspace.
    role: ThreadRole = "study"
    request_id: str = RequestId


class PatchSettings(BaseModel):
    directness: Directness | None = None
    initiative: Initiative | None = None
    detail: Detail | None = None
    language: Language | None = None
    voice: Voice | None = None
    timezone: str | None = None
    # What the assistant calls the owner; "" clears it.
    name: str | None = Field(default=None, max_length=MAX_NAME)
    request_id: str = RequestId

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f"unknown timezone: {value}") from exc
        return value


def workspaces(request: Request) -> WorkspaceService:
    return request.app.state.services.workspaces


def settings_service(request: Request) -> SettingsService:
    return request.app.state.services.settings


router = APIRouter()


@router.get("/workspaces")
def list_workspaces(ctx: Owner, request: Request) -> dict:
    return {"items": workspaces(request).list(ctx)}


@router.post("/workspaces", status_code=201)
def create_workspace(body: CreateWorkspace, ctx: Owner, request: Request) -> dict:
    return workspaces(request).create(ctx, body.title, body.request_id)


@router.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return workspaces(request).get(ctx, workspace_id)


@router.get("/workspaces/{workspace_id}/threads")
def list_threads(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": workspaces(request).list_threads(ctx, workspace_id)}


@router.post("/workspaces/{workspace_id}/threads", status_code=201)
def create_thread(workspace_id: str, body: CreateThread, ctx: Owner, request: Request) -> dict:
    return workspaces(request).create_thread(
        ctx, workspace_id, body.title, body.role, body.request_id
    )


@router.get("/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return settings_service(request).get(ctx)


@router.patch("/settings")
def patch_settings(body: PatchSettings, ctx: Owner, request: Request) -> dict:
    changes = body.model_dump(exclude_none=True, exclude={"request_id"})
    return settings_service(request).update(ctx, changes, body.request_id)
