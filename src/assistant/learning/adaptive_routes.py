"""V3 adaptive learning routes: misconceptions and exercises. Bodies carry the request ID."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from assistant.identity.routes import Owner
from assistant.learning.exercises import Exercises
from assistant.learning.misconceptions import Misconceptions
from assistant.learning.revisions import Revisions
from assistant.learning.workshops import Workshops

RequestId = Field(min_length=1, max_length=128)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewMisconception(Body):
    statement: str
    topic: str = ""
    request_id: str = RequestId


class MisconceptionChanges(Body):
    statement: str | None = None
    topic: str | None = None
    request_id: str = RequestId


class MisconceptionDecision(Body):
    action: Literal["accept", "dismiss", "resolve", "reopen"]
    request_id: str = RequestId


class Merge(Body):
    other_id: str
    request_id: str = RequestId


class Scan(Body):
    request_id: str = RequestId


class NewExercise(Body):
    teach_back: bool = False
    request_id: str = RequestId


class Answer(Body):
    answer: str
    hints_used: int = Field(default=0, ge=0, le=1)
    request_id: str = RequestId


class SelfGrade(Body):
    result: Literal["correct", "partly", "wrong"]
    request_id: str = RequestId


class Revise(Body):
    answer: str
    hints_used: int = Field(default=0, ge=0, le=50)
    request_id: str = RequestId


class AskRewrite(Body):
    asked: bool = False
    request_id: str = RequestId


class StepFile(Body):
    path: str
    purpose: str = ""


class NewStep(Body):
    title: str
    task: str
    checks: list[str]
    # Files to create in his editor (IDE link); optional.
    files: list[StepFile] | None = None


class NewWorkshop(Body):
    title: str
    brief: str = ""
    steps: list[NewStep] | None = None
    request_id: str = RequestId


class Submit(Body):
    content: str
    kind: Literal["paste", "file", "diff"] = "paste"
    filename: str | None = None
    request_id: str = RequestId


class SelfCheck(Body):
    met: list[bool]
    request_id: str = RequestId


def workshops(request: Request) -> Workshops:
    return request.app.state.services.workshops


def revisions(request: Request) -> Revisions:
    return request.app.state.services.revisions


def misconceptions(request: Request) -> Misconceptions:
    return request.app.state.services.misconceptions


def exercises(request: Request) -> Exercises:
    return request.app.state.services.exercises


router = APIRouter()


@router.get("/workspaces/{workspace_id}/misconceptions")
def list_misconceptions(
    workspace_id: str, ctx: Owner, request: Request, state: str | None = None
) -> dict:
    return {"items": misconceptions(request).list(ctx, workspace_id, state)}


@router.post("/workspaces/{workspace_id}/misconceptions", status_code=201)
def add_misconception(
    workspace_id: str, body: NewMisconception, ctx: Owner, request: Request
) -> dict:
    return misconceptions(request).create(
        ctx, workspace_id, body.statement, body.topic, body.request_id
    )


@router.post("/workspaces/{workspace_id}/misconceptions/scan", status_code=202)
def scan_misconceptions(workspace_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    job = misconceptions(request).scan(ctx, workspace_id, body.request_id)
    return {"job": job.to_json() if job else None}


@router.get("/misconceptions/{misconception_id}")
def get_misconception(misconception_id: str, ctx: Owner, request: Request) -> dict:
    return misconceptions(request).get(ctx, misconception_id)


@router.patch("/misconceptions/{misconception_id}")
def change_misconception(
    misconception_id: str, body: MisconceptionChanges, ctx: Owner, request: Request
) -> dict:
    return misconceptions(request).update(
        ctx, misconception_id, body.request_id, statement=body.statement, topic=body.topic
    )


@router.post("/misconceptions/{misconception_id}/decide")
def decide_misconception(
    misconception_id: str, body: MisconceptionDecision, ctx: Owner, request: Request
) -> dict:
    return misconceptions(request).decide(ctx, misconception_id, body.action, body.request_id)


@router.post("/misconceptions/{misconception_id}/merge")
def merge_misconceptions(misconception_id: str, body: Merge, ctx: Owner, request: Request) -> dict:
    return misconceptions(request).merge(ctx, misconception_id, body.other_id, body.request_id)


@router.post("/misconceptions/{misconception_id}/exercises", status_code=201)
def misconception_exercise(
    misconception_id: str, body: NewExercise, ctx: Owner, request: Request
) -> dict:
    return exercises(request).request(
        ctx, "misconception", misconception_id, body.request_id, teach_back=body.teach_back
    )


@router.post("/recall-items/{item_id}/exercises", status_code=201)
def recall_exercise(item_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return exercises(request).request(ctx, "recall_item", item_id, body.request_id)


@router.get("/workspaces/{workspace_id}/exercises")
def list_exercises(
    workspace_id: str,
    ctx: Owner,
    request: Request,
    misconception_id: str | None = None,
    recall_item_id: str | None = None,
) -> dict:
    items = exercises(request).list(
        ctx, workspace_id, misconception_id=misconception_id, recall_item_id=recall_item_id
    )
    return {"items": items}


@router.get("/exercises/{exercise_id}")
def get_exercise(exercise_id: str, ctx: Owner, request: Request) -> dict:
    return exercises(request).get(ctx, exercise_id)


@router.post("/exercises/{exercise_id}/answer")
def answer_exercise(exercise_id: str, body: Answer, ctx: Owner, request: Request) -> dict:
    return exercises(request).answer(
        ctx, exercise_id, body.answer, body.hints_used, body.request_id
    )


@router.post("/exercises/{exercise_id}/self-grade")
def self_grade_exercise(exercise_id: str, body: SelfGrade, ctx: Owner, request: Request) -> dict:
    return exercises(request).self_grade(ctx, exercise_id, body.result, body.request_id)


@router.post("/exercises/{exercise_id}/retry")
def retry_exercise(exercise_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return exercises(request).retry(ctx, exercise_id, body.request_id)


@router.post("/exercises/{exercise_id}/retire")
def retire_exercise(exercise_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return exercises(request).retire(ctx, exercise_id, body.request_id)


@router.post("/attempts/{attempt_id}/revisions", status_code=201)
def revise_attempt(attempt_id: str, body: Revise, ctx: Owner, request: Request) -> dict:
    return revisions(request).revise(ctx, attempt_id, body.answer, body.hints_used, body.request_id)


@router.post("/attempts/{attempt_id}/rewrite", status_code=202)
def ask_rewrite(attempt_id: str, body: AskRewrite, ctx: Owner, request: Request) -> dict:
    return {
        "rewrite": revisions(request).request_rewrite(ctx, attempt_id, body.asked, body.request_id)
    }


@router.get("/attempts/{attempt_id}/rewrite")
def get_rewrite(attempt_id: str, ctx: Owner, request: Request) -> dict:
    return {"rewrite": revisions(request).rewrite(ctx, attempt_id)}


@router.get("/workspaces/{workspace_id}/workshops")
def list_workshops(workspace_id: str, ctx: Owner, request: Request) -> dict:
    return {"items": workshops(request).list(ctx, workspace_id)}


@router.post("/workspaces/{workspace_id}/workshops", status_code=201)
def create_workshop(workspace_id: str, body: NewWorkshop, ctx: Owner, request: Request) -> dict:
    steps = [step.model_dump() for step in body.steps] if body.steps is not None else None
    return workshops(request).create(
        ctx, workspace_id, body.request_id, title=body.title, brief=body.brief, steps=steps
    )


@router.get("/workshops/{workshop_id}")
def get_workshop(workshop_id: str, ctx: Owner, request: Request) -> dict:
    return workshops(request).get(ctx, workshop_id)


@router.post("/workshops/{workshop_id}/retry")
def retry_workshop(workshop_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return workshops(request).retry(ctx, workshop_id, body.request_id)


@router.post("/workshops/{workshop_id}/archive")
def archive_workshop(workshop_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return workshops(request).archive(ctx, workshop_id, body.request_id)


@router.post("/workshop-steps/{step_id}/hint")
def workshop_hint(step_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return workshops(request).hint(ctx, step_id, body.request_id)


@router.post("/workshop-steps/{step_id}/reference")
def workshop_reference(step_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return workshops(request).show_reference(ctx, step_id, body.request_id)


@router.post("/workshop-steps/{step_id}/submissions", status_code=201)
def submit_workshop_step(step_id: str, body: Submit, ctx: Owner, request: Request) -> dict:
    return workshops(request).submit(
        ctx, step_id, body.content, body.kind, body.request_id, body.filename
    )


@router.post("/workshop-submissions/{submission_id}/retry")
def retry_workshop_review(submission_id: str, body: Scan, ctx: Owner, request: Request) -> dict:
    return workshops(request).retry_review(ctx, submission_id, body.request_id)


@router.post("/workshop-submissions/{submission_id}/self-check")
def self_check_workshop(submission_id: str, body: SelfCheck, ctx: Owner, request: Request) -> dict:
    return workshops(request).self_check(ctx, submission_id, body.met, body.request_id)
