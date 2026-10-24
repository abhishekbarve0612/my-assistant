"""Workshop Partner (V3 task E1): a small project built step by step, reviewed by reading.

A workshop is split into steps. Each step has acceptance checks written as a checklist,
three hints of rising strength (nudge, pointer, worked step) and a reference kept hidden
until he finishes the step or asks for it. The `workshop.plan` job asks the workshop_plan
policy for the steps; `check_output` rejects a plan whose checks need code run rather than
read, and a rejected plan is never shown. He can also write the steps himself.

A submission (pasted code, a file's text, or a diff) becomes an attempt, recorded as work
submitted and not run: nothing here runs his code (decision 5). The `workshop.review` job
quotes the submission against each check; a review that quotes nothing, or quotes words that
aren't in it, is rejected. Without a model he ticks the checks himself. When every check is
met the step is done and the next one opens.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime

from assistant.agent.jobs import call_policy
from assistant.agent.policies import squash
from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.core.clock import Clock, FrozenClock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.learning.models import AttemptInput
from assistant.learning.service import MAX_ANSWER, MAX_FEEDBACK, insert_attempt, insert_feedback

PLAN_JOB = "workshop.plan"
REVIEW_JOB = "workshop.review"
KINDS = ("paste", "file", "diff")  # the IDE link submits as "file", one or more files
MAX_STEPS = 8
MAX_CHECKS = 6
HINT_LEVELS = ("Nudge", "Pointer", "Worked step")
# Extra, private context for a review: (conn, workshop_id, step_id) -> text or None. Project tasks
# (practice/) add the original code a step was cut from and the module's scope.
REVIEW_EXTRAS: list = []


class Workshops:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    # Starting one

    def create(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        request_id: str,
        *,
        title: str,
        brief: str = "",
        steps: list[dict] | None = None,
    ) -> dict:
        """A new workshop. With steps he wrote, it starts at once; otherwise it's planned in
        the background."""
        title = clean_text(title, "The project", 200)
        brief = clean_text(brief, "The brief", 2_000, required=False)
        own = _owner_steps(steps) if steps is not None else None

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO workshops (id, owner_id, workspace_id, title, brief, state, origin,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id, ctx.owner_id, workspace_id, title, brief,
                    "active" if own else "preparing", "owner" if own else "model", now, now,
                ),
            )  # fmt: skip
            if own:
                _insert_steps(conn, ctx, new_id, own, now)
            return {"id": new_id}

        payload = {"workspace_id": workspace_id, "title": title, "brief": brief, "steps": own}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "workshop.create", payload, mutation, self.clock
            )
        if not own:
            self._plan(ctx, made["id"], workspace_id, f"workshop-plan:{made['id']}")
        return self.get(ctx, made["id"])

    def create_prepared(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        request_id: str,
        *,
        title: str,
        brief: str,
        steps: list[dict],
    ) -> dict:
        """A workshop whose steps come written, with hints and a hidden reference each (a
        project task). It starts at once, like one he wrote."""
        title = clean_text(title, "The project", 200)
        brief = clean_text(brief, "The brief", 2_000, required=False)
        own = _owner_steps(steps)
        for cleaned, given in zip(own, steps, strict=True):
            hints = [clean_text(h, "A hint", 1_000) for h in given.get("hints", [])]
            if len(hints) > len(HINT_LEVELS):
                raise DomainError("invalid", f"A step has at most {len(HINT_LEVELS)} hints.")
            cleaned["hints"] = hints
            cleaned["reference"] = clean_text(
                given.get("reference", ""), "The reference", 20_000, required=False
            )

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO workshops (id, owner_id, workspace_id, title, brief, state, origin,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'active', 'owner', ?, ?)",
                (new_id, ctx.owner_id, workspace_id, title, brief, now, now),
            )
            _insert_steps(conn, ctx, new_id, own, now)
            return {"id": new_id}

        payload = {"workspace_id": workspace_id, "title": title, "brief": brief, "steps": own}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "workshop.create_prepared", payload, mutation, self.clock
            )
        return self.get(ctx, made["id"])

    def retry(self, ctx: OwnerContext, workshop_id: str, request_id: str) -> dict:
        """Plan again after no model was available or the plan failed its checks."""
        with self.db.read() as conn:
            row = _workshop(conn, ctx, workshop_id)
        if row["state"] not in ("no_model", "rejected"):
            raise DomainError("conflict", "There is nothing to try again on this workshop.")
        with self.db.write() as conn:
            conn.execute(
                "UPDATE workshops SET state = 'preparing', problem = NULL, updated_at = ?"
                " WHERE id = ?",
                (stamp(self.clock.now()), workshop_id),
            )
        self._plan(ctx, workshop_id, row["workspace_id"], f"workshop-plan-retry:{request_id}")
        return self.get(ctx, workshop_id)

    def _plan(self, ctx: OwnerContext, workshop_id: str, workspace_id: str, key: str) -> None:
        job = self.jobs.enqueue(ctx, workspace_id, PLAN_JOB, {"workshop_id": workshop_id}, key)
        with self.db.write() as conn:
            conn.execute("UPDATE workshops SET job_id = ? WHERE id = ?", (job.id, workshop_id))

    def archive(self, ctx: OwnerContext, workshop_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            _workshop(conn, ctx, workshop_id)
            conn.execute(
                "UPDATE workshops SET state = 'archived', updated_at = ? WHERE id = ?",
                (stamp(self.clock.now()), workshop_id),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "workshop.archive", {"id": workshop_id}, mutation,
                self.clock,
            )  # fmt: skip
        return self.get(ctx, workshop_id)

    # Working on a step

    def hint(self, ctx: OwnerContext, step_id: str, request_id: str) -> dict:
        """The next hint, in order: nudge, pointer, worked step. Each one counts."""

        def mutation(conn: sqlite3.Connection) -> dict:
            step = _step(conn, ctx, step_id)
            if step["state"] != "current":
                raise DomainError("conflict", "Hints are for the step you're on.")
            if step["hints_used"] >= len(json.loads(step["hints_json"])):
                raise DomainError("conflict", "There are no more hints for this step.")
            conn.execute(
                "UPDATE workshop_steps SET hints_used = hints_used + 1, updated_at = ?"
                " WHERE id = ?",
                (stamp(self.clock.now()), step_id),
            )
            return {"workshop_id": step["workshop_id"]}

        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "workshop.hint", {"id": step_id}, mutation, self.clock
            )
        return self.get(ctx, done["workshop_id"])

    def show_reference(self, ctx: OwnerContext, step_id: str, request_id: str) -> dict:
        """He asked to see the reference before finishing; that is recorded."""

        def mutation(conn: sqlite3.Connection) -> dict:
            step = _step(conn, ctx, step_id)
            if not step["reference"]:
                raise DomainError("conflict", "This step has no reference.")
            conn.execute(
                "UPDATE workshop_steps SET reference_shown = 1, updated_at = ? WHERE id = ?",
                (stamp(self.clock.now()), step_id),
            )
            return {"workshop_id": step["workshop_id"]}

        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "workshop.reference", {"id": step_id}, mutation, self.clock
            )
        return self.get(ctx, done["workshop_id"])

    def submit(
        self,
        ctx: OwnerContext,
        step_id: str,
        content: str,
        kind: str,
        request_id: str,
        filename: str | None = None,
    ) -> dict:
        """His work for the current step. It is kept as submitted and reviewed by reading."""
        if kind not in KINDS:
            raise DomainError("invalid", f"Kind must be one of {', '.join(KINDS)}.")
        content = clean_text(content, "The submission", MAX_ANSWER)
        if filename is not None:
            filename = clean_text(filename, "The file name", 200)

        def mutation(conn: sqlite3.Connection) -> dict:
            step = _step(conn, ctx, step_id)
            if step["state"] != "current":
                raise DomainError("conflict", "Submit work for the step you're on.")
            workshop = _workshop(conn, ctx, step["workshop_id"])
            if conn.execute(
                "SELECT 1 FROM workshop_submissions WHERE step_id = ? AND state = 'queued'",
                (step_id,),
            ).fetchone():
                raise DomainError("conflict", "The last submission is still being reviewed.")
            attempt_id = insert_attempt(
                conn,
                ctx,
                self.clock,
                workshop["workspace_id"],
                None,
                AttemptInput(
                    None,
                    f"Workshop: {workshop['title']}, step {step['ordinal']}: {step['title']}",
                    content,
                    step["hints_used"],
                    [],
                ),
                "artifact_submitted",
            )
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO workshop_submissions (id, owner_id, workshop_id, step_id, kind,"
                " filename, content, hints_used, attempt_id, state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)",
                (
                    new_id, ctx.owner_id, workshop["id"], step_id, kind, filename, content,
                    step["hints_used"], attempt_id, now, now,
                ),
            )  # fmt: skip
            link(
                conn,
                ctx,
                ("workshop", workshop["id"]),
                ("attempt", attempt_id),
                "about",
                self.clock,
            )
            return {
                "id": new_id,
                "workshop_id": workshop["id"],
                "workspace_id": workshop["workspace_id"],
            }

        payload = {"step_id": step_id, "content": content, "kind": kind, "filename": filename}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "workshop.submit", payload, mutation, self.clock
            )
        self._review(ctx, made["id"], made["workspace_id"], f"workshop-review:{made['id']}")
        return self.get(ctx, made["workshop_id"])

    def retry_review(self, ctx: OwnerContext, submission_id: str, request_id: str) -> dict:
        with self.db.read() as conn:
            row = _submission(conn, ctx, submission_id)
            workshop = _workshop(conn, ctx, row["workshop_id"])
        if row["state"] not in ("no_model", "rejected"):
            raise DomainError("conflict", "There is nothing to try again on this submission.")
        with self.db.write() as conn:
            conn.execute(
                "UPDATE workshop_submissions SET state = 'queued', problem = NULL WHERE id = ?",
                (submission_id,),
            )
        key = f"workshop-review-retry:{request_id}"
        self._review(ctx, submission_id, workshop["workspace_id"], key)
        return self.get(ctx, workshop["id"])

    def _review(self, ctx: OwnerContext, submission_id: str, workspace_id: str, key: str) -> None:
        job = self.jobs.enqueue(
            ctx, workspace_id, REVIEW_JOB, {"submission_id": submission_id}, key
        )
        with self.db.write() as conn:
            conn.execute(
                "UPDATE workshop_submissions SET job_id = ? WHERE id = ?", (job.id, submission_id)
            )

    def self_check(
        self, ctx: OwnerContext, submission_id: str, met: list[bool], request_id: str
    ) -> dict:
        """He ticks the checks himself when no model reviewed the submission."""

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _submission(conn, ctx, submission_id)
            if row["state"] not in ("no_model", "rejected"):
                raise DomainError("conflict", "This submission is not waiting for your check.")
            step = _step(conn, ctx, row["step_id"])
            checks = json.loads(step["checks_json"])
            if len(met) != len(checks):
                raise DomainError("invalid", "Say for each check whether it's met.")
            results = [
                {"index": i, "result": "met" if ok else "not_met", "quote": "", "message": ""}
                for i, ok in enumerate(met)
            ]
            _reviewed(conn, ctx, self.clock, row, step, "self_checked", results, None)
            return {"workshop_id": row["workshop_id"]}

        payload = {"id": submission_id, "met": [bool(v) for v in met]}
        with self.db.write() as conn:
            done = apply_once(
                conn, ctx, request_id, "workshop.self_check", payload, mutation, self.clock
            )
        return self.get(ctx, done["workshop_id"])

    # Reading

    def get(self, ctx: OwnerContext, workshop_id: str) -> dict:
        with self.db.read() as conn:
            return _json(conn, _workshop(conn, ctx, workshop_id))

    def list(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM workshops WHERE owner_id = ? AND workspace_id = ?"
                " AND state != 'archived' ORDER BY created_at DESC, rowid DESC",
                (ctx.owner_id, workspace_id),
            ).fetchall()
            return [_json(conn, row) for row in rows]


def _owner_steps(steps: list[dict]) -> list[dict]:
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise DomainError("invalid", f"Write 1 to {MAX_STEPS} steps.")
    cleaned = []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise DomainError("invalid", f"Step {i} is not a step.")
        checks = [c for c in step.get("checks", []) if isinstance(c, str) and c.strip()]
        if not 1 <= len(checks) <= MAX_CHECKS:
            raise DomainError("invalid", f"Step {i} needs 1 to {MAX_CHECKS} checks.")
        cleaned.append(
            {
                "title": clean_text(step.get("title", ""), f"Step {i}'s title", 120),
                "task": clean_text(step.get("task", ""), f"Step {i}'s task", 2_000),
                "checks": [clean_text(c, f"A check in step {i}", 300) for c in checks],
                "hints": [],
                "reference": "",
                "files": _owner_files(step.get("files"), i),
            }
        )
    return cleaned


def _owner_files(files, i: int) -> list[dict]:
    """Files a step asks him to create in his editor (IDE link), as relative paths."""
    from assistant.ide.files import clean_path

    if files is None:
        return []
    if not isinstance(files, list) or len(files) > 8:
        raise DomainError("invalid", f"Step {i} lists at most 8 files.")
    cleaned = []
    for item in files:
        item = {"path": item} if isinstance(item, str) else item
        if not isinstance(item, dict):
            raise DomainError("invalid", f"A file in step {i} is not a file.")
        cleaned.append(
            {
                "path": clean_path(item.get("path", "")),
                "purpose": clean_text(
                    item.get("purpose", ""), f"A file's purpose in step {i}", 200, required=False
                ),
            }
        )
    return cleaned


def _insert_steps(
    conn: sqlite3.Connection, ctx: OwnerContext, workshop_id: str, steps: list[dict], now: str
) -> None:
    for ordinal, step in enumerate(steps, 1):
        conn.execute(
            "INSERT INTO workshop_steps (id, owner_id, workshop_id, ordinal, title, task,"
            " checks_json, hints_json, reference, files_json, state, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex, ctx.owner_id, workshop_id, ordinal, step["title"],
                step["task"], json.dumps(step["checks"]), json.dumps(step["hints"]),
                step["reference"], json.dumps(step.get("files", [])),
                "current" if ordinal == 1 else "locked", now, now,
            ),
        )  # fmt: skip


def _reviewed(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    row: sqlite3.Row,
    step: sqlite3.Row,
    state: str,
    results: list[dict],
    summary: str | None,
) -> None:
    """Record a review (the model's or his own) and open the next step when all checks pass."""
    now = stamp(clock.now())
    results = sorted(results, key=lambda r: r["index"])
    conn.execute(
        "UPDATE workshop_submissions SET state = ?, results_json = ?, summary = ?, problem = NULL,"
        " updated_at = ? WHERE id = ?",
        (state, json.dumps(results), summary, now, row["id"]),
    )
    met = sum(r["result"] == "met" for r in results)
    total = len(json.loads(step["hints_json"]))
    hints = f" Hints used: {row['hints_used']} of {total}." if total else ""
    if row["attempt_id"]:
        text = summary or f"You checked this yourself: {met} of {len(results)} checks met."
        insert_feedback(
            conn,
            ctx,
            clock,
            row["attempt_id"],
            f"{text}{hints}"[:MAX_FEEDBACK],
            "; ".join(json.loads(step["checks_json"]))[:600],
            "model" if state == "reviewed" else "owner",
        )
    if met == len(results) and step["state"] == "current":
        conn.execute(
            "UPDATE workshop_steps SET state = 'done', done_at = ?, updated_at = ? WHERE id = ?",
            (now, now, step["id"]),
        )
        following = conn.execute(
            "SELECT id FROM workshop_steps WHERE workshop_id = ? AND ordinal = ?",
            (step["workshop_id"], step["ordinal"] + 1),
        ).fetchone()
        if following:
            conn.execute(
                "UPDATE workshop_steps SET state = 'current', updated_at = ? WHERE id = ?",
                (now, following["id"]),
            )
        else:
            conn.execute(
                "UPDATE workshops SET state = 'finished', finished_at = ?, updated_at = ?"
                " WHERE id = ?",
                (now, now, step["workshop_id"]),
            )


# The jobs


async def _run_plan(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM workshops WHERE id = ? AND owner_id = ?",
            (job.payload["workshop_id"], job.owner_id),
        ).fetchone()
    if row is None or row["state"] != "preparing":
        return {"gone": True}
    message = f"The project: {row['title']}"
    if row["brief"]:
        message += f"\n\nWhat the owner wants from it:\n{row['brief']}"
    outcome = {"created_at": stamp(clock.now()), "state": "no_model", "problem": None}
    try:
        result = await call_policy(job, runtime, "workshop_plan", message, inputs={})
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        outcome.update(state="rejected", problem=" ".join([refused.message, *problems])[:2_000])
        return outcome
    if result is not None:
        outcome.update(state="active", steps=result.data["steps"])
    return outcome


def _publish_plan(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        row = conn.execute(
            "SELECT state FROM workshops WHERE id = ?", (job.payload["workshop_id"],)
        ).fetchone()
        if row is None or row["state"] != "preparing":
            return
        conn.execute(
            "UPDATE workshops SET state = ?, problem = ?, updated_at = ? WHERE id = ?",
            (result["state"], result["problem"], result["created_at"], job.payload["workshop_id"]),
        )
        if result["state"] == "active":
            _insert_steps(
                conn, job.ctx, job.payload["workshop_id"], result["steps"], result["created_at"]
            )

    return publish


async def _run_review(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT s.*, st.title AS step_title, st.task, st.checks_json, st.hints_json,"
            " w.title AS workshop_title FROM workshop_submissions s"
            " JOIN workshop_steps st ON st.id = s.step_id JOIN workshops w ON w.id = s.workshop_id"
            " WHERE s.id = ? AND s.owner_id = ?",
            (job.payload["submission_id"], job.owner_id),
        ).fetchone()
        extras = (
            []
            if row is None
            else [hook(conn, row["workshop_id"], row["step_id"]) for hook in REVIEW_EXTRAS]
        )
    if row is None or row["state"] != "queued":
        return {"gone": True}
    checks = json.loads(row["checks_json"])
    listed = "\n".join(f"{i}. {check}" for i, check in enumerate(checks))
    label = {"paste": "Pasted code", "file": f"File {row['filename'] or ''}", "diff": "A diff"}
    message = (
        f"Workshop: {row['workshop_title']}\nStep: {row['step_title']}\n{row['task']}\n\n"
        f"Acceptance checks:\n{listed}\n\nHints used: {row['hints_used']} of "
        f"{len(json.loads(row['hints_json']))}.\n\n{label[row['kind']]}:\n{row['content']}"
    )
    for extra in extras:
        if extra:
            message += f"\n\n{extra}"
    outcome = {"created_at": stamp(clock.now()), "state": "no_model", "problem": None}
    inputs = {"submission": squash(row["content"]), "checks": len(checks)}
    try:
        result = await call_policy(job, runtime, "workshop_review", message, inputs=inputs)
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", [])
        outcome.update(state="rejected", problem=" ".join([refused.message, *problems])[:2_000])
        return outcome
    if result is not None:
        outcome.update(state="reviewed", review=result.data)
    return outcome


def _publish_review(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        row = conn.execute(
            "SELECT * FROM workshop_submissions WHERE id = ? AND owner_id = ?",
            (job.payload["submission_id"], job.owner_id),
        ).fetchone()
        if row is None or row["state"] != "queued":
            return
        if result["state"] != "reviewed":
            conn.execute(
                "UPDATE workshop_submissions SET state = ?, problem = ?, updated_at = ?"
                " WHERE id = ?",
                (result["state"], result["problem"], result["created_at"], row["id"]),
            )
            return
        step = _step(conn, job.ctx, row["step_id"])
        clock = FrozenClock(datetime.fromisoformat(result["created_at"]))
        review = result["review"]
        _reviewed(conn, job.ctx, clock, row, step, "reviewed", review["checks"], review["summary"])

    return publish


# JSON


def _workshop(conn: sqlite3.Connection, ctx: OwnerContext, workshop_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM workshops WHERE id = ? AND owner_id = ?", (workshop_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("workshop")
    return row


def _step(conn: sqlite3.Connection, ctx: OwnerContext, step_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM workshop_steps WHERE id = ? AND owner_id = ?", (step_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("workshop step")
    return row


def _submission(conn: sqlite3.Connection, ctx: OwnerContext, submission_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM workshop_submissions WHERE id = ? AND owner_id = ?",
        (submission_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise not_found("submission")
    return row


def _json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    steps = conn.execute(
        "SELECT * FROM workshop_steps WHERE workshop_id = ? ORDER BY ordinal", (row["id"],)
    ).fetchall()
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "title": row["title"],
        "brief": row["brief"],
        "state": row["state"],
        "origin": row["origin"],
        "problem": row["problem"],
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
        "steps": [_step_json(conn, step) for step in steps],
    }


def _step_json(conn: sqlite3.Connection, step: sqlite3.Row) -> dict:
    hints = json.loads(step["hints_json"])
    shown = bool(step["reference"]) and (step["state"] == "done" or step["reference_shown"])
    submissions = conn.execute(
        "SELECT * FROM workshop_submissions WHERE step_id = ? ORDER BY created_at, rowid",
        (step["id"],),
    ).fetchall()
    return {
        "id": step["id"],
        "ordinal": step["ordinal"],
        "title": step["title"],
        "task": step["task"],
        "checks": json.loads(step["checks_json"]),
        "files": json.loads(step["files_json"]),
        "state": step["state"],
        "hints_total": len(hints),
        "hints_used": step["hints_used"],
        # Only the hints he has asked for, each with its level.
        "hints": [
            {"level": HINT_LEVELS[i], "text": text}
            for i, text in enumerate(hints[: step["hints_used"]])
        ],
        "has_reference": bool(step["reference"]),
        "reference": step["reference"] if shown else None,
        "reference_asked": bool(step["reference_shown"]) and step["state"] != "done",
        "done_at": step["done_at"],
        "submissions": [
            {
                "id": s["id"],
                "kind": s["kind"],
                "filename": s["filename"],
                "content": s["content"],
                "hints_used": s["hints_used"],
                "attempt_id": s["attempt_id"],
                "state": s["state"],
                "results": json.loads(s["results_json"]),
                "summary": s["summary"],
                "problem": s["problem"],
                "created_at": s["created_at"],
            }
            for s in submissions
        ],
    }


def _exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM workshops WHERE id = ? AND owner_id = ?", (ref["id"], ctx.owner_id)
        ).fetchone()
        is not None
    )


refs.register("workshop", _exists)
register(PLAN_JOB, Handler(run=_run_plan, publish=_publish_plan))
register(REVIEW_JOB, Handler(run=_run_review, publish=_publish_review))
