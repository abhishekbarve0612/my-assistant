"""Prepared items: the quiet inbox cards from bounded background preparation."""

from fastapi import APIRouter, Request

from assistant.identity.routes import Owner
from assistant.prep.service import Preparation

router = APIRouter()


def preparation(request: Request) -> Preparation:
    return request.app.state.services.preparation


@router.get("/preparations")
def list_prepared(ctx: Owner, request: Request, workspace_id: str | None = None) -> dict:
    return {"items": preparation(request).ready(ctx, workspace_id)}


@router.post("/preparations/{preparation_id}/dismiss")
def dismiss_prepared(preparation_id: str, ctx: Owner, request: Request) -> dict:
    return preparation(request).dismiss(ctx, preparation_id)


@router.get("/workspaces/{workspace_id}/return-brief")
def return_brief(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"brief": request.app.state.services.return_brief(ctx, workspace_id)}
