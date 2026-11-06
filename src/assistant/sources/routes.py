"""Source routes: uploads and pasted text per workspace, and the owner's source folders.

Folder paths arrive only here, from the owner's settings screen.
"""

from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile
from pydantic import BaseModel, Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.sources.models import DOCX_TYPE, MAX_UPLOAD_BYTES, SourceInput
from assistant.sources.service import DEFAULT_SCAN_INTERVAL_S, SourceService, kind_for

RequestId = Field(min_length=1, max_length=128)


class AddFolder(BaseModel):
    path: str = Field(min_length=1, max_length=4096)
    kind: str = Field(pattern="^(web_notes|plain)$")
    scan_interval_s: int = Field(default=DEFAULT_SCAN_INTERVAL_S, ge=60, le=7 * 24 * 3600)
    workspace_ids: list[str] | None = None
    request_id: str = RequestId


class RequestBody(BaseModel):
    request_id: str = RequestId


def sources(request: Request) -> SourceService:
    return request.app.state.services.sources


router = APIRouter()


@router.get("/workspaces/{workspace_id}/sources")
def list_sources(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": sources(request).list_sources(ctx, workspace_id)}


@router.get("/workspaces/{workspace_id}/sources/import-receipts/{request_id}")
def import_receipt(workspace_id: str, request_id: str, ctx: Owner, request: Request) -> dict:
    return {"result": sources(request).import_receipt(ctx, workspace_id, request_id)}


@router.post("/workspaces/{workspace_id}/sources", status_code=201)
async def add_source(
    workspace_id: str,
    ctx: Owner,
    request: Request,
    request_id: Annotated[str, Form(min_length=1, max_length=128)],
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
    name: Annotated[str | None, Form(max_length=300)] = None,
) -> dict:
    if (file is None) == (text is None):
        raise DomainError("invalid", "Send either a file or pasted text.")
    if file is not None:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        name = name or file.filename or "Upload"
        kind = kind_for(file.filename or "") or {
            "text/html": "html",
            "text/markdown": "markdown",
            "text/plain": "text",
            "application/pdf": "pdf",
            DOCX_TYPE: "docx",
            "image/png": "image",
            "image/jpeg": "image",
        }.get((file.content_type or "").split(";")[0])
        if kind is None:
            raise DomainError("invalid", "Use an HTML, Markdown, text, PDF, or Word (.docx) file.")
        origin = {"filename": file.filename}
    else:
        data = text.encode()
        name = name or "Pasted text"
        kind, origin = "text", {"pasted": True}
    source = SourceInput(kind=kind, name=name, data=data, origin=origin)
    return sources(request).ingest(ctx, workspace_id, source, request_id).to_json()


@router.delete("/sources/{source_id}")
def delete_source(source_id: str, body: RequestBody, ctx: Owner, request: Request) -> dict:
    return sources(request).delete_source(ctx, source_id, body.request_id)


@router.get("/source-folders")
def list_folders(ctx: Owner, request: Request) -> dict:
    return {"items": sources(request).list_folders(ctx)}


@router.post("/source-folders", status_code=201)
def add_folder(body: AddFolder, ctx: Owner, request: Request) -> dict:
    service = sources(request)
    folder = service.add_folder(
        ctx, body.path, body.kind, body.request_id, body.scan_interval_s, body.workspace_ids
    )
    # The first scan starts at once; its request ID derives from the add, so a retried
    # add does not queue a second scan.
    service.request_scan(ctx, folder["id"], f"{body.request_id}:scan")
    return service.list_folder(ctx, folder["id"])


@router.delete("/source-folders/{folder_id}")
def remove_folder(folder_id: str, body: RequestBody, ctx: Owner, request: Request) -> dict:
    return sources(request).remove_folder(ctx, folder_id, body.request_id)


@router.post("/source-folders/{folder_id}/scan", status_code=202)
def scan_folder(folder_id: str, body: RequestBody, ctx: Owner, request: Request) -> dict:
    return sources(request).request_scan(ctx, folder_id, body.request_id).to_json()
