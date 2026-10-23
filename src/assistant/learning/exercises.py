"""Exercises (V3 tasks C2 and C4): targeted repair, teach-back, and varied practice.

An exercise is aimed at an open misconception or an active recall item. Generated ones
rotate through four formats (explain, apply, spot the mistake, compare) so one target never
gets the same format twice in a row. The `learning.exercise` job asks the exercise policy for
a prompt, a hint, an expected answer and a rubric; `check_output` rejects the whole thing if
the format is wrong, the prompt gives the answer away, or a cited location was not given,
and nothing is shown. A teach-back (explain the idea in your own words) needs no model.

An answer becomes an attempt. The `learning.exercise_grade` job checks it against the
expected answer, with marks that must quote the answer. Without a model the owner can mark
it himself. For a misconception, two correct answers without hints on different local days
resolve it (decision 3); a wrong answer sends it back to open and starts the count again.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from assistant.agent.jobs import call_policy, material
from assistant.agent.policies import squash
from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, owner_today, require_workspace
from assistant.core.clock import Clock, FrozenClock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.learning import misconceptions as mc
from assistant.learning.models import AttemptInput
from assistant.learning.service import MAX_ANSWER, MAX_FEEDBACK, insert_attempt, insert_feedback
from assistant.retrieval.service import RetrievalService

EXERCISE_JOB = "learning.exercise"
GRADE_JOB = "learning.exercise_grade"
FORMATS = ("explain", "apply", "spot_mistake", "compare")
RESULTS = ("correct", "partly", "wrong")
# Generated exercises per owner in any 24 hours: each is a model call.
MAX_PER_DAY = 6
TEACH_BACK_RUBRIC = [
    "States what is actually true, in their own words",
    "Explains why the mistaken idea goes wrong",
    "Gives a small example",
]
FORMAT_LABELS = {
    "explain": "Explain it",
    "apply": "Apply it",
    "spot_mistake": "Spot the mistake",
    "compare": "Compare",
    "teach_back": "Teach it back",
}


class Exercises:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    # Asking for one

    def request(
        self,
        ctx: OwnerContext,
        target_kind: str,
        target_id: str,
        request_id: str,
        *,
        teach_back: bool = False,
        no_rush: bool = False,
    ) -> dict:
        """A new exercise for a misconception or recall item. A teach-back is ready at once;
        a generated one is prepared in the background, through the batch API when `no_rush`
        (nobody is waiting on it)."""
        if teach_back and target_kind != "misconception":
            raise DomainError("invalid", "Teach-back is for misconceptions.")

        def mutation(conn: sqlite3.Connection) -> dict:
            target = _target(conn, ctx, target_kind, target_id)
            now = stamp(self.clock.now())
            new_id = uuid.uuid4().hex
            if teach_back:
                fmt, state = "teach_back", "ready"
                prompt = (
                    f"Explain in your own words what is actually true here: "
                    f"{target['statement']}. Say why the mistaken idea goes wrong, and give "
                    "a small example."
                )
            else:
                since = stamp(self.clock.now() - timedelta(days=1))
                made = conn.execute(
                    "SELECT COUNT(*) FROM exercises WHERE owner_id = ? AND format != 'teach_back'"
                    " AND created_at >= ?",
                    (ctx.owner_id, since),
                ).fetchone()[0]
                if made >= MAX_PER_DAY:
                    raise DomainError(
                        "conflict",
                        f"You've had {MAX_PER_DAY} new exercises in the last day. Answer those "
                        "first, or ask again later.",
                    )
                fmt, state, prompt = next_format(conn, target_kind, target_id), "preparing", ""
            conn.execute(
                "INSERT INTO exercises (id, owner_id, workspace_id, misconception_id,"
                " recall_item_id, format, state, prompt, rubric_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id, ctx.owner_id, target["workspace_id"],
                    target_id if target_kind == "misconception" else None,
                    target_id if target_kind == "recall_item" else None,
                    fmt, state, prompt,
                    json.dumps(TEACH_BACK_RUBRIC if teach_back else []), now, now,
                ),
            )  # fmt: skip
            if target_kind == "misconception" and target["state"] == "open":
                conn.execute(
                    "UPDATE misconceptions SET state = 'repairing', updated_at = ? WHERE id = ?",
                    (now, target_id),
                )
            return {"id": new_id, "workspace_id": target["workspace_id"], "format": fmt}

        payload = {"kind": target_kind, "id": target_id, "teach_back": teach_back}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "exercise.request", payload, mutation, self.clock
            )
        if made["format"] != "teach_back":
            self._generate(
                ctx, made["id"], made["workspace_id"], f"exercise:{made['id']}", no_rush=no_rush
            )
        return self.get(ctx, made["id"])

    def retry(self, ctx: OwnerContext, exercise_id: str, request_id: str) -> dict:
        """Prepare again when preparing failed, or check again when checking failed."""
        with self.db.read() as conn:
            row = _row(conn, ctx, exercise_id)
        if row["state"] in ("rejected", "no_model"):
            with self.db.write() as conn:
                conn.execute(
                    "UPDATE exercises SET state = 'preparing', problem = NULL, updated_at = ?"
                    " WHERE id = ?",
                    (stamp(self.clock.now()), exercise_id),
                )
            self._generate(ctx, exercise_id, row["workspace_id"], f"exercise-retry:{request_id}")
        elif row["state"] == "answered" and row["grade_state"] in ("rejected", "no_model"):
            self._grade(ctx, exercise_id, row["workspace_id"], f"exercise-grade-retry:{request_id}")
        else:
            raise DomainError("conflict", "There is nothing to try again on this exercise.")
        return self.get(ctx, exercise_id)

    def _generate(
        self, ctx: OwnerContext, exercise_id: str, workspace_id: str, key: str, no_rush=False
    ) -> None:
        payload = {"exercise_id": exercise_id, **({"no_rush": True} if no_rush else {})}
        job = self.jobs.enqueue(ctx, workspace_id, EXERCISE_JOB, payload, key)
        with self.db.write() as conn:
            conn.execute("UPDATE exercises SET job_id = ? WHERE id = ?", (job.id, exercise_id))

    def _grade(self, ctx: OwnerContext, exercise_id: str, workspace_id: str, key: str) -> None:
        job = self.jobs.enqueue(ctx, workspace_id, GRADE_JOB, {"exercise_id": exercise_id}, key)
        with self.db.write() as conn:
            conn.execute(
                "UPDATE exercises SET grade_job_id = ?, grade_state = 'queued',"
                " grade_problem = NULL WHERE id = ?",
                (job.id, exercise_id),
            )

    # Answering

    def answer(
        self, ctx: OwnerContext, exercise_id: str, answer: str, hints_used: int, request_id: str
    ) -> dict:
        answer = clean_text(answer, "The answer", MAX_ANSWER)
        if not 0 <= hints_used <= 1:
            raise DomainError("invalid", "An exercise has one hint.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, exercise_id)
            if row["state"] != "ready":
                raise DomainError("conflict", "This exercise can't take an answer now.")
            attempt_id = insert_attempt(
                conn,
                ctx,
                self.clock,
                row["workspace_id"],
                None,
                AttemptInput(
                    None,
                    f"{FORMAT_LABELS[row['format']]}: {row['prompt']}"[:4_000],
                    answer,
                    hints_used,
                    [],
                ),
                "artifact_submitted",
            )
            link(conn, ctx, ("exercise", exercise_id), ("attempt", attempt_id), "about", self.clock)
            conn.execute(
                "UPDATE exercises SET state = 'answered', answer = ?, hints_used = ?,"
                " answered_on = ?, attempt_id = ?, updated_at = ? WHERE id = ?",
                (
                    answer, hints_used, owner_today(conn, ctx, self.clock).isoformat(),
                    attempt_id, stamp(self.clock.now()), exercise_id,
                ),
            )  # fmt: skip
            return {"workspace_id": row["workspace_id"]}

        payload = {"id": exercise_id, "answer": answer, "hints_used": hints_used}
        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "exercise.answer", payload, mutation, self.clock
            )
        self._grade(ctx, exercise_id, done["workspace_id"], f"exercise-grade:{exercise_id}")
        return self.get(ctx, exercise_id)

    def self_grade(self, ctx: OwnerContext, exercise_id: str, result: str, request_id: str) -> dict:
        """He marks it himself when no model checked it (or the check failed)."""
        if result not in RESULTS:
            raise DomainError("invalid", f"Result must be one of {', '.join(RESULTS)}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, exercise_id)
            if row["state"] != "answered" or row["grade_state"] == "queued":
                raise DomainError("conflict", "This exercise is not waiting for a mark.")
            _graded(conn, ctx, self.clock, row, result, "owner", None, [])
            return {}

        payload = {"id": exercise_id, "result": result}
        with self.db.write() as conn:
            apply_once(conn, ctx, request_id, "exercise.self_grade", payload, mutation, self.clock)
        return self.get(ctx, exercise_id)

    def retire(self, ctx: OwnerContext, exercise_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, exercise_id)
            if row["state"] == "graded":
                raise DomainError("conflict", "A checked exercise stays as evidence.")
            conn.execute(
                "UPDATE exercises SET state = 'retired', updated_at = ? WHERE id = ?",
                (stamp(self.clock.now()), exercise_id),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "exercise.retire", {"id": exercise_id}, mutation, self.clock
            )
        return self.get(ctx, exercise_id)

    # Reading

    def get(self, ctx: OwnerContext, exercise_id: str) -> dict:
        with self.db.read() as conn:
            return to_json(conn, _row(conn, ctx, exercise_id))

    def list(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        *,
        misconception_id: str | None = None,
        recall_item_id: str | None = None,
    ) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM exercises WHERE owner_id = ? AND workspace_id = ?"
                " AND state != 'retired'"
                " AND (? IS NULL OR misconception_id = ?) AND (? IS NULL OR recall_item_id = ?)"
                " ORDER BY created_at DESC, rowid DESC LIMIT 100",
                (
                    ctx.owner_id, workspace_id, misconception_id, misconception_id,
                    recall_item_id, recall_item_id,
                ),
            ).fetchall()  # fmt: skip
            return [to_json(conn, row) for row in rows]


# Formats


def next_format(conn: sqlite3.Connection, target_kind: str, target_id: str) -> str:
    """The format after the last generated one for this target, so none repeats in a row."""
    column = "misconception_id" if target_kind == "misconception" else "recall_item_id"
    last = conn.execute(
        f"SELECT format FROM exercises WHERE {column} = ? AND format != 'teach_back'"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (target_id,),
    ).fetchone()
    if last is None:
        return "apply" if target_kind == "misconception" else "explain"
    return FORMATS[(FORMATS.index(last["format"]) + 1) % len(FORMATS)]


# Targets and progress


def _target(conn: sqlite3.Connection, ctx: OwnerContext, kind: str, target_id: str) -> dict:
    if kind == "misconception":
        row = conn.execute(
            "SELECT * FROM misconceptions WHERE id = ? AND owner_id = ?", (target_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("misconception")
        if row["state"] not in mc.LIVE:
            raise DomainError("conflict", "Only an open misconception gets exercises.")
        return {"workspace_id": row["workspace_id"], "state": row["state"],
                "statement": row["statement"], "topic": row["topic"]}  # fmt: skip
    if kind == "recall_item":
        row = conn.execute(
            "SELECT * FROM recall_items WHERE id = ? AND owner_id = ?", (target_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("recall item")
        if row["state"] != "active":
            raise DomainError("conflict", "Only an accepted recall question gets exercises.")
        return {"workspace_id": row["workspace_id"], "state": row["state"],
                "statement": row["question"], "topic": ""}  # fmt: skip
    raise DomainError("invalid", "Exercises are for misconceptions and recall questions.")


def progress(conn: sqlite3.Connection, misconception_id: str) -> dict:
    """Correct, unhinted answers on different local days since the last wrong one."""
    rows = conn.execute(
        "SELECT result, hints_used, answered_on FROM exercises"
        " WHERE misconception_id = ? AND state = 'graded' ORDER BY answered_on, updated_at",
        (misconception_id,),
    ).fetchall()
    days: set[str] = set()
    last = None
    for row in rows:
        last = row["result"]
        if row["result"] == "wrong":
            days = set()
        elif row["result"] == "correct" and row["hints_used"] == 0:
            days.add(row["answered_on"])
    return {"fixed_days": len(days), "needed_days": mc.FIX_DAYS, "last_result": last}


def _settle_misconception(
    conn: sqlite3.Connection, clock: Clock, misconception_id: str, result: str
) -> None:
    row = conn.execute(
        "SELECT state FROM misconceptions WHERE id = ?", (misconception_id,)
    ).fetchone()
    if row is None or row["state"] not in mc.LIVE:
        return
    now = stamp(clock.now())
    if result == "wrong":
        target = "open"
    elif progress(conn, misconception_id)["fixed_days"] >= mc.FIX_DAYS:
        target = "resolved"
    else:
        target = "repairing"
    conn.execute(
        "UPDATE misconceptions SET state = ?, updated_at = ?,"
        " resolved_at = CASE WHEN ? = 'resolved' THEN ? ELSE resolved_at END WHERE id = ?",
        (target, now, target, now, misconception_id),
    )


def _graded(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    row: sqlite3.Row,
    result: str,
    origin: str,
    summary: str | None,
    marks: list[dict],
) -> None:
    conn.execute(
        "UPDATE exercises SET state = 'graded', result = ?, result_origin = ?, summary = ?,"
        " marks_json = ?, grade_state = CASE WHEN ? = 'model' THEN 'ready' ELSE grade_state END,"
        " updated_at = ? WHERE id = ?",
        (result, origin, summary, json.dumps(marks), origin, stamp(clock.now()), row["id"]),
    )
    if row["attempt_id"]:
        text = summary or f"You marked this {result.replace('partly', 'partly right')}."
        insert_feedback(
            conn,
            ctx,
            clock,
            row["attempt_id"],
            text[:MAX_FEEDBACK],
            "; ".join(json.loads(row["rubric_json"]))[:600] or None,
            "model" if origin == "model" else "owner",
        )
    if row["misconception_id"]:
        _settle_misconception(conn, clock, row["misconception_id"], result)


# The jobs


def _subject(conn: sqlite3.Connection, row: sqlite3.Row) -> str:
    if row["misconception_id"]:
        target = conn.execute(
            "SELECT statement, topic FROM misconceptions WHERE id = ?", (row["misconception_id"],)
        ).fetchone()
        quotes = [
            e["quote"]
            for e in conn.execute(
                "SELECT quote FROM misconception_evidence WHERE misconception_id = ? LIMIT 5",
                (row["misconception_id"],),
            )
        ]
        lines = [f"The owner's misconception to repair: {target['statement']}"]
        if target["topic"]:
            lines.append(f"Topic: {target['topic']}")
        if quotes:
            lines.append("Where it showed up: " + " | ".join(quotes))
        return "\n".join(lines)
    target = conn.execute(
        "SELECT question, answer_hint FROM recall_items WHERE id = ?", (row["recall_item_id"],)
    ).fetchone()
    return (
        f"A recall question the owner is practising: {target['question']}\n"
        f"What the answer says: {target['answer_hint']}"
    )


async def _run_exercise(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM exercises WHERE id = ? AND owner_id = ?",
            (job.payload["exercise_id"], job.owner_id),
        ).fetchone()
        if row is None or row["state"] != "preparing":
            return {"gone": True}
        subject = _subject(conn, row)
    try:
        chunks = RetrievalService(db, clock).context_chunks(
            job.ctx, row["workspace_id"], subject, limit=4
        )
    except DomainError:
        chunks = []
    message = f"{subject}\n\nFormat: {row['format']}."
    outcome = {"created_at": stamp(clock.now()), "state": "no_model", "problem": None}
    try:
        result = await call_policy(
            job,
            runtime,
            "exercise",
            message,
            inputs={
                "format": row["format"],
                "citable": [(c["source_id"], c["location_id"]) for c in chunks],
            },
            volatile=material(chunks),
        )
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        outcome.update(state="rejected", problem=" ".join([refused.message, *problems])[:2_000])
        return outcome
    if result is None:
        return outcome
    data = result.data
    cited = next(
        (c for c in chunks if (c["source_id"], c["location_id"])
         == (data["source_id"], data["location_id"])),
        None,
    )  # fmt: skip
    outcome.update(
        state="ready",
        prompt=data["prompt"],
        hint=data["hint"],
        expected=data["expected_answer"],
        rubric=data["rubric"],
        source_ref=(
            {
                "kind": "source_location",
                "id": cited["source_id"],
                "revision": cited.get("revision"),
                "location_id": cited["location_id"],
                "title": cited.get("title") or cited.get("heading") or "",
            }
            if cited
            else None
        ),
    )
    return outcome


def _publish_exercise(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        exercise_id = job.payload["exercise_id"]
        if result["state"] != "ready":
            conn.execute(
                "UPDATE exercises SET state = ?, problem = ?, updated_at = ?"
                " WHERE id = ? AND state = 'preparing'",
                (result["state"], result["problem"], result["created_at"], exercise_id),
            )
            return
        conn.execute(
            "UPDATE exercises SET state = 'ready', prompt = ?, hint = ?, expected = ?,"
            " rubric_json = ?, source_ref_json = ?, problem = NULL, updated_at = ?"
            " WHERE id = ? AND state = 'preparing'",
            (
                result["prompt"], result["hint"], result["expected"],
                json.dumps(result["rubric"]),
                json.dumps(result["source_ref"]) if result["source_ref"] else None,
                result["created_at"], exercise_id,
            ),
        )  # fmt: skip

    return publish


async def _run_grade(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM exercises WHERE id = ? AND owner_id = ?",
            (job.payload["exercise_id"], job.owner_id),
        ).fetchone()
        if row is None or row["state"] != "answered":
            return {"gone": True}
        subject = _subject(conn, row)
    rubric = "\n".join(f"- {point}" for point in json.loads(row["rubric_json"]))
    message = (
        f"{subject}\n\nThe exercise ({FORMAT_LABELS[row['format']]}):\n{row['prompt']}\n\n"
        + (f"Expected answer: {row['expected']}\n" if row["expected"] else "")
        + f"Rubric:\n{rubric}\n\nHints used: {row['hints_used']}.\n\n"
        f"The owner's answer:\n{row['answer']}"
    )
    outcome = {"created_at": stamp(clock.now()), "state": "no_model", "problem": None}
    try:
        result = await call_policy(
            job, runtime, "exercise_grade", message, inputs={"answer": squash(row["answer"])}
        )
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        outcome.update(state="rejected", problem=" ".join([refused.message, *problems])[:2_000])
        return outcome
    if result is not None:
        outcome.update(state="ready", grade=result.data)
    return outcome


def _publish_grade(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        row = conn.execute(
            "SELECT * FROM exercises WHERE id = ? AND owner_id = ?",
            (job.payload["exercise_id"], job.owner_id),
        ).fetchone()
        if row is None or row["state"] != "answered":
            return
        if result["state"] != "ready":
            conn.execute(
                "UPDATE exercises SET grade_state = ?, grade_problem = ? WHERE id = ?",
                (result["state"], result["problem"], row["id"]),
            )
            return
        grade = result["grade"]
        clock = FrozenClock(datetime.fromisoformat(result["created_at"]))
        _graded(
            conn, job.ctx, clock, row, grade["result"], "model", grade["summary"], grade["marks"]
        )

    return publish


# JSON


def _row(conn: sqlite3.Connection, ctx: OwnerContext, exercise_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM exercises WHERE id = ? AND owner_id = ?", (exercise_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("exercise")
    return row


def to_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    answered = row["state"] in ("answered", "graded")
    if row["misconception_id"]:
        found = conn.execute(
            "SELECT statement FROM misconceptions WHERE id = ?", (row["misconception_id"],)
        ).fetchone()
        target = {"kind": "misconception", "id": row["misconception_id"],
                  "label": found["statement"] if found else ""}  # fmt: skip
    else:
        found = conn.execute(
            "SELECT question FROM recall_items WHERE id = ?", (row["recall_item_id"],)
        ).fetchone()
        target = {"kind": "recall_item", "id": row["recall_item_id"],
                  "label": found["question"] if found else ""}  # fmt: skip
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "target": target,
        "format": row["format"],
        "format_label": FORMAT_LABELS[row["format"]],
        "state": row["state"],
        "prompt": row["prompt"],
        "hint": row["hint"],
        # What a correct answer says is shown only once he has answered.
        "expected": row["expected"] if answered else None,
        "rubric": json.loads(row["rubric_json"]),
        "source_ref": json.loads(row["source_ref_json"]) if row["source_ref_json"] else None,
        "problem": row["problem"],
        "answer": row["answer"],
        "hints_used": row["hints_used"],
        "answered_on": row["answered_on"],
        "attempt_id": row["attempt_id"],
        "grade_state": row["grade_state"],
        "grade_problem": row["grade_problem"],
        "result": row["result"],
        "result_origin": row["result_origin"],
        "summary": row["summary"],
        "marks": json.loads(row["marks_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _merge(conn: sqlite3.Connection, keep_id: str, other_id: str) -> None:
    conn.execute(
        "UPDATE exercises SET misconception_id = ? WHERE misconception_id = ?", (keep_id, other_id)
    )


def _progress_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return {"progress": progress(conn, row["id"])}


def _exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM exercises WHERE id = ? AND owner_id = ?", (ref["id"], ctx.owner_id)
        ).fetchone()
        is not None
    )


register(EXERCISE_JOB, Handler(run=_run_exercise, publish=_publish_exercise))
register(GRADE_JOB, Handler(run=_run_grade, publish=_publish_grade))
mc.MERGE_HOOKS.append(_merge)
mc.JSON_HOOKS.append(_progress_json)
refs.register("exercise", _exists)
