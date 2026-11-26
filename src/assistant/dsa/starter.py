"""Generate an empty editor template from a structured method signature."""

import json
import re

from assistant.agent.jobs import call_policy
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.dsa.problems import problem_json
from assistant.dsa.sessions import _owned, problem_markdown
from assistant.jobs.service import Job, queue_in
from assistant.usage.service import StudySessions

STARTER_JOB = "dsa.starter"
IDENTIFIER = re.compile(r"[a-zA-Z_$][a-zA-Z0-9_$]*")
TYPE = re.compile(r"[a-zA-Z_$][a-zA-Z0-9_$.<>,?\[\] |&]*")
RESERVED = set(
    (
        "class interface enum public private void int double boolean return const let function"
        " var new default if for while static import export null true false"
    ).split()
)


def render_signature(language, shape):
    names = [shape["method"], *(item["name"] for item in shape["parameters"])]
    types = [shape["returns"], *(item["type"] for item in shape["parameters"])]
    if any(not IDENTIFIER.fullmatch(name) or name in RESERVED for name in names):
        raise ValueError("The generated signature uses an invalid identifier.")
    if len(set(names[1:])) != len(names[1:]) or any(not TYPE.fullmatch(t) for t in types):
        raise ValueError("The generated signature uses invalid parameter declarations.")
    name, returns = shape["method"], shape["returns"]
    if language == "java":
        params = ", ".join(f"{p['type']} {p['name']}" for p in shape["parameters"])
        return (
            f"class Solution {{\n    public {returns} {name}({params}) {{\n"
            "        // Write your solution here.\n    }\n}"
        )
    params = ", ".join(f"{p['name']}: {p['type']}" for p in shape["parameters"])
    return f"function {name}({params}): {returns} {{\n    // Write your solution here.\n}}"


def _latest(conn, ctx, session_id):
    return conn.execute(
        "SELECT * FROM jobs WHERE owner_id = ? AND kind = ?"
        " AND json_extract(payload_json, '$.session_id') = ? ORDER BY rowid DESC LIMIT 1",
        (ctx.owner_id, STARTER_JOB, session_id),
    ).fetchone()


def get_starter(sessions, ctx, session_id):
    with sessions.db.read() as conn:
        _owned(conn, ctx, session_id)
        row = _latest(conn, ctx, session_id)
    if not row:
        return {"starter": None}
    job = Job.from_row(row)
    return {"starter": {"id": job.id, "state": job.state, **(job.result or {})}}


def queue_starter(sessions, ctx, session_id, request_id):
    with sessions.db.read() as conn:
        _owned(conn, ctx, session_id)
    study_id = StudySessions(sessions.db, sessions.clock).current(ctx)

    def mutation(conn):
        session = _owned(conn, ctx, session_id)
        if (
            session["mode"] != "tutor"
            or session["state"] != "active"
            or session["pen_paper"]
            or session["language"] not in {"java", "typescript"}
        ):
            raise DomainError(
                "conflict", "Starter generation is available for Java and TypeScript tutoring."
            )
        prior = _latest(conn, ctx, session_id)
        if prior and (
            prior["state"] in {"queued", "running"}
            or (Job.from_row(prior).result or {}).get("code")
        ):
            return {"job_id": prior["id"]}
        job_id = queue_in(conn, ctx, stamp(sessions.clock.now()), session["workspace_id"],
            STARTER_JOB, {"session_id": session_id, "thread_id": session["thread_id"]},
            f"dsa:starter:{request_id}", study_session_id=study_id,
        )  # fmt: skip
        return {"job_id": job_id}

    with sessions.db.write() as conn:
        apply_once(
            conn, ctx, request_id, STARTER_JOB, {"session_id": session_id}, mutation, sessions.clock
        )
    return get_starter(sessions, ctx, session_id)


async def run_starter(job, runtime):
    with runtime.service.db.read() as conn:
        session = conn.execute(
            "SELECT * FROM dsa_sessions WHERE id = ? AND owner_id = ? AND workspace_id = ?",
            (job.payload["session_id"], job.owner_id, job.workspace_id),
        ).fetchone()
        if not session:
            return {"message": "The practice session was removed."}
        row = conn.execute(
            "SELECT * FROM dsa_problems WHERE id = ? AND owner_id = ?",
            (session["problem_id"], job.owner_id),
        ).fetchone()
        if not row:
            return {"message": "The practice problem was removed."}
        problem = problem_json(conn, row)
    language = session["language"]
    if official := problem["starter"].get(language):
        return {"code": official, "origin": "problem"}
    message = json.dumps({"language": language, "problem": problem_markdown(problem)})
    try:
        result = await call_policy(job, runtime, "dsa_starter", message)
        if result:
            return {"code": render_signature(language, result.data), "origin": "generated"}
    except (DomainError, ValueError) as exc:
        return {"message": str(exc)}
    return {
        "message": "Set up a grading model to generate starter code, or write your own signature."
    }
