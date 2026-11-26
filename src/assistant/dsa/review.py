"""Queue a model review of an immutable DSA code submission. The source is never executed."""

import json
import re
import sqlite3
import uuid

from assistant.agent.jobs import call_policy
from assistant.conversations.service import _insert_message
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.receipts import apply_once
from assistant.dsa.problems import problem_json
from assistant.dsa.sessions import MAX_CODE, DsaSessions, _owned, problem_markdown
from assistant.jobs.handlers import JobRuntime
from assistant.jobs.service import Job, queue_in
from assistant.usage.service import StudySessions

REVIEW_JOB = "dsa.code_review"
GUESS_JOB = "dsa.code_guess"
CLUES = {
    "boundary": "Try a valid input at the smallest or largest allowed size.",
    "duplicates": "Consider what your code assumes when a value appears more than once.",
    "order": "Consider whether rearranging the same values changes how the code behaves.",
    "sign": "Check how the code treats values on either side of zero, if allowed.",
    "arithmetic": "Trace the arithmetic for values near the allowed limits.",
    "state_update": "Trace when the code updates the value it eventually returns.",
    "general": "Make a small valid input and trace how your code handles it.",
}


def _review_row(conn, owner_id: str, session_id: str, job_id: str | None = None):
    return conn.execute(
        "SELECT j.*, e.id AS code_id, e.detail AS review_code, e.data_json AS review_data"
        " FROM jobs j"
        " JOIN dsa_events e ON e.id = json_extract(j.payload_json, '$.code_event_id')"
        " AND e.owner_id = j.owner_id AND e.session_id = ? AND e.kind = 'code'"
        " WHERE j.owner_id = ? AND j.kind = ? AND (? IS NULL OR j.id = ?)"
        " ORDER BY j.rowid DESC LIMIT 1",
        (session_id, owner_id, REVIEW_JOB, job_id, job_id),
    ).fetchone()


def get_review(sessions: DsaSessions, ctx: OwnerContext, session_id: str, job_id=None) -> dict:
    with sessions.db.read() as conn:
        _owned(conn, ctx, session_id)
        row = _review_row(conn, ctx.owner_id, session_id, job_id)
        guesses = _guesses(conn, ctx, row) if row else []
    if row is None:
        if job_id is not None:
            raise DomainError("not_found", "That AI review was not found.")
        return {"review": None}
    job = Job.from_row(row)
    data = json.loads(row["review_data"])
    report = data.get("ai_review")
    level = data.get("ai_reveal", 0)
    case = _mismatch(report)
    message = (job.result or {}).get("message")
    error_code = (job.error or {}).get("code")
    if job.state in {"failed", "needs_reconciliation"} and error_code == "timeout":
        message = "The AI review timed out. Your code is saved. Submit again to retry."
    return {"review": {
        "id": job.id,
        "state": job.state,
        "code": row["review_code"],
        "report": report if level >= 4 else None,
        "guided": None if report is None else {
            "verdict": report["verdict"], "has_case": case is not None, "level": level,
            "clue": CLUES.get(report.get("clue"), CLUES["general"])
            if case and level >= 1 else None,
            "input": case["input"] if case and level >= 2 else None,
            "trace": {key: case[key] for key in ("expected", "predicted", "why")}
            if case and level >= 3 else None,
            "earlier_help": _prior_help(data),
            "guesses": guesses,
        },
        "message": message,
    }}  # fmt: skip


def _mismatch(report):
    return (
        next((case for case in report["cases"] if case["outcome"] == "mismatch"), None)
        if report
        else None
    )


def _prior_help(data):
    return data.get("ai_earlier_help", "ai_reveal" not in data)


def _guesses(conn, ctx, row):
    data = json.loads(row["review_data"])
    guesses = data.get("ai_guesses", [])
    result = []
    for guess in guesses:
        job = conn.execute(
            "SELECT state, result_json FROM jobs WHERE id = ? AND owner_id = ? AND kind = ?",
            (guess["id"], ctx.owner_id, GUESS_JOB),
        ).fetchone()
        verdict = json.loads(job["result_json"] or "{}").get("verdict") if job else None
        result.append({**guess, "state": job["state"] if job else "failed", "verdict": verdict})
    return result


def _update_data(conn, row, key, value):
    conn.execute(
        "UPDATE dsa_events SET data_json = json_set(data_json, ?, json(?)) WHERE id = ?",
        (f"$.{key}", json.dumps(value), row["code_id"]),
    )


def _current_review(conn, ctx, session_id, review_id):
    session = _owned(conn, ctx, session_id)
    row = _review_row(conn, ctx.owner_id, session_id)
    if row is None or row["id"] != review_id:
        raise DomainError("conflict", "This review is no longer current. Refresh the editor.")
    report = json.loads(row["review_data"]).get("ai_review")
    if not report or row["state"] != "succeeded":
        raise DomainError("conflict", "Wait for the review to finish.")
    return session, row, report


def _record_chat(conn, ctx, session, study_id, request_id, text, clock):
    thread_id = session["thread_id"]
    if conn.execute(
        "SELECT 1 FROM turns WHERE thread_id = ? AND state = 'running'", (thread_id,)
    ).fetchone():
        raise DomainError("conflict", "Wait for the tutor reply before submitting to chat.")
    turn_id, message_id = uuid.uuid4().hex, uuid.uuid4().hex
    now = stamp(clock.now())
    conn.execute(
        "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, mode,"
        " state, study_session_id, user_message_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, 'dsa_tutor', 'chat', 'completed', ?, ?, ?)",
        (turn_id, ctx.owner_id, thread_id, session["workspace_id"], request_id,
         study_id, message_id, now),
    )  # fmt: skip
    _insert_message(conn, ctx, thread_id, turn_id, message_id, "user", text, "complete", None, now)


def reveal_review(sessions, ctx, session_id, review_id, level, request_id):
    def mutation(conn):
        _, row, report = _current_review(conn, ctx, session_id, review_id)
        previous = json.loads(row["review_data"]).get("ai_reveal", 0)
        if level != 4 and (_mismatch(report) is None or level > previous + 1):
            raise DomainError("conflict", "Reveal one step at a time.")
        if level > previous:
            _update_data(conn, row, "ai_reveal", level)
        return {"review_id": review_id}

    with sessions.db.write() as conn:
        apply_once(conn, ctx, request_id, "dsa.reveal", {
            "session_id": session_id, "review_id": review_id, "level": level,
        }, mutation, sessions.clock)  # fmt: skip
    return get_review(sessions, ctx, session_id, review_id)


def queue_guess(sessions, ctx, session_id, review_id, answer, request_id):
    answer = answer.strip()
    if not answer:
        raise DomainError("invalid", "Enter an input or describe your predicted failing case.")
    with sessions.db.read() as conn:
        _owned(conn, ctx, session_id)
    study_id = StudySessions(sessions.db, sessions.clock).current(ctx)

    def mutation(conn):
        session, row, report = _current_review(conn, ctx, session_id, review_id)
        if session["state"] != "active" or session["mode"] != "tutor" or _mismatch(report) is None:
            raise DomainError("conflict", "There is no active counterexample to investigate.")
        data = json.loads(row["review_data"])
        guesses = data.get("ai_guesses", [])
        if any(guess["state"] in {"queued", "running"} for guess in _guesses(conn, ctx, row)):
            raise DomainError("conflict", "Wait for the current guess to be assessed.")
        _record_chat(conn, ctx, session, study_id, f"dsa:guess:{request_id}",
                     f"My candidate case:\n\n{answer}", sessions.clock)  # fmt: skip
        job_id = queue_in(conn, ctx, stamp(sessions.clock.now()), session["workspace_id"],
            GUESS_JOB, {"session_id": session_id, "code_event_id": row["code_id"],
                        "review_id": review_id, "thread_id": session["thread_id"]},
            f"dsa:guess:{request_id}", input_revision=str(row["code_id"]),
            study_session_id=study_id,
        )  # fmt: skip
        _update_data(conn, row, "ai_guesses", [*guesses, {
            "id": job_id, "answer": answer, "level": data.get("ai_reveal", 0),
            "earlier_help": _prior_help(data),
        }])  # fmt: skip
        return {"review_id": review_id}

    with sessions.db.write() as conn:
        apply_once(conn, ctx, request_id, "dsa.guess", {
            "session_id": session_id, "review_id": review_id, "answer": answer,
        }, mutation, sessions.clock)  # fmt: skip
    return get_review(sessions, ctx, session_id, review_id)


def queue_review(
    sessions: DsaSessions, ctx: OwnerContext, session_id: str, code: str, request_id: str
) -> dict:
    if not code.strip() or len(code) > MAX_CODE:
        raise DomainError("invalid", f"Enter code up to {MAX_CODE:,} characters.")
    with sessions.db.read() as conn:
        _owned(conn, ctx, session_id)
    study_session_id = StudySessions(sessions.db, sessions.clock).current(ctx)

    def mutation(conn: sqlite3.Connection) -> dict:
        session = _owned(conn, ctx, session_id)
        if session["state"] != "active" or session["mode"] != "tutor" or session["pen_paper"]:
            raise DomainError("conflict", "AI code review requires an active coding tutor session.")
        latest = _review_row(conn, ctx.owner_id, session_id)
        if latest is not None:
            if latest["state"] in {"queued", "running"}:
                if latest["review_code"] == code:
                    return {"job_id": latest["id"]}
                raise DomainError(
                    "conflict", "Wait for the current code review before starting another."
                )
            if latest["review_code"] == code and json.loads(latest["review_data"]).get("ai_review"):
                return {"job_id": latest["id"]}
        earlier = conn.execute(
            "SELECT 1 FROM dsa_events WHERE session_id = ?"
            " AND (json_extract(data_json, '$.ai_reveal') > 0"
            " OR (json_type(data_json, '$.ai_review') IS NOT NULL"
            " AND json_type(data_json, '$.ai_reveal') IS NULL)) LIMIT 1", (session_id,),
        ).fetchone()  # fmt: skip
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", code)), default=0))
        _record_chat(conn, ctx, session, study_session_id, f"dsa:review:{request_id}",
                     f"Submitted code\n\n{fence}{session['language']}\n{code}\n{fence}",
                     sessions.clock)  # fmt: skip
        sessions._event(conn, ctx, session, "code", detail=code, data={
            "ai_reveal": 0, "ai_earlier_help": bool(earlier),
        })  # fmt: skip
        code_id = conn.execute(
            "SELECT MAX(id) FROM dsa_events WHERE session_id = ? AND kind = 'code'", (session_id,)
        ).fetchone()[0]
        job_id = queue_in(
            conn, ctx, stamp(sessions.clock.now()), session["workspace_id"], REVIEW_JOB,
            {"session_id": session_id, "code_event_id": code_id, "thread_id": session["thread_id"]},
            f"dsa:review:{request_id}",
            input_revision=str(code_id), study_session_id=study_session_id,
        )  # fmt: skip
        return {"job_id": job_id}

    with sessions.db.write() as conn:
        receipt = apply_once(
            conn, ctx, request_id, REVIEW_JOB, {"session_id": session_id, "code": code},
            mutation, sessions.clock,
        )  # fmt: skip
    return get_review(sessions, ctx, session_id, receipt["job_id"])


def _submission(conn, job: Job):
    return conn.execute(
        "SELECT e.id, e.detail, e.data_json, s.problem_id, s.language FROM dsa_events e"
        " JOIN dsa_sessions s ON s.id = e.session_id AND s.owner_id = e.owner_id"
        " WHERE e.id = ? AND e.session_id = ? AND e.owner_id = ? AND s.workspace_id = ?"
        " AND e.kind = 'code' AND s.mode = 'tutor'",
        (job.payload["code_event_id"], job.payload["session_id"], job.owner_id, job.workspace_id),
    ).fetchone()


def review_revision(job: Job):
    def revision(conn):
        found = _submission(conn, job)
        return str(found["id"]) if found else None

    return revision


async def run_review(job: Job, runtime: JobRuntime) -> dict:
    with runtime.service.db.read() as conn:
        submission = _submission(conn, job)
        if submission is None:
            return {"state": "unavailable", "message": "The submitted code was removed."}
        problem_row = conn.execute(
            "SELECT * FROM dsa_problems WHERE id = ? AND owner_id = ?",
            (submission["problem_id"], job.owner_id),
        ).fetchone()
        if problem_row is None:
            return {"state": "unavailable", "message": "The practice problem was removed."}
        problem = problem_json(conn, problem_row)
    if problem["origin"] == "memory":
        return {"state": "unavailable", "message": "Open or paste the full problem for AI review."}
    code = submission["detail"]
    line_count = code.count("\n") + 1
    example_count = len(problem["examples"])
    message = json.dumps({
        "problem": problem_markdown(problem), "language": submission["language"], "code": code,
        "line_count": line_count, "example_count": example_count,
    }, ensure_ascii=False)  # fmt: skip
    try:
        result = await call_policy(
            job,
            runtime,
            "dsa_code_review",
            message,
            inputs={"example_count": example_count},
        )
    except DomainError as exc:
        return {"state": "unavailable", "message": exc.message}
    if result is None:
        return {"state": "unavailable", "message": "Set up a live grading model for AI review."}
    for issue in result.data["issues"]:
        if issue["line"] > line_count:
            issue["line"] = 0
    for case in result.data["cases"]:
        if case["example"]:
            example = problem["examples"][case["example"] - 1]
            case["input"] = example["input"] or case["input"]
            case["expected"] = example["output"] or case["expected"]
    return {"state": "ready", "report": result.data}


def publish_review(job: Job, result: dict):
    def publish(conn):
        # Keep review text with the submission so thread deletion and data export include it.
        # The queue retains only bookkeeping after publication commits.
        report = result.pop("report", None)
        if report is not None:
            conn.execute(
                "UPDATE dsa_events SET data_json = json_set(data_json, '$.ai_review', json(?))"
                " WHERE id = ? AND owner_id = ?",
                (json.dumps(report), job.payload["code_event_id"], job.owner_id),
            )

    return publish


async def run_guess(job: Job, runtime: JobRuntime) -> dict:
    with runtime.service.db.read() as conn:
        submission = _submission(conn, job)
        if not submission:
            return {"verdict": "unassessed"}
        row = conn.execute(
            "SELECT * FROM dsa_problems WHERE id = ? AND owner_id = ?",
            (submission["problem_id"], job.owner_id),
        ).fetchone()
        if not row:
            return {"verdict": "unassessed"}
        problem = problem_json(conn, row)
        guesses = json.loads(submission["data_json"]).get("ai_guesses", [])
        guess = next((item for item in guesses if item["id"] == job.id), None)
    if not guess:
        return {"verdict": "unassessed"}
    message = json.dumps({
        "problem": problem_markdown(problem), "code": submission["detail"],
        "language": submission["language"], "user_guess": guess["answer"],
    }, ensure_ascii=False)  # fmt: skip
    try:
        result = await call_policy(job, runtime, "dsa_code_guess", message)
    except DomainError:
        return {"verdict": "unassessed"}
    return result.data if result else {"verdict": "unassessed"}


def publish_guess(job: Job, result: dict):
    def publish(conn):
        feedback = result.pop("feedback", None)
        submission = _submission(conn, job)
        if not feedback or not submission:
            return
        guesses = json.loads(submission["data_json"]).get("ai_guesses", [])
        for item in guesses:
            if item["id"] == job.id:
                item["feedback"] = feedback
                item["assessment"] = result["verdict"]
        _update_data(conn, {"code_id": submission["id"]}, "ai_guesses", guesses)

    return publish
