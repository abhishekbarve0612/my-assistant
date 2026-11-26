"""Background work for DSA practice: the answer key for a problem, and a session's recap.

The answer key (`dsa.brief`) is written once per problem by the dsa_brief policy; every
constraint it quotes must be in the problem, or it is rejected and never shown. Without a
model the problem still works: the budget and examples are exact, and the tutor works the
answer out as it goes.

The recap (`dsa.recap`) is always built from the session's events first (steps, hints and
their rungs, flags, suggested cases and what the owner found, the latest judgement of the
solution, reasoning and explanation). With a model, the dsa_recap policy adds a summary,
marks quoted from the owner's own words, and recall questions about the pattern, which are
proposed in the recall queue.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime

from assistant.agent.jobs import call_policy
from assistant.agent.policies import squash
from assistant.core.clock import FrozenClock, stamp
from assistant.core.contracts import DomainError
from assistant.dsa.budget import render
from assistant.dsa.problems import BRIEF_JOB, current_brief, problem_json
from assistant.dsa.review import (
    GUESS_JOB,
    REVIEW_JOB,
    publish_guess,
    publish_review,
    review_revision,
    run_guess,
    run_review,
)
from assistant.dsa.sessions import (
    RECAP_JOB,
    _events,
    facts,
    habit_patterns,
    owner_text,
    problem_markdown,
    render_brief,
)
from assistant.dsa.starter import STARTER_JOB, run_starter
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.learning.recall import insert_proposals

MAX_TRANSCRIPT = 24_000


# The answer key


async def _run_brief(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM dsa_problems WHERE id = ? AND owner_id = ?",
            (job.payload["problem_id"], job.owner_id),
        ).fetchone()
        if row is None:
            return {"gone": True}
        problem = problem_json(conn, row)
    memory = problem["origin"] == "memory"
    message = "\n\n".join(
        [
            f"Problem: LeetCode {problem['label']}"
            + (f" ({problem['difficulty']})" if problem.get("difficulty") else ""),
            "This problem came from memory: the text below is only a note." if memory else "",
            f"<problem>\n{problem_markdown(problem)}\n</problem>",
            "Complexity budget (computed exactly): " + render(problem["budget"]),
        ]
    )
    text = " ".join([problem["statement"], *problem["constraints"]])
    outcome = {"created_at": stamp(runtime.service.clock.now()), "problem_id": row["id"]}
    try:
        result = await call_policy(
            job, runtime, "dsa_brief", message, inputs={"text": squash(text), "memory": memory}
        )
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        return {**outcome, "state": "rejected", "problem": " ".join([refused.message, *problems])}
    if result is None:
        return {**outcome, "state": "no_model", "problem": None}
    return {**outcome, "state": "ready", "brief": result.data, "problem": None}


def _publish_brief(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        conn.execute(
            "INSERT INTO dsa_briefs (id, owner_id, problem_id, state, brief_json, problem,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex, job.owner_id, result["problem_id"], result["state"],
                json.dumps(result["brief"]) if result.get("brief") else None,
                (result.get("problem") or "")[:2_000] or None, result["created_at"],
            ),
        )  # fmt: skip

    return publish


# The recap


def _transcript(conn: sqlite3.Connection, thread_id: str) -> str:
    lines = [
        f"{'Owner' if r['role'] == 'user' else 'Assistant'}: {r['text']}"
        for r in conn.execute(
            "SELECT role, text FROM messages WHERE thread_id = ? ORDER BY ordinal", (thread_id,)
        )
    ]
    return "\n".join(lines)[-MAX_TRANSCRIPT:]


def _events_text(events: list[dict]) -> str:
    lines = []
    for e in events:
        if e["kind"] in ("step", "skip", "back"):
            missed = e["data"].get("missed")
            lines.append(
                f"step {e['step']} {e['kind']}"
                + (f" (missed {', '.join(missed)})" if missed else "")
            )
        elif e["kind"] == "hint":
            action = e["data"].get("statement_action")
            label = (
                f"statement {action.replace('_', ' ')}"
                if action
                else f"hint {e['category'].replace(':', ' ')}"
            )
            lines.append(f"{label}: {e['detail']}" if e["detail"] else label)
        elif e["kind"] in ("flag", "check"):
            lines.append(
                f"{e['kind']} {e['category']} {e['data'].get('verdict', '')}: {e['detail']}"
            )
        elif e["kind"] == "case":
            lines.append(f"suggested case {e['category']}: {e['data'].get('input')}")
        elif e["kind"] == "case_result":
            lines.append(f"case {e['category']} {e['detail']}")
        elif e["kind"] == "code" and e["data"].get("ai_review"):
            level = e["data"].get("ai_reveal", 0)
            count = len(e["data"].get("ai_guesses", []))
            lines.append(f"guided review: reveal level {level} of 4, {count} submitted guesses")
        elif e["kind"] == "verdict":
            lines.append(f"LeetCode verdict {e['category']}")
    return "\n".join(lines)


async def _run_recap(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM dsa_sessions WHERE id = ? AND owner_id = ?",
            (job.payload["session_id"], job.owner_id),
        ).fetchone()
        if row is None:
            return {"gone": True}
        found = facts(conn, row)
        problem = problem_json(
            conn,
            conn.execute(
                "SELECT * FROM dsa_problems WHERE id = ?", (row["problem_id"],)
            ).fetchone(),
        )
        _, brief = current_brief(conn, row["problem_id"])
        transcript = _transcript(conn, row["thread_id"])
        said = owner_text(conn, row["thread_id"])
        events = _events(conn, row["id"])
        habits = habit_patterns(conn, job.ctx)
    outcome = {
        "created_at": stamp(runtime.service.clock.now()),
        "session_id": row["id"],
        "workspace_id": row["workspace_id"],
        "facts": found,
        "habits": habits,
        "model": None,
        "state": "no_model",
        "problem": None,
    }
    if not said.strip():
        return outcome
    mode = "tutor" if row["mode"] == "tutor" else f"interview ({row['style']} style)"
    message = "\n\n".join(
        [
            f"Session: LeetCode {problem['label']}, {mode}"
            + (", pen and paper" if row["pen_paper"] else "")
            + ".",
            f"<problem>\n{problem_markdown(problem)}\n</problem>",
            f"Answer key:\n{render_brief(brief)}" if brief else "There was no answer key.",
            "What was recorded during the session:\n" + (_events_text(events) or "nothing"),
            "Transcript:\n" + transcript,
        ]
    )
    try:
        result = await call_policy(
            job, runtime, "dsa_recap", message, inputs={"owner_text": squash(said)}
        )
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        outcome["state"] = "rejected"
        outcome["problem"] = " ".join([refused.message, *problems])[:2_000]
        return outcome
    if result is not None:
        outcome["state"] = "ready"
        outcome["model"] = result.data
    return outcome


def _publish_recap(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        model = result["model"]
        clock = FrozenClock(datetime.fromisoformat(result["created_at"]))
        recall_ids = []
        if model and model["recall"]:
            recall_ids = insert_proposals(
                conn,
                job.ctx,
                clock,
                result["workspace_id"],
                model["recall"],
                {"kind": "dsa_session", "id": result["session_id"]},
            )
        recap = {
            "facts": result["facts"],
            "habits": result["habits"],
            "marks": model["marks"] if model else result["facts"]["marks"],
            "marks_from": "model" if model else "events",
            "summary": model["summary"] if model else "",
            "found_alone": model["found_alone"] if model else [],
            "needed_help": model["needed_help"] if model else [],
            "next_time": model["next_time"] if model else "",
            "recall_ids": recall_ids,
            "problem": result["problem"],
        }
        conn.execute(
            "UPDATE dsa_sessions SET recap_state = ?, recap_json = ? WHERE id = ?",
            (result["state"], json.dumps(recap), result["session_id"]),
        )

    return publish


register(BRIEF_JOB, Handler(run=_run_brief, publish=_publish_brief))
register(RECAP_JOB, Handler(run=_run_recap, publish=_publish_recap))
register(REVIEW_JOB, Handler(run=run_review, publish=publish_review, revision_of=review_revision))
register(GUESS_JOB, Handler(run=run_guess, publish=publish_guess, revision_of=review_revision))
register(STARTER_JOB, Handler(run=run_starter))
