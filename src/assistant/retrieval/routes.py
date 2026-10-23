"""Search and source-location routes."""

from fastapi import APIRouter, Query, Request

from assistant.identity.routes import Owner
from assistant.retrieval.citations import Citations
from assistant.retrieval.service import MAX_SEARCH_LIMIT, RetrievalService


def retrieval(request: Request) -> RetrievalService:
    return request.app.state.services.retrieval


def citations(request: Request) -> Citations:
    return request.app.state.services.citations


router = APIRouter()


@router.get("/workspaces/{workspace_id}/search")
def search(
    workspace_id: str,
    ctx: Owner,
    request: Request,
    q: str = Query(min_length=1, max_length=500),
    limit: int = Query(default=6, ge=1, le=MAX_SEARCH_LIMIT),
) -> dict:
    hits = retrieval(request).search(ctx, workspace_id, q, limit)
    return {"items": [hit.to_json() for hit in hits]}


@router.get("/search/meaning")
def meaning_status(ctx: Owner, request: Request) -> dict:
    """Whether search by meaning is on, and how much of the owner's material it covers."""
    return retrieval(request).meaning_status(ctx)


@router.get("/sources/{source_id}/locations")
def source_locations(
    source_id: str,
    ctx: Owner,
    request: Request,
    revision: str | None = Query(default=None, max_length=64),
) -> dict:
    return {"items": citations(request).locations(ctx, source_id, revision)}


@router.get("/sources/{source_id}/locations/{location_id}")
def source_location(
    source_id: str,
    location_id: str,
    ctx: Owner,
    request: Request,
    revision: str | None = Query(default=None, max_length=64),
) -> dict:
    return citations(request).resolve_citation(ctx, source_id, revision, location_id)
