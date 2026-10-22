"""Job status and cancellation."""

from fastapi import APIRouter, Request

from assistant.identity.routes import Owner
from assistant.jobs.service import JobService


def jobs(request: Request) -> JobService:
    return request.app.state.services.jobs


router = APIRouter()


@router.get("/jobs/{job_id}")
def get_job(job_id: str, ctx: Owner, request: Request) -> dict:
    return jobs(request).get(ctx, job_id).to_json()


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, ctx: Owner, request: Request) -> dict:
    return jobs(request).cancel(ctx, job_id).to_json()
