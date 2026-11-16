"""Letters routes: the Write page's draft and Send, Inbox → Letters, replies, wrap up, P.S."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.letters.follow_through import FollowThrough
from assistant.letters.service import Letters

RequestId = Field(min_length=1, max_length=128)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SaveDraft(Body):
    slot: str = "scratchpad"
    body: str
    base_revision: int | None = None


class Send(Body):
    body: str
    request_id: str = RequestId
    # The draft revision this was sent from; that exact draft is cleared on success.
    draft_revision: int | None = None
    sleep_on_it: bool = False


class Reply(Body):
    body: str
    request_id: str = RequestId
    draft_revision: int | None = None


class Act(Body):
    request_id: str = RequestId


class Update(Body):
    subject: str | None = Field(default=None, max_length=200)
    private: bool | None = None


class Read(Body):
    seq: int = Field(ge=0)


class UseProposal(Body):
    request_id: str = RequestId
    # small_plan: the item positions to add (all when left out).
    items: list[int] | None = None
    # next_step: his edited title.
    title: str | None = Field(default=None, max_length=200)
    # study_session: the mode and (optionally) the learning workspace.
    mode: Literal["ask", "teach", "drill"] | None = None
    workspace_id: str | None = Field(default=None, max_length=128)
    # experiment: the cue, the action and a smaller version, as he edited them.
    cue: str | None = Field(default=None, max_length=600)
    action: str | None = Field(default=None, max_length=600)
    smaller: str | None = Field(default=None, max_length=600)


class CheckIn(Body):
    request_id: str = RequestId
    outcome: Literal["done", "partly", "skipped"]
    words: str = Field(default="", max_length=600)


class LetterSettings(Body):
    follow_ups: bool | None = None
    telegram: bool | None = None


class CorrespondentVoice(Body):
    voice: str | None = Field(default=None, max_length=64)


class Signal(Body):
    kind: Literal["helped", "not_that", "too_harsh", "too_soft"]


def letters(request: Request) -> Letters:
    return request.app.state.services.letters


def follow(request: Request) -> FollowThrough:
    return request.app.state.services.letter_follow_through


router = APIRouter()


@router.get("/letters/draft")
def get_draft(ctx: Owner, request: Request, slot: str = "scratchpad") -> dict:
    return letters(request).draft(ctx, slot)


@router.put("/letters/draft")
def save_draft(body: SaveDraft, ctx: Owner, request: Request) -> dict:
    return letters(request).save_draft(ctx, body.slot, body.body, body.base_revision)


@router.post("/letters", status_code=201)
def send(body: Send, ctx: Owner, request: Request) -> dict:
    return letters(request).send(
        ctx,
        body.body,
        body.request_id,
        draft_revision=body.draft_revision,
        sleep_on_it=body.sleep_on_it,
    )


@router.get("/letters")
def list_letters(
    ctx: Owner,
    request: Request,
    view: Literal["ongoing", "wrapped"] = "ongoing",
    limit: int = 30,
    before: str | None = None,
) -> dict:
    return letters(request).list(ctx, view, limit, before)


@router.get("/letters/unread-count")
def unread(ctx: Owner, request: Request) -> dict:
    return letters(request).unread_count(ctx)


@router.get("/letters/correspondents")
def correspondents(ctx: Owner, request: Request) -> dict:
    return {"items": letters(request).correspondents(ctx)}


@router.get("/letters/commitments")
def commitments(ctx: Owner, request: Request) -> dict:
    """Steps from letters waiting for a check-in (for Today). Reading never writes."""
    return {"items": follow(request).due(ctx)}


@router.post("/letters/commitments/{action_id}/check-in")
def check_in(action_id: str, body: CheckIn, ctx: Owner, request: Request) -> dict:
    return follow(request).check_in(ctx, action_id, body.outcome, body.words, body.request_id)


@router.get("/letters/settings")
def get_settings(ctx: Owner, request: Request) -> dict:
    return follow(request).settings(ctx)


@router.put("/letters/settings")
def put_settings(body: LetterSettings, ctx: Owner, request: Request) -> dict:
    return follow(request).update_settings(ctx, body.model_dump())


@router.get("/letters/correspondents/{correspondent_id}")
def correspondent(correspondent_id: str, ctx: Owner, request: Request) -> dict:
    return letters(request).correspondent(ctx, correspondent_id)


@router.patch("/letters/correspondents/{correspondent_id}")
def set_correspondent(
    correspondent_id: str, body: CorrespondentVoice, ctx: Owner, request: Request
) -> dict:
    return letters(request).set_voice(ctx, correspondent_id, body.voice)


@router.get("/letters/{letter_id}")
def get_letter(letter_id: str, ctx: Owner, request: Request) -> dict:
    return letters(request).get(ctx, letter_id)


@router.patch("/letters/{letter_id}")
def update(letter_id: str, body: Update, ctx: Owner, request: Request) -> dict:
    return letters(request).update(ctx, letter_id, subject=body.subject, private=body.private)


@router.post("/letters/{letter_id}/replies", status_code=201)
def reply(letter_id: str, body: Reply, ctx: Owner, request: Request) -> dict:
    return letters(request).reply(
        ctx, letter_id, body.body, body.request_id, draft_revision=body.draft_revision
    )


@router.post("/letters/{letter_id}/read")
def mark_read(letter_id: str, body: Read, ctx: Owner, request: Request) -> dict:
    return letters(request).mark_read(ctx, letter_id, body.seq)


@router.post("/letters/{letter_id}/retry")
def retry(letter_id: str, body: Act, ctx: Owner, request: Request) -> dict:
    return letters(request).retry(ctx, letter_id, body.request_id)


@router.post("/letters/{letter_id}/cancel")
def cancel(letter_id: str, ctx: Owner, request: Request) -> dict:
    return letters(request).cancel(ctx, letter_id)


@router.post("/letters/{letter_id}/wrap")
def wrap(letter_id: str, body: Act, ctx: Owner, request: Request) -> dict:
    return letters(request).wrap(ctx, letter_id, body.request_id)


@router.post("/letters/{letter_id}/reopen")
def reopen(letter_id: str, body: Act, ctx: Owner, request: Request) -> dict:
    return letters(request).reopen(ctx, letter_id, body.request_id)


@router.post("/letters/{letter_id}/proposals/{proposal_id}/use")
def use_proposal(
    letter_id: str, proposal_id: str, body: UseProposal, ctx: Owner, request: Request
) -> dict:
    return letters(request).use_proposal(
        ctx,
        letter_id,
        proposal_id,
        body.request_id,
        items=body.items,
        title=body.title,
        mode=body.mode,
        workspace_id=body.workspace_id,
        cue=body.cue,
        action=body.action,
        smaller=body.smaller,
    )


@router.post("/letters/{letter_id}/proposals/{proposal_id}/dismiss")
def dismiss_proposal(letter_id: str, proposal_id: str, ctx: Owner, request: Request) -> dict:
    return letters(request).dismiss_proposal(ctx, letter_id, proposal_id)


@router.post("/letters/{letter_id}/messages/{message_id}/signal")
def signal(letter_id: str, message_id: str, body: Signal, ctx: Owner, request: Request) -> dict:
    return letters(request).signal(ctx, letter_id, message_id, body.kind)
