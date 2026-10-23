"""Goals and actions, with explicit transitions.

The assistant only ever proposes: its drafts start as suggestions, and only an owner
transition (a tap in the UI or a canonical command such as `/done <id>`) accepts, completes,
defers, or drops one. Completing an action is not evidence of skill; evidence lives with
learning attempts.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import date, datetime

from assistant.coaching.models import (
    ACTION_KINDS,
    ACTION_STATES,
    ACTION_TRANSITIONS,
    CORRECTABLE,
    GOAL_STATES,
    GOAL_TRANSITIONS,
    ActionDraft,
)
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

MAX_TITLE = 200
MAX_TEXT = 2000
MAX_MINUTES = 8 * 60
COMMANDS = {"done": "completed", "drop": "dropped", "accept": "accepted", "start": "in_progress"}
_COMMAND = re.compile(r"^/(\w+)\s+([0-9a-f]{6,64})$")


def parse_command(text: str) -> dict | None:
    """A canonical chat command, such as `/done <action-id>`, or None for ordinary text."""
    match = _COMMAND.match(text.strip())
    if match is None or match.group(1) not in COMMANDS:
        return None
    return {"state": COMMANDS[match.group(1)], "action_id": match.group(2)}


def new_revision() -> str:
    return uuid.uuid4().hex


def owner_timezone(conn: sqlite3.Connection, ctx: OwnerContext) -> str:
    row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
    if row is None:
        raise DomainError("not_found", "That owner was not found.")
    return row["timezone"]


def require_workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
        (workspace_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That workspace was not found.")


def parse_local_date(value: str, label: str = "date") -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise DomainError("invalid", f"The {label} must look like 2026-10-22.") from exc


def _text(value: str | None, label: str, *, required: bool, limit: int = MAX_TEXT) -> str:
    value = (value or "").strip()
    if required and not value:
        raise DomainError("invalid", f"An action needs a {label}.")
    if len(value) > limit:
        raise DomainError("invalid", f"The {label} is longer than {limit} characters.")
    return value


def _minutes(value: int, *, minimum: int) -> int:
    if not isinstance(value, int) or not minimum <= value <= MAX_MINUTES:
        raise DomainError("invalid", f"Minutes must be between {minimum} and {MAX_MINUTES}.")
    return value


def goal_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "title": row["title"],
        "personal": bool(row["personal"]),
        "state": row["state"],
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def action_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "goal_id": row["goal_id"],
        "kind": row["kind"],
        "title": row["title"],
        "reason": row["reason"],
        "minutes": row["minutes"],
        "finish_condition": row["finish_condition"],
        "smaller_version": row["smaller_version"],
        "smaller_minutes": row["smaller_minutes"],
        "origin_message_id": row["origin_message_id"],
        "created_by": row["created_by"],
        "personal": bool(row["personal"]),
        "state": row["state"],
        "deferred_until": row["deferred_until"],
        "due_at": row["due_at"],
        "refs": json.loads(row["refs_json"]),
        "planned_on": row["planned_on"],
        # Completing an action never records skill evidence; attempts do (learning).
        "evidence": None,
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def draft_payload(draft: ActionDraft) -> dict:
    """The draft as plain JSON, for receipts and job payloads."""
    return {
        "kind": draft.kind,
        "goal_id": draft.goal_id,
        "title": draft.title,
        "reason": draft.reason,
        "minutes": draft.minutes,
        "finish_condition": draft.finish_condition,
        "smaller_version": draft.smaller_version,
        "smaller_minutes": draft.smaller_minutes,
        "origin_message_id": draft.origin_message_id,
        "due_at": draft.due_at.isoformat() if draft.due_at else None,
        "refs": draft.refs,
    }


def load_action(conn: sqlite3.Connection, ctx: OwnerContext, action_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM actions WHERE id = ? AND owner_id = ?", (action_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That action was not found.")
    return row


def _load_goal(conn: sqlite3.Connection, ctx: OwnerContext, goal_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM goals WHERE id = ? AND owner_id = ?", (goal_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That goal was not found.")
    return row


def insert_action(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    workspace_id: str,
    draft: ActionDraft,
    *,
    state: str,
    created_by: str,
    clock: Clock,
) -> dict:
    """Validate a draft and store it. Runs inside the caller's write transaction."""
    require_workspace(conn, ctx, workspace_id)
    if draft.kind not in ACTION_KINDS:
        raise DomainError("invalid", f"Unknown action kind: {draft.kind}.")
    todo = draft.kind == "todo"
    title = _text(draft.title, "title", required=True, limit=MAX_TITLE)
    reason = _text(draft.reason, "reason", required=not todo)
    finish = _text(draft.finish_condition, "finish condition", required=not todo)
    minimum = 0 if draft.kind in {"todo", "open_question"} else 1
    minutes = _minutes(draft.minutes, minimum=minimum)
    smaller = _text(draft.smaller_version, "smaller version", required=False) or None
    smaller_minutes = None
    if draft.smaller_minutes is not None:
        smaller_minutes = _minutes(draft.smaller_minutes, minimum=0)
    personal = True
    if draft.goal_id is not None:
        goal = conn.execute(
            "SELECT personal, state FROM goals WHERE id = ? AND owner_id = ? AND workspace_id = ?",
            (draft.goal_id, ctx.owner_id, workspace_id),
        ).fetchone()
        if goal is None or goal["state"] != "active":
            raise DomainError("invalid", "An action needs an active goal in this workspace.")
        personal = bool(goal["personal"])
    elif not todo:
        raise DomainError("invalid", "Only a to-do can exist without a goal.")
    if draft.due_at is not None and draft.due_at.tzinfo is None:
        raise DomainError("invalid", "A due time needs a timezone.")
    refs = [_clean_ref(ref) for ref in draft.refs]

    now = stamp(clock.now())
    action_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO actions (id, owner_id, workspace_id, goal_id, kind, title, reason, minutes,"
        " finish_condition, smaller_version, smaller_minutes, origin_message_id, created_by,"
        " personal, state, due_at, refs_json, revision, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            action_id,
            ctx.owner_id,
            workspace_id,
            draft.goal_id,
            draft.kind,
            title,
            reason,
            minutes,
            finish,
            smaller,
            smaller_minutes,
            draft.origin_message_id,
            created_by,
            int(personal),
            state,
            stamp(draft.due_at) if draft.due_at else None,
            json.dumps(refs),
            new_revision(),
            now,
            now,
        ),
    )
    return action_json(load_action(conn, ctx, action_id))


def _clean_ref(ref: dict) -> dict:
    if not isinstance(ref, dict) or not ref.get("kind") or not ref.get("id"):
        raise DomainError("invalid", "A material link needs a kind and an ID.")
    return {"kind": str(ref["kind"]), "id": str(ref["id"])}


class CoachingService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    # Goals

    def create_goal(
        self, ctx: OwnerContext, workspace_id: str, title: str, personal: bool, request_id: str
    ) -> dict:
        title = _text(title, "title", required=True, limit=MAX_TITLE)

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            goal_id = uuid.uuid4().hex
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO goals (id, owner_id, workspace_id, title, personal, state, revision,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
                (
                    goal_id,
                    ctx.owner_id,
                    workspace_id,
                    title,
                    int(personal),
                    new_revision(),
                    now,
                    now,
                ),
            )
            return goal_json(_load_goal(conn, ctx, goal_id))

        payload = {"workspace_id": workspace_id, "title": title, "personal": personal}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "goal.create", payload, mutation, self.clock)

    def get_goal(self, ctx: OwnerContext, goal_id: str) -> dict:
        with self.db.read() as conn:
            return goal_json(_load_goal(conn, ctx, goal_id))

    def list_goals(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM goals WHERE owner_id = ? AND workspace_id = ?"
                " ORDER BY created_at, id",
                (ctx.owner_id, workspace_id),
            ).fetchall()
        return [goal_json(row) for row in rows]

    def transition_goal(
        self, ctx: OwnerContext, goal_id: str, state: str, expected_revision: str, request_id: str
    ) -> dict:
        if state not in GOAL_STATES:
            raise DomainError("invalid", f"Unknown goal state: {state}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            return apply_goal_transition(conn, ctx, goal_id, state, expected_revision, self.clock)

        payload = {"goal_id": goal_id, "state": state, "expected_revision": expected_revision}
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "goal.transition", payload, mutation, self.clock
            )

    # Actions

    def propose(
        self, ctx: OwnerContext, workspace_id: str, draft: ActionDraft, request_id: str
    ) -> dict:
        """The assistant's draft. It stays a suggestion until the owner accepts it."""
        return self._insert(ctx, workspace_id, draft, request_id, "suggested", "assistant")

    def create(
        self, ctx: OwnerContext, workspace_id: str, draft: ActionDraft, request_id: str
    ) -> dict:
        """An action the owner wrote themselves, so it is accepted from the start."""
        return self._insert(ctx, workspace_id, draft, request_id, "accepted", "owner")

    def create_on_request(
        self, ctx: OwnerContext, workspace_id: str, draft: ActionDraft, request_id: str
    ) -> dict:
        """An action the assistant made because the owner explicitly asked for it (a
        reminder at a time): accepted from the start, and recorded as the assistant's."""
        return self._insert(ctx, workspace_id, draft, request_id, "accepted", "assistant")

    def _insert(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        draft: ActionDraft,
        request_id: str,
        state: str,
        created_by: str,
    ) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            return insert_action(
                conn,
                ctx,
                workspace_id,
                draft,
                state=state,
                created_by=created_by,
                clock=self.clock,
            )

        payload = {"workspace_id": workspace_id, "by": created_by, **draft_payload(draft)}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "action.create", payload, mutation, self.clock)

    def get_action(self, ctx: OwnerContext, action_id: str) -> dict:
        with self.db.read() as conn:
            return action_json(load_action(conn, ctx, action_id))

    def list_actions(
        self, ctx: OwnerContext, workspace_id: str | None = None, state: str | None = None
    ) -> list[dict]:
        if state is not None and state not in ACTION_STATES:
            raise DomainError("invalid", f"Unknown action state: {state}.")
        sql = "SELECT * FROM actions WHERE owner_id = ?"
        params: list = [ctx.owner_id]
        with self.db.read() as conn:
            if workspace_id is not None:
                require_workspace(conn, ctx, workspace_id)
                sql += " AND workspace_id = ?"
                params.append(workspace_id)
            if state is not None:
                sql += " AND state = ?"
                params.append(state)
            rows = conn.execute(sql + " ORDER BY created_at, id", params).fetchall()
        return [action_json(row) for row in rows]

    def transition(
        self,
        ctx: OwnerContext,
        action_id: str,
        state: str,
        expected_revision: str,
        request_id: str,
        *,
        deferred_until: str | None = None,
        changes: dict | None = None,
    ) -> dict:
        if state not in ACTION_STATES:
            raise DomainError("invalid", f"Unknown action state: {state}.")
        if deferred_until is not None:
            if state != "deferred":
                raise DomainError("invalid", "Only a deferral takes a date.")
            parse_local_date(deferred_until, "deferral date")
        changes = changes or {}
        if changes and state != "accepted":
            raise DomainError("invalid", "Corrections are made while accepting an action.")
        if set(changes) - set(CORRECTABLE):
            raise DomainError("invalid", "Only the title, minutes, and finish condition change.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = load_action(conn, ctx, action_id)
            self._check_revision(row, expected_revision)
            if state not in ACTION_TRANSITIONS[row["state"]]:
                raise DomainError("conflict", f"A {row['state']} action cannot become {state}.")
            fields = {
                "title": _text(
                    changes.get("title", row["title"]), "title", required=True, limit=MAX_TITLE
                ),
                "minutes": _minutes(changes.get("minutes", row["minutes"]), minimum=0),
                "finish_condition": _text(
                    changes.get("finish_condition", row["finish_condition"]),
                    "finish condition",
                    required=row["kind"] != "todo",
                ),
                "deferred_until": deferred_until if state == "deferred" else None,
            }
            self._update(conn, ctx, row, state, fields)
            return action_json(load_action(conn, ctx, action_id))

        payload = {
            "action_id": action_id,
            "state": state,
            "expected_revision": expected_revision,
            "deferred_until": deferred_until,
            "changes": changes,
        }
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "action.transition", payload, mutation, self.clock
            )

    def shrink(
        self, ctx: OwnerContext, action_id: str, expected_revision: str, request_id: str
    ) -> dict:
        """Swap in the smaller version: the answer to a missed or too-big action."""

        def mutation(conn: sqlite3.Connection) -> dict:
            row = load_action(conn, ctx, action_id)
            self._check_revision(row, expected_revision)
            if row["smaller_version"] is None:
                raise DomainError("conflict", "This action has no smaller version.")
            if row["state"] in {"completed", "dropped"}:
                raise DomainError("conflict", f"A {row['state']} action cannot change.")
            minutes = row["smaller_minutes"]
            if minutes is None:
                minutes = (row["minutes"] + 1) // 2
            conn.execute(
                "UPDATE actions SET title = ?, minutes = ?, smaller_version = NULL,"
                " smaller_minutes = NULL, revision = ?, updated_at = ? WHERE id = ?",
                (
                    row["smaller_version"],
                    minutes,
                    new_revision(),
                    stamp(self.clock.now()),
                    action_id,
                ),
            )
            return action_json(load_action(conn, ctx, action_id))

        payload = {"action_id": action_id, "expected_revision": expected_revision}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "action.shrink", payload, mutation, self.clock)

    def reschedule(
        self,
        ctx: OwnerContext,
        action_id: str,
        due_at: datetime | None,
        expected_revision: str,
        request_id: str,
    ) -> dict:
        """Move (or clear) an action's due time. Its reminder and calendar event follow."""
        if due_at is not None and due_at.tzinfo is None:
            raise DomainError("invalid", "A due time needs a timezone.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = load_action(conn, ctx, action_id)
            self._check_revision(row, expected_revision)
            if row["state"] in {"completed", "dropped"}:
                raise DomainError("conflict", f"A {row['state']} action cannot change.")
            conn.execute(
                "UPDATE actions SET due_at = ?, revision = ?, updated_at = ? WHERE id = ?",
                (
                    stamp(due_at) if due_at else None,
                    new_revision(),
                    stamp(self.clock.now()),
                    action_id,
                ),
            )
            return action_json(load_action(conn, ctx, action_id))

        payload = {
            "action_id": action_id,
            "due_at": due_at.isoformat() if due_at else None,
            "expected_revision": expected_revision,
        }
        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "action.reschedule", payload, mutation, self.clock
            )

    def mark_reference_unavailable(self, ctx: OwnerContext, kind: str, ref_id: str) -> int:
        """Keep a marker where a deleted source or note was linked. Returns actions changed."""
        with self.db.write() as conn:
            return mark_refs_unavailable(conn, ctx, kind, ref_id, self.clock)

    @staticmethod
    def _check_revision(row: sqlite3.Row, expected_revision: str) -> None:
        if row["revision"] != expected_revision:
            raise DomainError(
                "stale_revision",
                "This action changed since you last saw it.",
                details={"current_revision": row["revision"]},
            )

    def _update(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        row: sqlite3.Row,
        state: str,
        fields: dict,
    ) -> None:
        now = self.clock.now()
        conn.execute(
            "UPDATE actions SET state = ?, title = ?, minutes = ?, finish_condition = ?,"
            " deferred_until = ?, revision = ?, updated_at = ? WHERE id = ?",
            (
                state,
                fields["title"],
                fields["minutes"],
                fields["finish_condition"],
                fields["deferred_until"],
                new_revision(),
                stamp(now),
                row["id"],
            ),
        )
        conn.execute(
            "INSERT INTO action_transitions (owner_id, action_id, from_state, to_state, at)"
            " VALUES (?, ?, ?, ?, ?)",
            (ctx.owner_id, row["id"], row["state"], state, stamp(now)),
        )


def apply_goal_transition(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    goal_id: str,
    state: str,
    expected_revision: str | None,
    clock: Clock,
) -> dict:
    """Move a goal to a new state inside the caller's transaction."""
    row = _load_goal(conn, ctx, goal_id)
    if expected_revision is not None and row["revision"] != expected_revision:
        raise DomainError(
            "stale_revision",
            "This goal changed since you last saw it.",
            details={"current_revision": row["revision"]},
        )
    if state not in GOAL_TRANSITIONS[row["state"]]:
        raise DomainError("conflict", f"A {row['state']} goal cannot become {state}.")
    conn.execute(
        "UPDATE goals SET state = ?, revision = ?, updated_at = ? WHERE id = ?",
        (state, new_revision(), stamp(clock.now()), goal_id),
    )
    return goal_json(_load_goal(conn, ctx, goal_id))


def open_actions(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> list[dict]:
    """Accepted and in-progress work in a workspace, most relevant first (for bookmarks)."""
    rows = conn.execute(
        "SELECT id, title FROM actions WHERE owner_id = ? AND workspace_id = ?"
        " AND state IN ('accepted', 'in_progress')"
        " ORDER BY state = 'in_progress' DESC, planned_on DESC, updated_at DESC",
        (ctx.owner_id, workspace_id),
    ).fetchall()
    return [{"id": row["id"], "title": row["title"]} for row in rows]


def action_ref_available(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    """Whether a reference to an action still points at one the owner has."""
    row = conn.execute(
        "SELECT 1 FROM actions WHERE id = ? AND owner_id = ?", (ref.get("id"), ctx.owner_id)
    ).fetchone()
    return row is not None


def mark_refs_unavailable(
    conn: sqlite3.Connection, ctx: OwnerContext, kind: str, ref_id: str, clock: Clock
) -> int:
    """Inside the caller's transaction: mark links to a deleted record as unavailable."""
    changed = 0
    rows = conn.execute(
        "SELECT id, refs_json FROM actions WHERE owner_id = ? AND refs_json LIKE ?",
        (ctx.owner_id, f"%{ref_id}%"),
    ).fetchall()
    for row in rows:
        refs = json.loads(row["refs_json"])
        hit = False
        for ref in refs:
            if ref["kind"] == kind and ref["id"] == ref_id and not ref.get("unavailable"):
                ref["unavailable"] = True
                hit = True
        if hit:
            changed += 1
            conn.execute(
                "UPDATE actions SET refs_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(refs), stamp(clock.now()), row["id"]),
            )
    return changed
