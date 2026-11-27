"""Capture routes (V4 task K): capture devices from Settings, and the capture page's two
calls, which authenticate with a capture token instead of a session."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from assistant.capture.service import CaptureService
from assistant.core.contracts import OwnerContext
from assistant.identity.routes import Owner

RequestId = Field(min_length=1, max_length=128)


class NewDevice(BaseModel):
    name: str = Field(default="This device", max_length=100)


class Capture(BaseModel):
    workspace_id: str = Field(min_length=1, max_length=64)
    url: str = Field(min_length=1, max_length=4000)
    title: str = Field(default="", max_length=1000)
    text: str = Field(min_length=1, max_length=2_100_000)
    # The same part as HTML (the extension's Defuddle article, or the selection's markup), so
    # headings, code and tables survive; and what the page says about itself.
    html: str | None = Field(default=None, max_length=2_100_000)
    meta: dict[str, str] | None = None
    selection: bool = False
    # "Save and make notes": a teacher's note from the saved part, made in the background.
    make_notes: bool = False
    request_id: str = RequestId


class StudyCapture(BaseModel):
    track_id: str = Field(min_length=1, max_length=64)
    url: str = Field(min_length=1, max_length=4000)
    title: str = Field(default="", max_length=1000)
    text: str = Field(min_length=1, max_length=2_100_000)
    selection: bool = False
    request_id: str = RequestId


def capture(request: Request) -> CaptureService:
    return request.app.state.services.capture


def capture_owner(request: Request) -> OwnerContext:
    """The owner behind a capture token. Cookies are not read here."""
    return capture(request).authenticate(request.headers.get("authorization"))


CaptureOwner = Annotated[OwnerContext, Depends(capture_owner)]

router = APIRouter()


@router.get("/capture/devices")
def devices(ctx: Owner, request: Request) -> list[dict]:
    return capture(request).tokens(ctx)


@router.post("/capture/devices", status_code=201)
def add_device(body: NewDevice, ctx: Owner, request: Request) -> dict:
    return capture(request).create_token(ctx, body.name)


@router.delete("/capture/devices/{token_id}")
def revoke_device(token_id: str, ctx: Owner, request: Request) -> dict:
    return capture(request).revoke(ctx, token_id)


@router.get("/capture/workspaces")
def workspaces(ctx: CaptureOwner, request: Request) -> list[dict]:
    return capture(request).workspaces(ctx)


@router.get("/capture/study-tracks")
def study_tracks(ctx: CaptureOwner, request: Request) -> list[dict]:
    return request.app.state.services.study_coach.capture_tracks(ctx)


@router.post("/capture", status_code=201)
def save(body: Capture, ctx: CaptureOwner, request: Request) -> dict:
    saved = capture(request).save(
        ctx,
        body.workspace_id,
        url=body.url,
        title=body.title,
        text=body.text,
        html=body.html,
        meta=body.meta,
        selection=body.selection,
        request_id=body.request_id,
    )
    notes = getattr(request.app.state.services, "notes", None)
    if body.make_notes and notes is not None:
        job = notes.make(ctx, body.workspace_id, [saved["source_id"]], f"{body.request_id}:notes")
        saved["notes_job_id"] = job.id
    # A LeetCode problem page also becomes a DSA practice problem (dsa/problems.py).
    dsa = getattr(request.app.state.services, "dsa", None)
    if dsa is not None:
        saved["dsa_problem_id"] = dsa.problems.captured(ctx, body.url, body.title, body.text)
    return saved


@router.post("/capture/study", status_code=201)
def save_study(body: StudyCapture, ctx: CaptureOwner, request: Request) -> dict:
    return request.app.state.services.study_coach.capture_source(
        ctx,
        body.track_id,
        url=body.url,
        title=body.title,
        text=body.text,
        selection=body.selection,
        request_id=body.request_id,
    )
