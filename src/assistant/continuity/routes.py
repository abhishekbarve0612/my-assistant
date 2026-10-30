"""Bookmarks, About me, memory controls, and closing the study session."""

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.continuity.memory import MemoryService
from assistant.continuity.profile import ProfileService
from assistant.continuity.service import Bookmark, ContinuityService
from assistant.identity.routes import Owner

RequestId = Field(min_length=1, max_length=128)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PutBookmark(Body):
    resolved: list[str] = Field(default_factory=list)
    difficulty: str | None = None
    next_step: str
    refs: list[dict] = Field(default_factory=list)
    expected_revision: str | None
    request_id: str = RequestId


class PutProfile(Body):
    changes: dict[str, Any]
    expected_revision: str
    complete_onboarding: bool = False
    request_id: str = RequestId


class AcceptProposal(Body):
    expected_revision: str
    value: Any = None
    request_id: str = RequestId


class Decide(Body):
    request_id: str = RequestId


class EditMemory(Body):
    text: str
    expected_revision: str
    request_id: str = RequestId


class AcceptMemory(Body):
    # A correction, when the owner rewords the proposal before accepting it.
    text: str | None = None
    request_id: str = RequestId


class PatchMemorySettings(Body):
    memory_enabled: bool | None = None
    personal_in_learning: bool | None = None
    request_id: str = RequestId


def continuity(request: Request) -> ContinuityService:
    return request.app.state.services.continuity


def profiles(request: Request) -> ProfileService:
    return request.app.state.services.profiles


def memory(request: Request) -> MemoryService:
    return request.app.state.services.memory


router = APIRouter()


@router.get("/workspaces/{workspace_id}/bookmark")
def get_bookmark(workspace_id: str, ctx: Owner, request: Request) -> dict:
    bookmark = continuity(request).resume(ctx, workspace_id)
    return {"bookmark": bookmark.to_json() if bookmark else None}


@router.put("/workspaces/{workspace_id}/bookmark")
def put_bookmark(workspace_id: str, body: PutBookmark, ctx: Owner, request: Request) -> dict:
    draft = Bookmark(
        resolved=body.resolved,
        difficulty=body.difficulty,
        next_step=body.next_step,
        refs=body.refs,
        revision="",
    )
    saved = continuity(request).save(
        ctx, workspace_id, draft, body.expected_revision, body.request_id
    )
    return {"bookmark": saved.to_json()}


@router.post("/study-sessions/current/close")
def close_session(ctx: Owner, request: Request) -> dict:
    return {"bookmark_jobs": continuity(request).close_session(ctx)}


@router.get("/profile")
def get_profile(ctx: Owner, request: Request) -> dict:
    return profiles(request).view(ctx)


@router.put("/profile")
def put_profile(body: PutProfile, ctx: Owner, request: Request) -> dict:
    return profiles(request).update(
        ctx,
        body.changes,
        body.expected_revision,
        body.request_id,
        complete_onboarding=body.complete_onboarding,
    )


@router.post("/profile/proposals/{proposal_id}/accept")
def accept_proposal(proposal_id: str, body: AcceptProposal, ctx: Owner, request: Request) -> dict:
    # An explicit value means the owner corrected the proposal before accepting it.
    value = body.value if "value" in body.model_fields_set else None
    return profiles(request).accept(
        ctx, proposal_id, body.expected_revision, body.request_id, value=value
    )


@router.post("/profile/proposals/{proposal_id}/dismiss")
def dismiss_proposal(proposal_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return profiles(request).dismiss(ctx, proposal_id, body.request_id)


@router.get("/memory")
def list_memory(ctx: Owner, request: Request, workspace_id: str | None = None) -> dict:
    return {"items": memory(request).list(ctx, workspace_id)}


@router.get("/memory-settings")
def get_memory_settings(ctx: Owner, request: Request) -> dict:
    return memory(request).settings(ctx)


@router.patch("/memory-settings")
def patch_memory_settings(body: PatchMemorySettings, ctx: Owner, request: Request) -> dict:
    changes = body.model_dump(exclude_none=True, exclude={"request_id"})
    return memory(request).update_settings(ctx, changes, body.request_id)


@router.get("/memory-proposals")
def list_memory_proposals(ctx: Owner, request: Request) -> dict:
    return {"items": memory(request).proposals(ctx)}


@router.post("/memory-proposals/{proposal_id}/accept")
def accept_memory_proposal(
    proposal_id: str, body: AcceptMemory, ctx: Owner, request: Request
) -> dict:
    return memory(request).accept_proposal(ctx, proposal_id, body.request_id, body.text)


@router.post("/memory-proposals/{proposal_id}/dismiss")
def dismiss_memory_proposal(proposal_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return memory(request).dismiss_proposal(ctx, proposal_id)


@router.get("/memory/{record_id}/explanation")
def explain_memory(record_id: str, ctx: Owner, request: Request) -> dict:
    return memory(request).explain(ctx, record_id)


@router.get("/memory/{record_id}")
def get_memory(record_id: str, ctx: Owner, request: Request) -> dict:
    return memory(request).get(ctx, record_id)


@router.patch("/memory/{record_id}")
def edit_memory(record_id: str, body: EditMemory, ctx: Owner, request: Request) -> dict:
    return memory(request).edit(ctx, record_id, body.text, body.expected_revision, body.request_id)


@router.delete("/memory/{record_id}")
def forget_memory(
    record_id: str,
    ctx: Owner,
    request: Request,
    request_id: str = Query(min_length=1, max_length=128),
) -> dict:
    return memory(request).forget(ctx, record_id, request_id)
