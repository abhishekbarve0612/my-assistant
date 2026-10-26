"""Prep for a specific job (scope review item 21): paste a posting, get a gap map against
your own records and a 1-3 week plan, and add the plan to your goals when it looks right.

Making the map is a background job (jobprep/jobs.py). The plan stays a suggestion until
`adopt`, which makes one goal and an action per plan item, each due at the end of its week.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.coaching.models import ActionDraft
from assistant.coaching.service import (
    insert_action,
    new_revision,
    owner_timezone,
    require_workspace,
)
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.service import JobService

JOB_KIND = "jobprep.analyse"
MAX_POSTING = 20_000
MAX_TITLE = 120


class JobPreps:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def create(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        title: str,
        company: str | None,
        description: str,
        weeks: int,
        request_id: str,
    ) -> dict:
        title, company = title.strip()[:MAX_TITLE], (company or "").strip()[:MAX_TITLE] or None
        description = description.strip()
        if not title:
            raise DomainError("invalid", "Give the job a title.")
        if not 200 <= len(description) <= MAX_POSTING:
            raise DomainError(
                "invalid", f"Paste the whole posting: 200 to {MAX_POSTING:,} characters."
            )
        if weeks not in (1, 2, 3):
            raise DomainError("invalid", "A plan is one, two or three weeks.")

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            prep_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO job_preps (id, owner_id, workspace_id, title, company, description,"
                " weeks, state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'analysing', ?, ?)",
                (prep_id, ctx.owner_id, workspace_id, title, company, description, weeks, now,
                 now),
            )  # fmt: skip
            return {"id": prep_id}

        payload = {"workspace_id": workspace_id, "title": title, "weeks": weeks}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "job_prep.create", payload, mutation, self.clock
            )
        self.jobs.enqueue(
            ctx, workspace_id, JOB_KIND, {"prep_id": made["id"]}, f"job_prep:{made['id']}"
        )
        return self.get(ctx, made["id"])

    def get(self, ctx: OwnerContext, prep_id: str) -> dict:
        with self.db.read() as conn:
            return _json(conn, _row(conn, ctx, prep_id))

    def list(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM job_preps WHERE owner_id = ? ORDER BY created_at DESC LIMIT 20",
                (ctx.owner_id,),
            ).fetchall()
            return [_json(conn, row, full=False) for row in rows]

    def adopt(self, ctx: OwnerContext, prep_id: str, request_id: str) -> dict:
        """Make the plan real: one goal, and an action per item due at the end of its week."""

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, prep_id)
            if row["state"] != "ready":
                raise DomainError("conflict", "The gap map isn't ready yet.")
            if row["goal_id"] is not None:
                raise DomainError("conflict", "This plan is already in your goals.")
            now = self.clock.now()
            goal_id, at = uuid.uuid4().hex, stamp(now)
            title = f"Prepare for {row['title']}" + (
                f" at {row['company']}" if row["company"] else ""
            )
            conn.execute(
                "INSERT INTO goals (id, owner_id, workspace_id, title, personal, state, revision,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, 0, 'active', ?, ?, ?)",
                (goal_id, ctx.owner_id, row["workspace_id"], title[:200], new_revision(), at, at),
            )
            zone = ZoneInfo(owner_timezone(conn, ctx))
            start = now.astimezone(zone).date()
            skills = {s["key"]: s for s in json.loads(row["skills_json"])}
            for item in _plan(row)["items"]:
                skill = skills.get(item["skill"]) if item["skill"] else None
                due = datetime.combine(start + timedelta(days=7 * item["week"] - 1), time(20), zone)
                reason = (
                    f"{skill['label']}: {skill['evidence']['why']}"
                    if skill
                    else f"Week {item['week']} rehearsal for {row['title']}."
                )
                draft = ActionDraft(
                    kind="commitment",
                    goal_id=goal_id,
                    title=item["title"][:200],
                    reason=reason[:500],
                    minutes=item["minutes"],
                    finish_condition=item["finish"],
                    smaller_version=None,
                    origin_message_id=None,
                    due_at=due,
                )
                insert_action(
                    conn, ctx, row["workspace_id"], draft, state="accepted",
                    created_by="assistant", clock=self.clock,
                )  # fmt: skip
            conn.execute(
                "UPDATE job_preps SET goal_id = ?, updated_at = ? WHERE id = ?",
                (goal_id, at, prep_id),
            )
            return {"id": prep_id}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "job_prep.adopt", {"id": prep_id}, mutation, self.clock
            )
        return self.get(ctx, prep_id)

    def delete(self, ctx: OwnerContext, prep_id: str) -> None:
        """Forget the posting and its map. A plan already in your goals stays there."""
        with self.db.write() as conn:
            _row(conn, ctx, prep_id)
            conn.execute("DELETE FROM job_preps WHERE id = ?", (prep_id,))


def _row(conn: sqlite3.Connection, ctx: OwnerContext, prep_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM job_preps WHERE id = ? AND owner_id = ?", (prep_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That job prep was not found.")
    return row


def _json(conn: sqlite3.Connection, row: sqlite3.Row, full: bool = True) -> dict:
    skills = json.loads(row["skills_json"])
    state, problem = row["state"], row["problem"]
    if state == "analysing":  # a job that gave up leaves the record waiting; say so
        job = conn.execute(
            "SELECT state FROM jobs WHERE owner_id = ? AND request_id = ?",
            (row["owner_id"], f"job_prep:{row['id']}"),
        ).fetchone()
        if job is not None and job["state"] == "failed":
            state, problem = "failed", "The gap map couldn't be made. Try again."
    found = {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "title": row["title"],
        "company": row["company"],
        "weeks": row["weeks"],
        "state": state,
        "found_by": row["found_by"],
        "role": row["role"],
        "goal_id": row["goal_id"],
        "problem": problem,
        "created_at": row["created_at"],
        "gaps": {
            level: sum(1 for s in skills if s["evidence"]["level"] == level)
            for level in ("none", "some", "strong")
        },
    }
    if full:
        made = _plan(row)
        found.update(
            description=row["description"], skills=skills, plan=made["items"], later=made["later"]
        )
    return found


def _plan(row: sqlite3.Row) -> dict:
    made = json.loads(row["plan_json"])
    return made if isinstance(made, dict) else {"items": made, "later": []}
