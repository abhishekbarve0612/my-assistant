"""Interview practice routes: the question bank, its imports, and sessions. Bodies carry the
request ID."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.interview.bank import QuestionBank
from assistant.interview.feedback import InterviewFeedback
from assistant.interview.imports import enqueue_import
from assistant.interview.readiness import InterviewReadiness
from assistant.interview.sessions import InterviewSessions

RequestId = Field(min_length=1, max_length=128)


class StartImport(BaseModel):
    source_ids: list[str] | None = None
    folder_id: str | None = None
    # Also ask the background model (within budget), not only for files the rules can't read.
    use_model: bool = False
    request_id: str = RequestId


class NewQuestion(BaseModel):
    text: str = Field(max_length=2_000)
    kind: str
    topic: str = Field(max_length=200)
    level: str = "basic"
    rubric_notes: str = Field(default="", max_length=8_000)
    reference_notes: str = Field(default="", max_length=8_000)
    request_id: str = RequestId


class QuestionChanges(BaseModel):
    kind: str | None = None
    topic: str | None = Field(default=None, max_length=200)
    level: str | None = None
    text: str | None = Field(default=None, max_length=2_000)
    rubric_notes: str | None = Field(default=None, max_length=8_000)
    reference_notes: str | None = Field(default=None, max_length=8_000)
    request_id: str = RequestId


class Decision(BaseModel):
    question_id: str
    action: Literal["approve", "retire", "reject_version", "separate"]


class Decisions(BaseModel):
    decisions: list[Decision] = Field(min_length=1, max_length=500)
    request_id: str = RequestId


def bank(request: Request) -> QuestionBank:
    return request.app.state.services.question_bank


router = APIRouter(prefix="/interview")


@router.post("/imports", status_code=202)
def start_import(body: StartImport, ctx: Owner, request: Request) -> dict:
    services = request.app.state.services
    job = enqueue_import(
        request.app.state.db,
        services.jobs,
        ctx,
        source_ids=body.source_ids,
        folder_id=body.folder_id,
        request_id=body.request_id,
        use_model=body.use_model,
    )
    return job.to_json()


@router.get("/questions")
def list_questions(
    ctx: Owner, request: Request, state: str | None = None, kind: str | None = None
) -> dict:
    return {"items": bank(request).list(ctx, state=state, kind=kind)}


@router.post("/questions", status_code=201)
def add_question(body: NewQuestion, ctx: Owner, request: Request) -> dict:
    fields = body.model_dump(exclude={"request_id"})
    return bank(request).add(ctx, **fields, request_id=body.request_id)


@router.get("/questions/{question_id}")
def get_question(question_id: str, ctx: Owner, request: Request) -> dict:
    return bank(request).get(ctx, question_id)


@router.patch("/questions/{question_id}")
def update_question(question_id: str, body: QuestionChanges, ctx: Owner, request: Request) -> dict:
    changes = body.model_dump(exclude_unset=True, exclude={"request_id"})
    return bank(request).update(ctx, question_id, changes, body.request_id)


@router.post("/questions/decide")
def decide(body: Decisions, ctx: Owner, request: Request) -> dict:
    decisions = [d.model_dump() for d in body.decisions]
    return bank(request).decide(ctx, decisions, body.request_id)


class StartSession(BaseModel):
    workspace_id: str
    kind: str
    level: str = "basic"
    topic: str | None = Field(default=None, max_length=200)
    mode: str = "interviewer"
    hint_policy: str = "on_request"
    timebox_minutes: int | None = None
    include_pending: bool = False
    reviewed_session_id: str | None = None
    question_ids: list[str] | None = Field(default=None, max_length=10)
    request_id: str = RequestId


class RequestOnly(BaseModel):
    request_id: str = RequestId


def interviews(request: Request) -> InterviewSessions:
    return request.app.state.services.interviews


@router.post("/sessions", status_code=201)
def start_session(body: StartSession, ctx: Owner, request: Request) -> dict:
    fields = body.model_dump(exclude={"request_id", "workspace_id"})
    return interviews(request).start(ctx, body.workspace_id, **fields, request_id=body.request_id)


@router.get("/sessions")
def list_sessions(ctx: Owner, request: Request, workspace_id: str | None = None) -> dict:
    return {"items": interviews(request).list(ctx, workspace_id)}


@router.get("/sessions/{session_id}")
def get_session(session_id: str, ctx: Owner, request: Request) -> dict:
    return interviews(request).get(ctx, session_id)


ACTIONS = {
    "pause": InterviewSessions.pause,
    "resume": InterviewSessions.resume,
    "next": InterviewSessions.next_question,
    "hint": InterviewSessions.hint,
    "switch": InterviewSessions.switch_to_tutoring,
    "end": InterviewSessions.end,
}


@router.post("/sessions/{session_id}/{action}")
def act(session_id: str, action: str, body: RequestOnly, ctx: Owner, request: Request) -> dict:
    if action not in ACTIONS:
        raise DomainError("not_found", "That interview action does not exist.")
    session = ACTIONS[action](interviews(request), ctx, session_id, body.request_id)
    if action in ("next", "switch", "end"):
        feedback(request).enqueue_due(ctx)  # the worker also sweeps, so this is only sooner
    return session


def feedback(request: Request) -> InterviewFeedback:
    return request.app.state.services.interview_feedback


class Dispute(BaseModel):
    reason: str = Field(min_length=1, max_length=4_000)
    request_id: str = RequestId


@router.get("/sessions/{session_id}/feedback")
def get_feedback(session_id: str, ctx: Owner, request: Request) -> dict:
    return feedback(request).for_session(ctx, session_id)


@router.post("/sessions/{session_id}/feedback/retry")
def retry_feedback(session_id: str, body: RequestOnly, ctx: Owner, request: Request) -> dict:
    return feedback(request).retry(ctx, session_id, body.request_id)


@router.post("/scores/{score_id}/dispute")
def dispute_score(score_id: str, body: Dispute, ctx: Owner, request: Request) -> dict:
    return feedback(request).dispute_score(ctx, score_id, body.reason, body.request_id)


def readiness(request: Request) -> InterviewReadiness:
    return request.app.state.services.interview_readiness


class AcceptSuggestion(BaseModel):
    review_id: str
    # With a goal it becomes a commitment toward it; without one, a to-do.
    goal_id: str | None = None
    request_id: str = RequestId


@router.get("/readiness")
def get_readiness(ctx: Owner, request: Request) -> dict:
    return readiness(request).overview(ctx)


class ScoreCheck(BaseModel):
    score: int = Field(ge=1, le=4)
    request_id: str = RequestId


@router.get("/calibration")
def get_calibration(ctx: Owner, request: Request, limit: int = 10) -> dict:
    """The judge's agreement with his own scores, and scores he could check next (blind)."""
    r = readiness(request)
    return {**r.calibration(ctx), "to_check": r.to_check(ctx, limit)}


@router.post("/scores/{score_id}/check")
def check_score(score_id: str, body: ScoreCheck, ctx: Owner, request: Request) -> dict:
    return readiness(request).check(ctx, score_id, body.score, body.request_id)


@router.post("/suggestions/accept", status_code=201)
def accept_suggestion(body: AcceptSuggestion, ctx: Owner, request: Request) -> dict:
    return readiness(request).accept(ctx, body.review_id, body.goal_id, body.request_id)
