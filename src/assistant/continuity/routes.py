"""Bookmarks, About me, memory controls, and closing the study session."""

from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.continuity.followups import FollowUpService
from assistant.continuity.memory import MemoryService
from assistant.continuity.profile import ProfileService
from assistant.continuity.recaps import Recaps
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
    event_on: str | None = None
    valid_until: str | None = None
    request_id: str = RequestId


class SupersedeMemory(Body):
    # The fact changed: a new record replaces this one, which is kept in history.
    text: str
    expected_revision: str
    event_on: str | None = None
    valid_until: str | None = None
    request_id: str = RequestId


class PinMemory(Body):
    pinned: bool


class DecideFollowUp(Body):
    state: str
    outcome: str = ""


class PatchMemorySwitches(Body):
    follow_ups: bool | None = None
    follow_ups_telegram: bool | None = None
    insights: bool | None = None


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


def follow_ups(request: Request) -> FollowUpService:
    services = request.app.state.services
    return FollowUpService(services.memory.db, services.memory.clock)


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


@router.get("/session-recaps/latest")
def latest_recap(ctx: Owner, request: Request) -> dict:
    services = request.app.state.services
    return {"recap": Recaps(services.memory.db, services.memory.clock).latest(ctx)}


@router.post("/session-recaps/{recap_id}/dismiss")
def dismiss_recap(recap_id: str, ctx: Owner, request: Request) -> dict:
    services = request.app.state.services
    Recaps(services.memory.db, services.memory.clock).dismiss(ctx, recap_id)
    return {"dismissed": True}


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
def list_memory(
    ctx: Owner, request: Request, workspace_id: str | None = None, history: bool = False
) -> dict:
    return {"items": memory(request).list(ctx, workspace_id, history=history)}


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
    return memory(request).edit(
        ctx, record_id, body.text, body.expected_revision, body.request_id,
        event_on=body.event_on, valid_until=body.valid_until,
    )  # fmt: skip


@router.post("/memory/{record_id}/supersede")
def supersede_memory(record_id: str, body: SupersedeMemory, ctx: Owner, request: Request) -> dict:
    return memory(request).supersede(
        ctx, record_id, body.text, body.request_id, expected_revision=body.expected_revision,
        basis="owner_statement", origin="owner", event_on=body.event_on,
        valid_until=body.valid_until,
    )  # fmt: skip


@router.post("/memory/{record_id}/retire")
def retire_memory(record_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return memory(request).retire(ctx, record_id, body.request_id)


@router.post("/memory/{record_id}/pin")
def pin_memory(record_id: str, body: PinMemory, ctx: Owner, request: Request) -> dict:
    return memory(request).pin(ctx, record_id, body.pinned)


@router.post("/memory/{record_id}/undo")
def undo_memory(record_id: str, body: Decide, ctx: Owner, request: Request) -> dict:
    return memory(request).undo(ctx, record_id, body.request_id)


@router.get("/messages/{message_id}/memory")
def message_memory(message_id: str, ctx: Owner, request: Request) -> dict:
    """"Why did you say that?": what a reply was shown from memory, and what it used."""
    return {"items": memory(request).used_by(ctx, message_id)}


@router.get("/follow-ups")
def list_follow_ups(ctx: Owner, request: Request, all: bool = False) -> dict:
    return {"items": follow_ups(request).list(ctx, open_only=not all)}


@router.post("/follow-ups/{follow_up_id}")
def decide_follow_up(
    follow_up_id: str, body: DecideFollowUp, ctx: Owner, request: Request
) -> dict:
    return follow_ups(request).decide(ctx, follow_up_id, body.state, body.outcome)


@router.get("/memory-switches")
def get_memory_switches(ctx: Owner, request: Request) -> dict:
    return follow_ups(request).switches(ctx)


@router.patch("/memory-switches")
def patch_memory_switches(body: PatchMemorySwitches, ctx: Owner, request: Request) -> dict:
    return follow_ups(request).set_switches(ctx, body.model_dump(exclude_none=True))


@router.get("/episodes")
def list_episodes(
    ctx: Owner,
    request: Request,
    workspace_id: str | None = None,
    level: str | None = None,
    personal: bool = False,
) -> dict:
    return {
        "items": follow_ups(request).episodes(
            ctx, workspace_id=workspace_id, level=level, personal=personal
        )
    }


@router.delete("/memory/{record_id}")
def forget_memory(
    record_id: str,
    ctx: Owner,
    request: Request,
    request_id: str = Query(min_length=1, max_length=128),
) -> dict:
    return memory(request).forget(ctx, record_id, request_id)
