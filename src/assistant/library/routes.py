"""Library routes: the tree, operations on it, and the note reader."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.library.models import LibraryOperation
from assistant.library.preview import (
    SANDBOX_POLICY,
    render_markdown_preview,
    render_safe_preview,
)
from assistant.library.review import ReviewService
from assistant.library.service import LibraryService


class ApplyOperation(BaseModel):
    operation: LibraryOperation
    expected_revision: str = Field(min_length=1, max_length=128)
    request_id: str = Field(min_length=1, max_length=128)


class RequestReview(BaseModel):
    model_config = {"extra": "forbid"}
    # The study guides or source locations the note is about.
    against: list[dict] | None = None
    request_id: str = Field(min_length=1, max_length=128)


class AcceptReview(BaseModel):
    model_config = {"extra": "forbid"}
    expected_note_revision: str = Field(min_length=1, max_length=128)
    request_id: str = Field(min_length=1, max_length=128)


class DisputeMark(BaseModel):
    model_config = {"extra": "forbid"}
    reason: str
    request_id: str = Field(min_length=1, max_length=128)


def library(request: Request) -> LibraryService:
    return request.app.state.services.library


def reviews(request: Request) -> ReviewService:
    return request.app.state.services.reviews


router = APIRouter()

# Nothing a stored document says can run, frame, or reach out from the app's origin.
_INERT = {
    "Content-Security-Policy": SANDBOX_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "private, no-store",
}


@router.get("/workspaces/{workspace_id}/library")
def get_library(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return library(request).tree(ctx, workspace_id)


@router.post("/workspaces/{workspace_id}/library/operations", status_code=201)
def apply_operation(workspace_id: str, body: ApplyOperation, ctx: Owner, request: Request) -> dict:
    result = library(request).apply(
        ctx, workspace_id, body.operation, body.expected_revision, body.request_id
    )
    return result.to_json()


@router.get("/notes/{note_id}")
def get_note(note_id: str, ctx: Owner, request: Request) -> dict:
    return library(request).get_note(ctx, note_id)


@router.get("/notes/{note_id}/revisions/{revision}/view")
def view_revision(note_id: str, revision: str, ctx: Owner, request: Request) -> Response:
    doc = library(request).note_document(ctx, note_id, revision)
    text = doc["data"].decode()
    render = render_markdown_preview if doc["format"] == "markdown" else render_safe_preview
    return Response(
        render(text, doc["title"]), media_type="text/html; charset=utf-8", headers=_INERT
    )


@router.get("/notes/{note_id}/revisions/{revision}/download")
def download_revision(note_id: str, revision: str, ctx: Owner, request: Request) -> Response:
    doc = library(request).note_document(ctx, note_id, revision)
    markdown = doc["format"] == "markdown"
    extension, media = (".md", "text/markdown") if markdown else (".html", "text/html")
    filename = "".join(c if c.isalnum() or c in "-_ " else "_" for c in doc["title"]).strip()
    return Response(
        doc["data"],
        media_type=f"{media}; charset=utf-8",
        headers={
            **_INERT,
            "Content-Disposition": f'attachment; filename="{filename or "note"}{extension}"',
        },
    )


@router.post("/notes/{note_id}/reviews", status_code=202)
def request_review(note_id: str, body: RequestReview, ctx: Owner, request: Request) -> dict:
    job = reviews(request).request(ctx, note_id, body.against, body.request_id)
    # The review takes the job's ID once the job succeeds.
    return {**job.to_json(), "review_id": job.id}


@router.get("/notes/{note_id}/reviews")
def list_reviews(note_id: str, ctx: Owner, request: Request, revision: str | None = None) -> dict:
    return {"items": reviews(request).list(ctx, note_id, revision)}


@router.get("/notes/{note_id}/reviews/{review_id}")
def get_review(note_id: str, review_id: str, ctx: Owner, request: Request) -> dict:
    found = reviews(request).get(ctx, review_id)
    if found.note_id != note_id:
        raise DomainError("not_found", "That review was not found.")
    return found.to_json()


@router.post("/reviews/{review_id}/accept")
def accept_review(review_id: str, body: AcceptReview, ctx: Owner, request: Request) -> dict:
    result = reviews(request).accept(ctx, review_id, body.expected_note_revision, body.request_id)
    return result.to_json()


@router.post("/reviews/{review_id}/marks/{mark_id}/dispute")
def dispute_mark(
    review_id: str, mark_id: str, body: DisputeMark, ctx: Owner, request: Request
) -> dict:
    return reviews(request).dispute(ctx, review_id, mark_id, body.reason, body.request_id).to_json()
