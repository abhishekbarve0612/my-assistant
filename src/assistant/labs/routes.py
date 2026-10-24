"""Scenario lab routes: the catalog, one lab, a run (with an optional prediction), past runs."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.labs.service import LabService

router = APIRouter()


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output: str = Field(min_length=1, max_length=64)
    value: bool | float


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    params: dict[str, float] = Field(default_factory=dict)
    workspace_id: str | None = None
    prediction: Prediction | None = None
    request_id: str = Field(min_length=1, max_length=128)


def labs(request: Request) -> LabService:
    return request.app.state.services.labs


@router.get("/labs")
def list_labs(ctx: Owner, request: Request) -> dict:
    return {"items": labs(request).catalog()}


@router.get("/labs/runs")
def lab_runs(ctx: Owner, request: Request, lab_id: str | None = None, limit: int = 50) -> dict:
    return {"items": labs(request).runs(ctx, lab_id, limit)}


@router.get("/labs/{lab_id}")
def get_lab(lab_id: str, ctx: Owner, request: Request) -> dict:
    return labs(request).get(lab_id)


@router.post("/labs/{lab_id}/run", status_code=201)
def run_lab(lab_id: str, body: Run, ctx: Owner, request: Request) -> dict:
    prediction = body.prediction.model_dump() if body.prediction else None
    return labs(request).run(
        ctx,
        lab_id,
        body.params,
        body.request_id,
        workspace_id=body.workspace_id,
        prediction=prediction,
    )
