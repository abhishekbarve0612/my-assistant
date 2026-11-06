"""Notes routes: make a note from sources, estimate it first, see how one was built, and get
it in other forms (printable page, PDF, one-page sheet, Anki deck, listen script)."""

import asyncio
import re
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.library.preview import SANDBOX_POLICY, standard_page
from assistant.notes import binder, forms
from assistant.notes.service import NotesService
from assistant.notes.workspace import NotesWorkspace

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


class ToWebNotes(BaseModel):
    folder_id: str | None = None


class Estimate(BaseModel):
    source_ids: list[str] = SourceIds


def notes(request: Request) -> NotesService:
    return request.app.state.services.notes


router = APIRouter()


class PrepareNotes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ids: list[str] = Field(default_factory=list, max_length=8)
    prompt: str = Field(default="", max_length=2000)
    research: bool = False
    request_id: str = RequestId


class GenerateArticle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preparation_id: str = Field(min_length=1, max_length=128)
    approach_id: str = Field(min_length=1, max_length=40)
    answers: dict[str, str] = Field(default_factory=dict, max_length=3)
    instructions: str = Field(default="", max_length=2000)
    length: Literal["short", "standard", "deep"] = "standard"
    request_id: str = RequestId


def workspace(request: Request) -> NotesWorkspace:
    services = request.app.state.services
    return NotesWorkspace(request.app.state.db, services.notes.clock, services.jobs, services.notes)


@router.post("/workspaces/{workspace_id}/notes/prepare", status_code=202)
def prepare_notes(workspace_id: str, body: PrepareNotes, ctx: Owner, request: Request) -> dict:
    return {"job": workspace(request).prepare(
        ctx, workspace_id, body.source_ids, body.prompt, body.research, body.request_id,
    ).to_json()}


@router.post("/workspaces/{workspace_id}/notes/generate", status_code=202)
def generate_article(
    workspace_id: str, body: GenerateArticle, ctx: Owner, request: Request,
) -> dict:
    return {"job": workspace(request).generate(
        ctx, workspace_id, body.preparation_id, body.approach_id, body.answers,
        body.instructions, body.length, body.request_id,
    ).to_json()}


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


def _filename(title: str, extension: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()[:60] or "note"
    return f"{stem}.{extension}"


@router.get("/notes/{note_id}/forms/{form}", response_model=None)
async def note_form(
    note_id: str,
    form: Literal["print", "pdf", "sheet", "anki", "listen"],
    ctx: Owner,
    request: Request,
) -> Response | dict:
    built = notes(request).build(ctx, note_id)
    title = built["spec"]["title"]
    page_headers = {"Content-Security-Policy": SANDBOX_POLICY}
    if form == "listen":
        return {"title": title, "parts": forms.listen(built)}
    if form == "anki":
        attachment = f'attachment; filename="{_filename(title, "txt")}"'
        return Response(
            forms.anki(built),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": attachment},
        )
    if form == "sheet":
        return Response(forms.sheet(built), media_type="text/html", headers=page_headers)
    page = forms.print_page(built)
    if form == "print":
        return Response(page, media_type="text/html", headers=page_headers)
    data = await asyncio.to_thread(forms.pdf, page)
    attachment = f'attachment; filename="{_filename(title, "pdf")}"'
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": attachment})


@router.get("/workspaces/{workspace_id}/notes/binder")
def get_binder(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return binder.binder(request.app.state.db, ctx, workspace_id)


@router.get("/workspaces/{workspace_id}/notes/binder/page")
def binder_page(workspace_id: str, ctx: Owner, request: Request) -> Response:
    data = binder.binder(request.app.state.db, ctx, workspace_id)
    body = binder.page(data, "Your binder")
    return Response(
        standard_page("Binder", body),
        media_type="text/html",
        headers={"Content-Security-Policy": SANDBOX_POLICY},
    )


@router.post("/notes/{note_id}/read")
def mark_read(note_id: str, ctx: Owner, request: Request) -> dict:
    return binder.mark_read(request.app.state.db, request.app.state.clock, ctx, note_id)


@router.post("/notes/{note_id}/web-notes")
def to_web_notes(note_id: str, body: ToWebNotes, ctx: Owner, request: Request) -> dict:
    """Write the note into the Web Notes library's "From assistant" folder as a draft."""
    return notes(request).to_web_notes(ctx, note_id, body.folder_id)
