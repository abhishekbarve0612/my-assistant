"""Prep for a specific job: paste a posting, read its gap map and plan, add the plan to goals."""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from assistant.identity.routes import Owner
from assistant.jobprep.service import MAX_POSTING, JobPreps

RequestId = Field(min_length=1, max_length=128)
router = APIRouter()


class CreatePrep(BaseModel):
    workspace_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    company: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=1, max_length=MAX_POSTING + 1000)
    weeks: int = Field(default=2, ge=1, le=3)
    request_id: str = RequestId


class RequestOnly(BaseModel):
    request_id: str = RequestId


def preps(request: Request) -> JobPreps:
    return request.app.state.services.job_preps


@router.post("/job-preps", status_code=202)
def create(body: CreatePrep, ctx: Owner, request: Request) -> dict:
    return preps(request).create(
        ctx, body.workspace_id, body.title, body.company, body.description, body.weeks,
        body.request_id,
    )  # fmt: skip


@router.get("/job-preps")
def list_preps(ctx: Owner, request: Request) -> dict:
    return {"items": preps(request).list(ctx)}


@router.get("/job-preps/{prep_id}")
def get(prep_id: str, ctx: Owner, request: Request) -> dict:
    return preps(request).get(ctx, prep_id)


@router.post("/job-preps/{prep_id}/adopt")
def adopt(prep_id: str, body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return preps(request).adopt(ctx, prep_id, body.request_id)


@router.delete("/job-preps/{prep_id}", status_code=204)
def delete(prep_id: str, ctx: Owner, request: Request) -> Response:
    preps(request).delete(ctx, prep_id)
    return Response(status_code=204)
