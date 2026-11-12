"""Export, deletion, health and nightly backup routes. Restore is an operator command only."""

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from assistant.identity.routes import Owner
from assistant.lifecycle import nightly
from assistant.lifecycle.maintenance import startup_checks

RequestId = Field(min_length=1, max_length=128)


class RequestOnly(BaseModel):
    request_id: str = RequestId


class Delete(BaseModel):
    target_kind: Literal["source", "note", "thread", "workspace", "reflection", "letter"]
    target_id: str = Field(min_length=1, max_length=128)
    request_id: str = RequestId


router = APIRouter()


@router.post("/exports", status_code=202)
def create_export(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return request.app.state.services.exports.create(ctx, body.request_id).to_json()


@router.get("/exports/{job_id}/download")
def download_export(job_id: str, ctx: Owner, request: Request) -> FileResponse:
    path = request.app.state.services.exports.path(ctx, job_id)
    return FileResponse(path, media_type="application/zip", filename=path.name)


@router.post("/deletions")
def delete(body: Delete, ctx: Owner, request: Request) -> dict:
    return request.app.state.services.deletions.apply(
        ctx, body.target_kind, body.target_id, body.request_id
    )


@router.get("/maintenance/health")
def health(ctx: Owner, request: Request) -> dict:
    state = request.app.state
    return startup_checks(state.db, state.services.library.blobs, state.settings)


@router.get("/maintenance/backups")
def backups(ctx: Owner, request: Request) -> dict:
    return nightly.state(request.app.state.settings)


@router.post("/maintenance/backups")
async def back_up_now(ctx: Owner, request: Request) -> dict:
    """Make a backup now, the same way the nightly one is made."""
    import asyncio

    state = request.app.state
    return await asyncio.to_thread(nightly.run, state.settings, state.clock.now())
