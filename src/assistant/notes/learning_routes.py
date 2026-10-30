"""Personalized reading controls leave the stored note's sandbox unchanged."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.learning.activity_models import Strict
from assistant.learning.companion_routes import enabled
from assistant.notes.overlays import NoteOverlayInput

router = APIRouter()


class Proposal(NoteOverlayInput):
    note_id: str | None = None
    request_id: str = Field(min_length=1, max_length=128)


class Decide(Strict):
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


class Reveal(Strict):
    revision_id: str
    request_id: str = Field(min_length=1, max_length=128)


@router.get("/notes/{note_id}/learning-overlays")
def overlays(note_id: str, revision_id: str, ctx: Owner, request: Request):
    return enabled(request).note_overlays.list(ctx, note_id, revision_id)


@router.post("/notes/{note_id}/learning-overlays", status_code=201)
def propose(note_id: str, body: Proposal, ctx: Owner, request: Request):
    if body.note_id is not None and body.note_id != note_id:
        raise DomainError("invalid", "The teaching mark names a different note.")
    data = {**body.model_dump(exclude={"request_id"}), "note_id": note_id}
    return enabled(request).note_overlays.propose(ctx, data, body.request_id)


@router.post("/note-learning-overlays/{overlay_id}/{decision}")
def decide(overlay_id: str, decision: Literal["accept", "dismiss"], body: Decide,
           ctx: Owner, request: Request):
    return enabled(request).note_overlays.decide(ctx, overlay_id, decision,
                                                body.expected_revision, body.request_id)


@router.get("/notes/{note_id}/skim")
def skim(note_id: str, revision_id: str, ctx: Owner, request: Request):
    return enabled(request).note_overlays.skim(ctx, note_id, revision_id)


@router.post("/notes/{note_id}/skim/reveal")
def reveal(note_id: str, body: Reveal, ctx: Owner, request: Request):
    return enabled(request).note_overlays.reveal_question(ctx, note_id, body.revision_id, body.request_id)
