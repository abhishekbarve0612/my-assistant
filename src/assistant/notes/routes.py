"""Notes routes: make a note from sources, estimate it first, and see how one was built."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.identity.routes import Owner
from assistant.notes.service import NotesService

RequestId = Field(min_length=1, max_length=128)
SourceIds = Field(min_length=1, max_length=8)


class MakeNotes(BaseModel):
    source_ids: list[str] = SourceIds
    focus: str = Field(default="", max_length=500)
    length: Literal["short", "standard", "deep"] = "standard"
    figure_style: Literal["hand", "clean"] = "hand"
    target_note_id: str | None = None
    input_revision: str | None = None
    no_rush: bool = False
    request_id: str = RequestId


class Estimate(BaseModel):
    source_ids: list[str] = SourceIds


def notes(request: Request) -> NotesService:
    return request.app.state.services.notes


router = APIRouter()


@router.post("/workspaces/{workspace_id}/notes/make", status_code=202)
def make_notes(workspace_id: str, body: MakeNotes, ctx: Owner, request: Request) -> dict:
    job = notes(request).make(
        ctx,
        workspace_id,
        body.source_ids,
        body.request_id,
        focus=body.focus,
        length=body.length,
        figure_style=body.figure_style,
        target_note_id=body.target_note_id,
        input_revision=body.input_revision,
        no_rush=body.no_rush,
    )
    return {"job": job.to_json()}


@router.post("/workspaces/{workspace_id}/notes/estimate")
def estimate(workspace_id: str, body: Estimate, ctx: Owner, request: Request) -> dict:
    return notes(request).estimate(ctx, workspace_id, body.source_ids)


@router.get("/notes/{note_id}/build")
def build(note_id: str, ctx: Owner, request: Request) -> dict:
    return notes(request).build(ctx, note_id)
