"""Bounded background preparation (V3 task F1).

For an active goal with work coming up, the assistant prepares one useful thing ahead of
time: the next exercise for an open misconception in that workspace, or the best reference
from his own library for the upcoming piece of work. Limits follow decision 7: at most two a
day, on the background tier, inside the daily spending cap, and only for active goals.

Each preparation records a hash of what it was prepared from: the goal's state and revision
and the target's revision. When the job runs it checks again first; if the goal was paused or
anything changed, it is cancelled before it spends anything. Results arrive as quiet inbox
cards he can open or dismiss.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid

from assistant.continuity.scope import not_found, owner_today
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.learning.exercises import Exercises
from assistant.retrieval.service import RetrievalService

PREP_JOB = "prep.run"
MAX_PER_DAY = 2


class Preparation:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def tick(self, ctx: OwnerContext) -> dict | None:
        """Queue at most one preparation, if today's limit allows and something is worth it."""
        with self.db.read() as conn:
            today = owner_today(conn, ctx, self.clock).isoformat()
            used = conn.execute(
                "SELECT COUNT(*) FROM preparations WHERE owner_id = ? AND local_date = ?",
                (ctx.owner_id, today),
            ).fetchone()[0]
            if used >= MAX_PER_DAY:
                return None
            pick = _candidate(conn, ctx)
        if pick is None:
            return None
        new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO preparations (id, owner_id, workspace_id, goal_id, action_id, kind,"
                " target_id, inputs_hash, state, local_date, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)",
                (
                    new_id, ctx.owner_id, pick["workspace_id"], pick["goal_id"],
                    pick["action_id"], pick["kind"], pick["target_id"],
                    _inputs_hash(conn, pick), today, now, now,
                ),
            )  # fmt: skip
        job = self.jobs.enqueue(
            ctx, pick["workspace_id"], PREP_JOB, {"id": new_id}, f"prep:{new_id}"
        )
        with self.db.write() as conn:
            conn.execute("UPDATE preparations SET job_id = ? WHERE id = ?", (job.id, new_id))
        return self.get(ctx, new_id)

    def dismiss(self, ctx: OwnerContext, preparation_id: str) -> dict:
        with self.db.write() as conn:
            _row(conn, ctx, preparation_id)
            conn.execute(
                "UPDATE preparations SET state = 'dismissed', updated_at = ? WHERE id = ?",
                (stamp(self.clock.now()), preparation_id),
            )
        return self.get(ctx, preparation_id)

    def get(self, ctx: OwnerContext, preparation_id: str) -> dict:
        with self.db.read() as conn:
            return _json(conn, _row(conn, ctx, preparation_id))

    def ready(self, ctx: OwnerContext, workspace_id: str | None = None) -> list[dict]:
        """What was prepared and not dismissed: the quiet inbox cards."""
        sql = "SELECT * FROM preparations WHERE owner_id = ? AND state = 'ready'"
        args: list = [ctx.owner_id]
        if workspace_id:
            sql += " AND workspace_id = ?"
            args.append(workspace_id)
        with self.db.read() as conn:
            rows = conn.execute(sql + " ORDER BY created_at DESC, rowid DESC", args).fetchall()
            return [_json(conn, row) for row in rows]


def tick_all(service: Preparation) -> None:
    with service.db.read() as conn:
        owners = [row["id"] for row in conn.execute("SELECT id FROM owners")]
    for owner_id in owners:
        service.tick(OwnerContext(owner_id=owner_id, auth_session_id="worker:prep"))


def _candidate(conn: sqlite3.Connection, ctx: OwnerContext) -> dict | None:
    """The first active goal with upcoming work that has nothing prepared for it yet."""
    rows = conn.execute(
        "SELECT a.id AS action_id, a.title, a.workspace_id, g.id AS goal_id FROM actions a"
        " JOIN goals g ON g.id = a.goal_id JOIN workspaces w ON w.id = a.workspace_id"
        " WHERE a.owner_id = ? AND g.state = 'active' AND a.state IN ('accepted', 'in_progress')"
        " AND a.personal = 0 AND w.archived_at IS NULL"
        " ORDER BY COALESCE(a.planned_on, a.due_at, a.created_at), a.rowid",
        (ctx.owner_id,),
    ).fetchall()
    for row in rows:
        base = {"workspace_id": row["workspace_id"], "goal_id": row["goal_id"]}
        live = conn.execute(
            "SELECT m.id FROM misconceptions m WHERE m.owner_id = ? AND m.workspace_id = ?"
            " AND m.state IN ('open', 'repairing') AND NOT EXISTS (SELECT 1 FROM exercises e"
            " WHERE e.misconception_id = m.id AND e.state IN ('preparing', 'ready'))"
            " ORDER BY m.updated_at DESC",
            (ctx.owner_id, row["workspace_id"]),
        ).fetchall()
        base = {**base, "action_id": row["action_id"]}
        for item in live:
            if not _prepared(conn, ctx, "exercise", item["id"]):
                return {**base, "kind": "exercise", "target_id": item["id"]}
        if not _prepared(conn, ctx, "reference", row["action_id"]):
            return {**base, "kind": "reference", "target_id": row["action_id"]}
    return None


def _prepared(conn: sqlite3.Connection, ctx: OwnerContext, kind: str, target_id: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM preparations WHERE owner_id = ? AND kind = ? AND target_id = ?"
            " AND state != 'cancelled'",
            (ctx.owner_id, kind, target_id),
        ).fetchone()
        is not None
    )


def _inputs_hash(conn: sqlite3.Connection, pick: dict | sqlite3.Row) -> str:
    """What the preparation depends on; any change cancels it before it spends anything."""
    goal = conn.execute(
        "SELECT state, revision FROM goals WHERE id = ?", (pick["goal_id"],)
    ).fetchone()
    parts = [goal["state"], goal["revision"]] if goal else ["gone"]
    if pick["kind"] == "exercise":
        target = conn.execute(
            "SELECT state, statement FROM misconceptions WHERE id = ?", (pick["target_id"],)
        ).fetchone()
        # Preparing an exercise moves an open misconception to repairing; that's not a change.
        state = target and ("open" if target["state"] == "repairing" else target["state"])
        parts += [state, target["statement"]] if target else ["gone"]
    action = conn.execute(
        "SELECT state, title, revision FROM actions WHERE id = ?", (pick["action_id"],)
    ).fetchone()
    parts += [action["state"], action["title"], action["revision"]] if action else ["gone"]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


# The job


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT p.*, a.title AS action_title FROM preparations p"
            " LEFT JOIN actions a ON a.id = p.action_id WHERE p.id = ? AND p.owner_id = ?",
            (job.payload["id"], job.owner_id),
        ).fetchone()
        if row is None or row["state"] != "queued":
            return {"gone": True}
        goal = conn.execute("SELECT state FROM goals WHERE id = ?", (row["goal_id"],)).fetchone()
        changed = (
            goal is None
            or goal["state"] != "active"
            or (_inputs_hash(conn, row) != row["inputs_hash"])
        )
    at = stamp(clock.now())
    if changed:
        return {
            "state": "cancelled",
            "reason": "The goal or its work changed before it ran.",
            "at": at,
        }
    if row["kind"] == "exercise":
        try:
            made = Exercises(db, clock, runtime.service).request(
                job.ctx,
                "misconception",
                row["target_id"],
                f"prep-exercise:{row['id']}",
                no_rush=True,  # prepared ahead of time: the batch API is fine
            )
        except DomainError as refused:
            return {"state": "skipped", "reason": refused.message, "at": at}
        return {"state": "ready", "result": {"exercise_id": made["id"]}, "at": at}
    retrieval = RetrievalService(db, clock)
    hits = retrieval.search(job.ctx, row["workspace_id"], row["action_title"] or "", 3)
    if not hits:
        return {"state": "empty", "reason": "Nothing in your library matched it.", "at": at}
    best = hits[0]
    return {
        "state": "ready",
        "at": at,
        "result": {
            "source_id": best.source_id,
            "revision": best.revision,
            "location_id": best.location_id,
            "kind": best.kind,
            "title": best.title,
            "heading": best.heading,
            "excerpt": best.text[:400],
        },
    }


def _publish(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        conn.execute(
            "UPDATE preparations SET state = ?, reason = ?, result_json = ?, updated_at = ?"
            " WHERE id = ? AND owner_id = ? AND state = 'queued'",
            (
                result["state"], result.get("reason"), json.dumps(result.get("result", {})),
                result["at"], job.payload["id"], job.owner_id,
            ),
        )  # fmt: skip

    return publish


# JSON


def _row(conn: sqlite3.Connection, ctx: OwnerContext, preparation_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM preparations WHERE id = ? AND owner_id = ?", (preparation_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("preparation")
    return row


def _json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    goal = conn.execute("SELECT title FROM goals WHERE id = ?", (row["goal_id"],)).fetchone()
    action = conn.execute("SELECT title FROM actions WHERE id = ?", (row["action_id"],)).fetchone()
    target = None
    if row["kind"] == "exercise":
        found = conn.execute(
            "SELECT statement FROM misconceptions WHERE id = ?", (row["target_id"],)
        ).fetchone()
        target = found["statement"] if found else None
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "goal_id": row["goal_id"],
        "goal_title": goal["title"] if goal else None,
        "action_id": row["action_id"],
        "action_title": action["title"] if action else None,
        "kind": row["kind"],
        "target_id": row["target_id"],
        "target_label": target,
        "state": row["state"],
        "reason": row["reason"],
        "result": json.loads(row["result_json"]),
        "local_date": row["local_date"],
        "created_at": row["created_at"],
    }


register(PREP_JOB, Handler(run=_run, publish=_publish))
