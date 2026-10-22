"""Daily commissions: a realistic plan for one local date, sized to declared minutes.

A plan holds at most three items: one primary commission, one short review filled from due
recall items, and optional stretch work. Accepted commitments come before new proposals and
are never silently replaced. Every change makes a new plan revision; work missed on an
earlier day is listed for a shrink/defer/drop decision instead of being carried over as debt.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Protocol

from assistant.coaching.models import ActionDraft, DailyPlan
from assistant.coaching.service import (
    draft_payload,
    insert_action,
    new_revision,
    owner_timezone,
    parse_local_date,
    require_workspace,
)
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

MAX_ITEMS = 3
MAX_RECALL = 5
RECALL_MINUTES = 2  # per question in the short-review slot
KEEP_STATES = ("accepted", "in_progress", "completed")


class AvailabilitySource(Protocol):
    """Minutes the owner said they have on a weekday (Monday is 0), from About me."""

    def minutes_for(self, ctx: OwnerContext, weekday: int) -> int | None: ...


class RecallSource(Protocol):
    """Recall items due on a local date: dicts with at least an `id`."""

    def due_on(self, ctx: OwnerContext, workspace_id: str, local_date: str) -> list[dict]: ...


class NoAvailability:
    def minutes_for(self, ctx: OwnerContext, weekday: int) -> int | None:
        return None


class NoRecall:
    def due_on(self, ctx: OwnerContext, workspace_id: str, local_date: str) -> list[dict]:
        return []


class DailyPlanner:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        availability: AvailabilitySource | None = None,
        recall: RecallSource | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.availability = availability or NoAvailability()
        self.recall = recall or NoRecall()

    def open_today(self, ctx: OwnerContext, workspace_id: str) -> DailyPlan:
        """Today's plan, made once per local date. Opening Today again returns it, adding
        work accepted since then when it still fits."""
        with self.db.read() as conn:
            local_date = self.clock.local_date(owner_timezone(conn, ctx)).isoformat()
            require_workspace(conn, ctx, workspace_id)
            existing = _current(conn, ctx, workspace_id, local_date)
            planned = set(existing.action_ids) if existing else set()
            waiting = [
                a for a in _waiting(conn, ctx, workspace_id, local_date) if a["id"] not in planned
            ]
        if existing is not None:
            room = existing.available_minutes - sum(i["minutes"] for i in existing.items)
            fits = len(existing.items) < MAX_ITEMS and any(a["minutes"] <= room for a in waiting)
            if not fits:
                return existing  # nothing new would change the plan
            # Keyed by the plan revision and the new work, so a second tab adds it once.
            request_id = f"daily-plan:{workspace_id}:{local_date}:{existing.revision}:accepted"
            try:
                return self.save(
                    ctx,
                    workspace_id,
                    local_date,
                    existing.available_minutes,
                    [],
                    existing.revision,
                    request_id,
                )
            except DomainError as exc:
                if exc.code != "stale_revision":
                    raise
                return self.get(ctx, workspace_id, local_date)
        request_id = f"daily-plan:{workspace_id}:{local_date}:new"
        try:
            return self.save(ctx, workspace_id, local_date, None, [], None, request_id)
        except DomainError as exc:
            if exc.code != "stale_revision":
                raise
            # Another tab made today's plan first; theirs is the plan.
            return self.get(ctx, workspace_id, local_date)

    def save(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        local_date: str,
        available_minutes: int | None,
        drafts: list[ActionDraft],
        expected_revision: str | None,
        request_id: str,
    ) -> DailyPlan:
        day = parse_local_date(local_date)
        if available_minutes is None:
            available_minutes = self.availability.minutes_for(ctx, day.weekday())
        if available_minutes is None:
            raise DomainError(
                "invalid", "How many minutes do you have today? No weekly availability is set."
            )
        if not 0 <= available_minutes <= 24 * 60:
            raise DomainError("invalid", "Available minutes must be between 0 and 1440.")
        due_recall = [item["id"] for item in self.recall.due_on(ctx, workspace_id, local_date)]

        def mutation(conn: sqlite3.Connection) -> dict:
            return self._build(
                conn,
                ctx,
                workspace_id,
                local_date,
                available_minutes,
                drafts,
                expected_revision,
                due_recall,
            ).to_json()

        payload = {
            "workspace_id": workspace_id,
            "local_date": local_date,
            "available_minutes": available_minutes,
            "drafts": [draft_payload(d) for d in drafts],
            "expected_revision": expected_revision,
        }
        with self.db.write() as conn:
            result = apply_once(
                conn, ctx, request_id, "daily_plan.save", payload, mutation, self.clock
            )
        return DailyPlan(**result)

    def get(self, ctx: OwnerContext, workspace_id: str, local_date: str) -> DailyPlan:
        parse_local_date(local_date)
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            plan = _current(conn, ctx, workspace_id, local_date)
        if plan is None:
            raise DomainError("not_found", "There is no plan for that day.")
        return plan

    def revisions(self, ctx: OwnerContext, workspace_id: str, local_date: str) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT r.revision, r.available_minutes, r.items_json, r.created_at"
                " FROM daily_plan_revisions r JOIN daily_plans p ON p.id = r.plan_id"
                " WHERE p.owner_id = ? AND p.workspace_id = ? AND p.local_date = ?"
                " ORDER BY r.created_at, r.rowid",
                (ctx.owner_id, workspace_id, local_date),
            ).fetchall()
        return [
            {
                "revision": row["revision"],
                "available_minutes": row["available_minutes"],
                "items": json.loads(row["items_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def _build(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        local_date: str,
        available: int,
        drafts: list[ActionDraft],
        expected_revision: str | None,
        due_recall: list[str],
    ) -> DailyPlan:
        require_workspace(conn, ctx, workspace_id)
        current = _current(conn, ctx, workspace_id, local_date)
        if (current.revision if current else None) != expected_revision:
            raise DomainError(
                "stale_revision",
                "Today's plan changed since you last saw it.",
                details={"current_revision": current.revision if current else None},
            )

        # Accepted work already in today's plan stays, whatever else changes.
        items: list[dict] = []
        if current is not None:
            for item in current.items:
                if item["action_id"] is None:
                    continue
                row = conn.execute(
                    "SELECT state, minutes FROM actions WHERE id = ?", (item["action_id"],)
                ).fetchone()
                if row is not None and row["state"] in KEEP_STATES:
                    # A shrink since the last revision frees its minutes for other work.
                    items.append({**item, "minutes": row["minutes"]})
        planned = {item["action_id"] for item in items}
        budget = available - sum(item["minutes"] for item in items)

        def has(slot: str) -> bool:
            return any(item["slot"] == slot for item in items)

        def fits(minutes: int) -> bool:
            return len(items) < MAX_ITEMS and minutes <= budget

        def place(action: dict) -> None:
            nonlocal budget
            slot = "stretch" if has("primary") else "primary"
            items.append(
                {
                    "slot": slot,
                    "action_id": action["id"],
                    "recall_ids": [],
                    "minutes": action["minutes"],
                    "optional": slot == "stretch",
                }
            )
            planned.add(action["id"])
            budget -= action["minutes"]

        def add_review() -> None:
            nonlocal budget
            if has("review") or not due_recall or len(items) >= MAX_ITEMS:
                return
            count = min(MAX_RECALL, len(due_recall), budget // RECALL_MINUTES)
            if count < 1:
                return
            items.append(
                {
                    "slot": "review",
                    "action_id": None,
                    "recall_ids": due_recall[:count],
                    "minutes": count * RECALL_MINUTES,
                    "optional": False,
                }
            )
            budget -= count * RECALL_MINUTES

        # A zero-minute day accepts no newly scheduled work.
        if available > 0:
            existing = [
                a for a in _waiting(conn, ctx, workspace_id, local_date) if a["id"] not in planned
            ]
            queue: list[dict | ActionDraft] = [*existing, *drafts]
            used: set[int] = set()

            def take(index: int) -> None:
                used.add(index)
                place(self._materialise(conn, ctx, workspace_id, queue[index]))

            # Primary first, then the short review, then optional stretch work.
            if not has("primary"):
                for index, entry in enumerate(queue):
                    if fits(_minutes_of(entry)):
                        take(index)
                        break
            add_review()
            for index, entry in enumerate(queue):
                if index not in used and fits(_minutes_of(entry)):
                    take(index)

        missed = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM actions WHERE owner_id = ? AND workspace_id = ?"
                " AND state IN ('accepted', 'in_progress') AND planned_on < ?"
                " ORDER BY planned_on, created_at",
                (ctx.owner_id, workspace_id, local_date),
            )
            if row["id"] not in planned
        ]

        now = stamp(self.clock.now())
        revision = new_revision()
        if current is None:
            plan_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO daily_plans (id, owner_id, workspace_id, local_date, revision,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (plan_id, ctx.owner_id, workspace_id, local_date, revision, now, now),
            )
        else:
            plan_id = current.id
            conn.execute(
                "UPDATE daily_plans SET revision = ?, updated_at = ? WHERE id = ?",
                (revision, now, plan_id),
            )
        conn.execute(
            "INSERT INTO daily_plan_revisions (plan_id, revision, available_minutes, items_json,"
            " missed_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (plan_id, revision, available, json.dumps(items), json.dumps(missed), now),
        )
        for action_id in planned:
            conn.execute(
                "UPDATE actions SET planned_on = ? WHERE id = ? AND owner_id = ?",
                (local_date, action_id, ctx.owner_id),
            )
        return _current(conn, ctx, workspace_id, local_date)

    def _materialise(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        entry: dict | ActionDraft,
    ) -> dict:
        if isinstance(entry, dict):
            return entry
        return insert_action(
            conn,
            ctx,
            workspace_id,
            entry,
            state="suggested",
            created_by="assistant",
            clock=self.clock,
        )


def _minutes_of(entry: dict | ActionDraft) -> int:
    return entry["minutes"] if isinstance(entry, dict) else entry.minutes


def _waiting(
    conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, local_date: str
) -> list[dict]:
    """Accepted commitments never planned yet, and deferred work whose date has come."""
    rows = conn.execute(
        "SELECT id, minutes FROM actions WHERE owner_id = ? AND workspace_id = ?"
        " AND kind != 'todo' AND ("
        "  (state IN ('accepted', 'in_progress') AND planned_on IS NULL)"
        "  OR (state = 'deferred' AND deferred_until IS NOT NULL AND deferred_until <= ?"
        "      AND (planned_on IS NULL OR planned_on < deferred_until))"
        " ) ORDER BY created_at, id",
        (ctx.owner_id, workspace_id, local_date),
    ).fetchall()
    return [dict(row) for row in rows]


def _current(
    conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, local_date: str
) -> DailyPlan | None:
    row = conn.execute(
        "SELECT p.id, p.local_date, p.revision, r.available_minutes, r.items_json, r.missed_json"
        " FROM daily_plans p JOIN daily_plan_revisions r"
        " ON r.plan_id = p.id AND r.revision = p.revision"
        " WHERE p.owner_id = ? AND p.workspace_id = ? AND p.local_date = ?",
        (ctx.owner_id, workspace_id, local_date),
    ).fetchone()
    if row is None:
        return None
    items = json.loads(row["items_json"])
    return DailyPlan(
        id=row["id"],
        local_date=row["local_date"],
        revision=row["revision"],
        available_minutes=row["available_minutes"],
        action_ids=[item["action_id"] for item in items if item["action_id"]],
        items=items,
        missed=json.loads(row["missed_json"]),
    )
