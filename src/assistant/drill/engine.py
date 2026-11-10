"""The session engine: runs and steps kept by the server.

A playbook (below) says how a kind of session runs; the engine only stores where it is.
The drill is the first kind. The model never holds the current step, so it cannot skip
one, repeat one, or mark its own answer: the server asks, the owner answers, a grader
marks, and the server moves on.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database


@dataclass(frozen=True)
class Playbook:
    """How one kind of session runs."""

    name: str
    label: str
    # The policy that writes the steps once, and the one that marks each answer.
    set_policy: str
    grade_policy: str
    min_steps: int
    default_steps: int
    max_steps: int
    # Results worth keeping as practice evidence (attempts), the rest are not.
    record: tuple[str, ...]
    max_hints: int


DRILL = Playbook(
    name="drill",
    label="Drill me",
    set_policy="drill_set",
    grade_policy="drill_grade",
    min_steps=3,
    default_steps=6,
    max_steps=12,
    record=("wrong", "partly"),
    max_hints=2,
)
PLAYBOOKS = {DRILL.name: DRILL}


def _run(row: sqlite3.Row) -> dict:
    item = {k: row[k] for k in row.keys()}
    item["config"] = json.loads(item.pop("config_json") or "{}")
    summary = item.pop("summary_json")
    item["summary"] = json.loads(summary) if summary else None
    return item


def _step(row: sqlite3.Row) -> dict:
    item = {k: row[k] for k in row.keys()}
    item["expected"] = json.loads(item.pop("expected_json"))
    missed = item.pop("missed_json")
    item["missed"] = json.loads(missed) if missed else []
    return item


class Engine:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def start(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        thread_id: str,
        kind: str,
        subject: str,
        steps: list[dict],
        config: dict | None = None,
    ) -> dict:
        """A new run with its steps; a thread has one active run of a kind at a time."""
        if not steps:
            raise DomainError("invalid", "A session needs at least one step.")
        now = self.clock.now().isoformat()
        run_id = uuid.uuid4().hex
        with self.db.write() as conn:
            if conn.execute(
                "SELECT 1 FROM engine_runs WHERE thread_id = ? AND kind = ? AND state = 'active'",
                (thread_id, kind),
            ).fetchone():
                raise DomainError("conflict", "This chat already has a session running.")
            conn.execute(
                "INSERT INTO engine_runs (id, owner_id, workspace_id, thread_id, kind, state,"
                " subject, position, config_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'active', ?, 0, ?, ?)",
                (
                    run_id,
                    ctx.owner_id,
                    workspace_id,
                    thread_id,
                    kind,
                    subject,
                    json.dumps(config or {}),
                    now,
                ),
            )
            for position, step in enumerate(steps):
                conn.execute(
                    "INSERT INTO engine_steps (id, run_id, owner_id, position, state, prompt,"
                    " expected_json) VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                    (
                        uuid.uuid4().hex,
                        run_id,
                        ctx.owner_id,
                        position,
                        step["prompt"],
                        json.dumps(step["expected"]),
                    ),
                )
        return self.get(ctx, run_id)

    def active(self, ctx: OwnerContext, thread_id: str, kind: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM engine_runs WHERE owner_id = ? AND thread_id = ? AND kind = ?"
                " AND state = 'active' ORDER BY created_at DESC LIMIT 1",
                (ctx.owner_id, thread_id, kind),
            ).fetchone()
        return _run(row) if row else None

    def latest(self, ctx: OwnerContext, thread_id: str, kind: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM engine_runs WHERE owner_id = ? AND thread_id = ? AND kind = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (ctx.owner_id, thread_id, kind),
            ).fetchone()
        return _run(row) if row else None

    def get(self, ctx: OwnerContext, run_id: str) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM engine_runs WHERE id = ? AND owner_id = ?", (run_id, ctx.owner_id)
            ).fetchone()
        if row is None:
            raise DomainError("not_found", "That session was not found.")
        return _run(row)

    def steps(self, ctx: OwnerContext, run_id: str) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM engine_steps WHERE run_id = ? AND owner_id = ? ORDER BY position",
                (run_id, ctx.owner_id),
            ).fetchall()
        return [_step(row) for row in rows]

    def current(self, ctx: OwnerContext, run: dict) -> dict | None:
        """The step the run is on, or None when every step is done."""
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM engine_steps WHERE run_id = ? AND owner_id = ? AND position = ?"
                " AND state IN ('pending', 'asked')",
                (run["id"], ctx.owner_id, run["position"]),
            ).fetchone()
        return _step(row) if row else None

    def mark_asked(self, ctx: OwnerContext, step_id: str) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_steps SET state = 'asked' WHERE id = ? AND owner_id = ?"
                " AND state = 'pending'",
                (step_id, ctx.owner_id),
            )

    def add_hint(self, ctx: OwnerContext, step_id: str) -> int:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_steps SET hints = hints + 1 WHERE id = ? AND owner_id = ?",
                (step_id, ctx.owner_id),
            )
            return conn.execute(
                "SELECT hints FROM engine_steps WHERE id = ?", (step_id,)
            ).fetchone()[0]

    def grade(
        self,
        ctx: OwnerContext,
        step_id: str,
        *,
        answer: str,
        result: str,
        feedback: str,
        missed: list[str],
        attempt_id: str | None = None,
    ) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_steps SET state = 'graded', answer = ?, result = ?, feedback = ?,"
                " missed_json = ?, attempt_id = ?, graded_at = ? WHERE id = ? AND owner_id = ?"
                " AND state IN ('pending', 'asked')",
                (
                    answer,
                    result,
                    feedback,
                    json.dumps(missed),
                    attempt_id,
                    self.clock.now().isoformat(),
                    step_id,
                    ctx.owner_id,
                ),
            )

    def set_attempt(self, ctx: OwnerContext, step_id: str, attempt_id: str) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_steps SET attempt_id = ? WHERE id = ? AND owner_id = ?",
                (attempt_id, step_id, ctx.owner_id),
            )

    def skip(self, ctx: OwnerContext, step_id: str) -> None:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_steps SET state = 'skipped', graded_at = ? WHERE id = ?"
                " AND owner_id = ? AND state IN ('pending', 'asked')",
                (self.clock.now().isoformat(), step_id, ctx.owner_id),
            )

    def advance(self, ctx: OwnerContext, run: dict) -> dict:
        """Move to the next step. Returns the updated run."""
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_runs SET position = position + 1 WHERE id = ? AND owner_id = ?",
                (run["id"], ctx.owner_id),
            )
        return self.get(ctx, run["id"])

    def finish(self, ctx: OwnerContext, run_id: str, state: str, summary: dict) -> dict:
        with self.db.write() as conn:
            conn.execute(
                "UPDATE engine_runs SET state = ?, summary_json = ?, ended_at = ?"
                " WHERE id = ? AND owner_id = ? AND state = 'active'",
                (state, json.dumps(summary), self.clock.now().isoformat(), run_id, ctx.owner_id),
            )
        return self.get(ctx, run_id)
