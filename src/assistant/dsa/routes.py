"""DSA practice routes: opening problems, sessions and what the owner records in them, the
problem log, habits and re-solve dates."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.core.contracts import DomainError
from assistant.dsa.review import get_review, queue_guess, queue_review, reveal_review
from assistant.dsa.sessions import (
    CASE_RESULTS,
    GUIDANCE,
    LANGUAGES,
    MODES,
    OWNER_VERDICTS,
    STYLES,
    habit_patterns,
    revisits_due,
)
from assistant.dsa.starter import get_starter, queue_starter
from assistant.identity.routes import Owner

router = APIRouter()
RequestId = Field(min_length=1, max_length=128)


class Open(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str = Field(min_length=1, max_length=300)


class Paste(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=60_000)
    title: str = Field(default="", max_length=300)
    number: int | None = Field(default=None, ge=1, le=99_999)
    url: str | None = Field(default=None, max_length=2_000)


class Memory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    number: int | None = Field(default=None, ge=1, le=99_999)


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str = Field(min_length=1, max_length=64)
    problem_id: str = Field(min_length=1, max_length=64)
    mode: Literal[MODES] = "tutor"  # type: ignore[valid-type]
    style: Literal[STYLES] = "live"  # type: ignore[valid-type]
    guidance: Literal[GUIDANCE] = "ask_first"  # type: ignore[valid-type]
    pen_paper: bool = False
    language: Literal[LANGUAGES] = "java"  # type: ignore[valid-type]
    timebox_minutes: int | None = Field(default=None, ge=5, le=180)
    request_id: str = RequestId


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4_000)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)


class Code(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(default="", max_length=12_000)
    verdict: Literal[OWNER_VERDICTS] | None = None  # type: ignore[valid-type]
    failing_input: str = Field(default="", max_length=500)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)


class CaseReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: Literal[CASE_RESULTS]  # type: ignore[valid-type]
    actual: str = Field(default="", max_length=500)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)


class CodeReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=12_000)
    request_id: str = RequestId


class CodeReveal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: int = Field(ge=1, le=4)
    request_id: str = RequestId


class CodeGuess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=1600)
    request_id: str = RequestId


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["skip", "back"]
    step: int | None = Field(default=None, ge=1, le=11)
    expected_step: int | None = Field(default=None, ge=1, le=11)
    expected_event_id: int | None = Field(default=None, ge=0)
    request_id: str | None = Field(default=None, min_length=1, max_length=128)


class End(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = RequestId


def dsa(request: Request):
    return request.app.state.services.dsa


# Problems


@router.get("/dsa/problems")
def list_problems(ctx: Owner, request: Request) -> dict:
    return {"items": dsa(request).problems.list(ctx)}


@router.post("/dsa/problems/open")
async def open_problem(body: Open, ctx: Owner, request: Request) -> dict:
    """The problem, or {found: false, failure: {reason, message, ways, url, memory}}."""
    return await dsa(request).problems.open(ctx, body.ref)


@router.post("/dsa/problems/paste", status_code=201)
def paste_problem(body: Paste, ctx: Owner, request: Request) -> dict:
    return dsa(request).problems.paste(
        ctx, body.text, title=body.title, number=body.number, url=body.url
    )


@router.post("/dsa/problems/memory", status_code=201)
def memory_problem(body: Memory, ctx: Owner, request: Request) -> dict:
    return dsa(request).problems.from_memory(ctx, title=body.title, number=body.number)


@router.get("/dsa/problems/{problem_id}")
def get_problem(problem_id: str, ctx: Owner, request: Request) -> dict:
    return dsa(request).problems.get(ctx, problem_id)


@router.post("/dsa/problems/{problem_id}/brief", status_code=202)
def retry_brief(problem_id: str, ctx: Owner, request: Request) -> dict:
    problem = dsa(request).problems.get(ctx, problem_id)
    if problem["brief_state"] in ("ready", "pending"):
        raise DomainError("conflict", "The answer key is ready or on its way.")
    dsa(request).problems.request_brief(ctx, problem_id)
    return dsa(request).problems.get(ctx, problem_id)


# Sessions


@router.post("/dsa/sessions", status_code=201)
def start_session(body: Start, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.start(
        ctx,
        body.workspace_id,
        body.problem_id,
        mode=body.mode,
        style=body.style,
        guidance=body.guidance,
        pen_paper=body.pen_paper,
        language=body.language,
        timebox_minutes=body.timebox_minutes,
        request_id=body.request_id,
    )


@router.get("/dsa/sessions/{session_id}")
def get_session(session_id: str, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.get(ctx, session_id)


@router.get("/dsa/threads/{thread_id}/session")
def session_for_thread(thread_id: str, ctx: Owner, request: Request) -> dict:
    row = dsa(request).sessions.for_thread(ctx, thread_id)
    if row is None:
        raise DomainError("not_found", "That thread has no practice session.")
    return dsa(request).sessions.get(ctx, row["id"])


@router.post("/dsa/sessions/{session_id}/notes")
def add_note(session_id: str, body: Note, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.add_note(ctx, session_id, body.text, request_id=body.request_id)


@router.post("/dsa/sessions/{session_id}/code")
def add_code(session_id: str, body: Code, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.add_code(
        ctx,
        session_id,
        code=body.code,
        verdict=body.verdict,
        failing_input=body.failing_input,
        request_id=body.request_id,
    )


@router.get("/dsa/sessions/{session_id}/code-review")
def latest_code_review(session_id: str, ctx: Owner, request: Request) -> dict:
    return get_review(dsa(request).sessions, ctx, session_id)


@router.post("/dsa/sessions/{session_id}/code-review", status_code=202)
def start_code_review(session_id: str, body: CodeReview, ctx: Owner, request: Request) -> dict:
    return queue_review(dsa(request).sessions, ctx, session_id, body.code, body.request_id)


@router.post("/dsa/sessions/{session_id}/code-review/{review_id}/reveal")
def reveal_code_review(
    session_id: str, review_id: str, body: CodeReveal, ctx: Owner, request: Request
) -> dict:
    return reveal_review(
        dsa(request).sessions, ctx, session_id, review_id, body.level, body.request_id
    )


@router.post("/dsa/sessions/{session_id}/code-review/{review_id}/guess", status_code=202)
def guess_code_review(
    session_id: str, review_id: str, body: CodeGuess, ctx: Owner, request: Request
) -> dict:
    return queue_guess(
        dsa(request).sessions, ctx, session_id, review_id, body.answer, body.request_id
    )


@router.get("/dsa/sessions/{session_id}/starter-code")
def read_starter_code(session_id: str, ctx: Owner, request: Request) -> dict:
    return get_starter(dsa(request).sessions, ctx, session_id)


@router.post("/dsa/sessions/{session_id}/starter-code", status_code=202)
def prepare_starter_code(session_id: str, body: End, ctx: Owner, request: Request) -> dict:
    return queue_starter(dsa(request).sessions, ctx, session_id, body.request_id)


@router.post("/dsa/sessions/{session_id}/cases/{case_id}")
def report_case(
    session_id: str, case_id: str, body: CaseReport, ctx: Owner, request: Request
) -> dict:
    return dsa(request).sessions.report_case(
        ctx, session_id, case_id, body.result, body.actual, request_id=body.request_id
    )


@router.post("/dsa/sessions/{session_id}/step")
def move_step(session_id: str, body: Move, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.move(
        ctx,
        session_id,
        body.action,
        body.step,
        expected_step=body.expected_step,
        expected_event_id=body.expected_event_id,
        request_id=body.request_id,
    )


@router.post("/dsa/sessions/{session_id}/end")
def end_session(session_id: str, body: End, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.end(ctx, session_id, body.request_id)


@router.post("/dsa/sessions/{session_id}/recap", status_code=202)
def retry_recap(session_id: str, ctx: Owner, request: Request) -> dict:
    return dsa(request).sessions.retry_recap(ctx, session_id)


# Looking back


@router.get("/dsa/log")
def problem_log(ctx: Owner, request: Request, limit: int = 50) -> dict:
    return {"items": dsa(request).sessions.log(ctx, limit)}


@router.get("/dsa/habits")
def habits(ctx: Owner, request: Request) -> dict:
    with dsa(request).sessions.db.read() as conn:
        return {"items": habit_patterns(conn, ctx)}


@router.get("/dsa/revisits")
def revisits(ctx: Owner, request: Request, due: bool = True) -> dict:
    """Due re-solves (at most one, for Today), or with due=false every waiting one."""
    sessions = dsa(request).sessions
    with sessions.db.read() as conn:
        zone = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[
            0
        ]
        today = sessions.clock.local_date(zone)
        if due:
            return {"items": revisits_due(conn, ctx, today)}
        return {"items": revisits_due(conn, ctx, today.replace(year=today.year + 10), limit=200)}


@router.post("/dsa/revisits/{revisit_id}/dismiss")
def dismiss_revisit(revisit_id: str, ctx: Owner, request: Request) -> dict:
    sessions = dsa(request).sessions
    with sessions.db.write() as conn:
        changed = conn.execute(
            "UPDATE dsa_revisits SET state = 'dismissed' WHERE id = ? AND owner_id = ?"
            " AND state = 'active'",
            (revisit_id, ctx.owner_id),
        ).rowcount
    if not changed:
        raise DomainError("not_found", "That re-solve was not found.")
    return {"dismissed": revisit_id}
