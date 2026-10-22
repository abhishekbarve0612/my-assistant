"""Library routes: the tree, operations on it, and the note reader."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from assistant.identity.routes import Owner
from assistant.library.models import LibraryOperation
from assistant.library.preview import (
    SANDBOX_POLICY,
    render_markdown_preview,
    render_safe_preview,
)
from assistant.library.service import LibraryService


class ApplyOperation(BaseModel):
    operation: LibraryOperation
    expected_revision: str = Field(min_length=1, max_length=128)
    request_id: str = Field(min_length=1, max_length=128)


def library(request: Request) -> LibraryService:
    return request.app.state.services.library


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
