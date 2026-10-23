"""Research routes: save a public page as a source, and ask for a study guide."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.identity.routes import Owner
from assistant.research.service import ResearchService

RequestId = Field(min_length=1, max_length=128)


class SaveUrl(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    request_id: str = RequestId


class PrepareGuide(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    note_id: str | None = None
    input_revision: str | None = None
    research: bool = False
    no_rush: bool = False
    request_id: str = RequestId


def research(request: Request) -> ResearchService:
    return request.app.state.services.research


router = APIRouter()


@router.post("/workspaces/{workspace_id}/sources/url", status_code=201)
async def save_url(workspace_id: str, body: SaveUrl, ctx: Owner, request: Request) -> dict:
    return await research(request).save_url(ctx, workspace_id, body.url, body.request_id)


@router.post("/workspaces/{workspace_id}/study-guides", status_code=202)
def prepare_guide(workspace_id: str, body: PrepareGuide, ctx: Owner, request: Request) -> dict:
    job = research(request).prepare_study_guide(
        ctx,
        workspace_id,
        body.prompt,
        body.input_revision,
        body.request_id,
        note_id=body.note_id,
        research=body.research,
        no_rush=body.no_rush,
    )
    return {"job": job.to_json()}
