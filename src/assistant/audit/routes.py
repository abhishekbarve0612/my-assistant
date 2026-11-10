"""Authenticated manual audit controls; content reads always require a workspace."""

from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.agent import jobs as agent_jobs
from assistant.audit.service import AuditService
from assistant.identity.routes import Owner


class Mutation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1, max_length=128)


class Start(Mutation):
    workspace_ids: list[str] | None = Field(default=None, max_length=100)
    cap_microusd: int | None = Field(default=None, gt=0, strict=True)
    rescan: bool = False


class Resume(Mutation):
    cap_microusd: int | None = Field(default=None, gt=0, strict=True)


class Review(Mutation):
    state: Literal["proposed", "accepted", "dismissed", "resolved"]


def service(request):
    return AuditService(request.app.state.db, request.app.state.clock)


router = APIRouter()


@router.get("/audits")
def list_audits(ctx: Owner, request: Request):
    model = agent_jobs.live_model("background", "feedback_audit")
    with request.app.state.db.read() as conn:
        scopes = [
            dict(r)
            for r in conn.execute(
                "SELECT id,title,personal FROM workspaces WHERE owner_id=? AND archived_at "
                "IS NULL ORDER BY created_at",
                (ctx.owner_id,),
            )
        ]
    return {
        "items": service(request).list_runs(ctx),
        "model_ready": model is not None,
        "paid": bool(model and model.capabilities.paid),
        "model": model.model if model else None,
        "workspaces": scopes,
    }


@router.post("/audits", status_code=202)
def start_audit(body: Start, ctx: Owner, request: Request):
    model = agent_jobs.live_model("background", "feedback_audit")
    if model is not None and model.capabilities.paid and body.cap_microusd is None:
        from assistant.core.contracts import DomainError

        raise DomainError(
            "invalid", "Choose an audit spending allowance before using a paid model."
        )
    return service(request).start(
        ctx,
        body.request_id,
        workspace_ids=body.workspace_ids,
        cap_microusd=body.cap_microusd,
        rescan=body.rescan,
    )


@router.get("/audits/{run_id}")
def get_audit(run_id: str, ctx: Owner, request: Request):
    return service(request).get(ctx, run_id)


@router.get("/audits/{run_id}/findings")
def findings(
    run_id: str,
    ctx: Owner,
    request: Request,
    workspace_id: str = Query(min_length=1, max_length=128),
):
    return {"items": service(request).findings(ctx, run_id, workspace_id)}


@router.post("/audits/{run_id}/resume")
def resume_audit(run_id: str, body: Resume, ctx: Owner, request: Request):
    return service(request).resume(ctx, run_id, body.request_id, cap_microusd=body.cap_microusd)


@router.post("/audits/{run_id}/cancel")
def cancel_audit(run_id: str, body: Mutation, ctx: Owner, request: Request):
    return service(request).cancel(ctx, run_id, body.request_id)


@router.post("/audits/{run_id}/read")
def read_audit(run_id: str, body: Mutation, ctx: Owner, request: Request):
    return service(request).mark_read(ctx, run_id, body.request_id)


@router.post("/audit-findings/{finding_id}/review")
def review_finding(finding_id: str, body: Review, ctx: Owner, request: Request):
    return service(request).review(ctx, finding_id, body.state, body.request_id)
