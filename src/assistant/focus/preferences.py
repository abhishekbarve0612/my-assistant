"""Explanation preferences (V3 task D2): how he likes things explained, per workspace.

Feedback on an answer ("shorter", "more examples", "show code first", "use a diagram") or
the assistant noticing a stated wish becomes a proposed preference. It sticks only when he
confirms it, and he can remove it at any time. Confirmed preferences go into every turn's
context for that workspace, so removing one changes the next turn.
"""

from __future__ import annotations

import sqlite3
import uuid

from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

PRESETS = {
    "shorter": "Keep answers shorter.",
    "longer": "Go into more depth.",
    "more_examples": "Use more concrete examples.",
    "code_first": "Show the code first, then explain it.",
    "diagrams": "Explain with a simple diagram (text or Mermaid) where it helps.",
    "analogies": "Use an everyday analogy for new ideas.",
    "step_by_step": "Go step by step and check understanding before moving on.",
}
MAX_TEXT = 200
MAX_ACTIVE = 8


class Preferences:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def propose(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        request_id: str,
        *,
        preset: str | None = None,
        text: str | None = None,
        message_id: str | None = None,
        origin: str = "owner",
    ) -> dict:
        if preset is not None:
            if preset not in PRESETS:
                raise DomainError("invalid", f"Unknown preference: {preset}.")
            text = PRESETS[preset]
        text = clean_text(text or "", "The preference", MAX_TEXT)

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            same = conn.execute(
                "SELECT id FROM explanation_preferences WHERE owner_id = ? AND workspace_id = ?"
                " AND text = ? AND state IN ('proposed', 'active')",
                (ctx.owner_id, workspace_id, text),
            ).fetchone()
            if same is not None:
                return {"id": same["id"]}
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO explanation_preferences (id, owner_id, workspace_id, preset, text,"
                " state, origin, message_id, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, 'proposed', ?, ?, ?, ?)",
                (new_id, ctx.owner_id, workspace_id, preset, text, origin, message_id, now, now),
            )
            return {"id": new_id}

        payload = {"workspace_id": workspace_id, "text": text, "message_id": message_id}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, f"preference.{origin}", payload, mutation, self.clock
            )
            return _json(_row(conn, ctx, made["id"]))

    def decide(self, ctx: OwnerContext, preference_id: str, action: str, request_id: str) -> dict:
        """confirm a proposal, dismiss it, or remove a confirmed one."""
        moves = {
            "confirm": ("proposed", "active"),
            "dismiss": ("proposed", "dismissed"),
            "remove": ("active", "removed"),
        }
        if action not in moves:
            raise DomainError("invalid", f"Action must be one of {', '.join(moves)}.")
        source, target = moves[action]

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _row(conn, ctx, preference_id)
            if row["state"] == target:
                return {}
            if row["state"] != source:
                raise DomainError("conflict", f"This preference is already {row['state']}.")
            if target == "active":
                active = conn.execute(
                    "SELECT COUNT(*) FROM explanation_preferences WHERE owner_id = ?"
                    " AND workspace_id = ? AND state = 'active'",
                    (ctx.owner_id, row["workspace_id"]),
                ).fetchone()[0]
                if active >= MAX_ACTIVE:
                    raise DomainError(
                        "conflict", f"A workspace keeps at most {MAX_ACTIVE}. Remove one first."
                    )
            conn.execute(
                "UPDATE explanation_preferences SET state = ?, updated_at = ? WHERE id = ?",
                (target, stamp(self.clock.now()), preference_id),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn,
                ctx,
                request_id,
                f"preference.{action}",
                {"id": preference_id},
                mutation,
                self.clock,
            )
            return _json(_row(conn, ctx, preference_id))

    def list(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        """Proposed and confirmed preferences."""
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT * FROM explanation_preferences WHERE owner_id = ? AND workspace_id = ?"
                " AND state IN ('proposed', 'active') ORDER BY created_at, rowid",
                (ctx.owner_id, workspace_id),
            ).fetchall()
            return [_json(row) for row in rows]

    def context_block(self, ctx: OwnerContext, workspace_id: str) -> str:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT text FROM explanation_preferences WHERE owner_id = ? AND workspace_id = ?"
                " AND state = 'active' ORDER BY created_at, rowid",
                (ctx.owner_id, workspace_id),
            ).fetchall()
        if not rows:
            return ""
        lines = ["How the owner asked to have things explained in this workspace:"]
        lines += [f"- {row['text']}" for row in rows]
        return "\n".join(lines)


def _row(conn: sqlite3.Connection, ctx: OwnerContext, preference_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM explanation_preferences WHERE id = ? AND owner_id = ?",
        (preference_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise not_found("preference")
    return row


def _json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "preset": row["preset"],
        "text": row["text"],
        "state": row["state"],
        "origin": row["origin"],
        "message_id": row["message_id"],
        "created_at": row["created_at"],
    }
