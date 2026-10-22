"""Session purpose (V3 task D1): an intention per thread, and tangents parked for later.

When a thread starts he can write one line on what the session is for. The turn's context
carries it, and the bookmark for that study session shows whether he met it (he says so;
nothing is guessed). When the conversation drifts, the assistant may offer to park the
tangent with the `park_tangent` tool, which only proposes: a tangent is parked when he taps
it, or when he parks one himself. A parked tangent links back to its message and can become
a to-do or a new thread.
"""

from __future__ import annotations

import sqlite3
import uuid

from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.usage.service import StudySessions
from assistant.workspaces.service import WorkspaceService

MAX_INTENTION = 300
MAX_TANGENT = 300
STATUSES = ("met", "partly", "not_met")
STATUS_WORDS = {"open": "not marked yet", "met": "done", "partly": "partly done",
                "not_met": "not done"}  # fmt: skip


class FocusService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    # Intentions

    def set_intention(self, ctx: OwnerContext, thread_id: str, text: str, request_id: str) -> dict:
        text = clean_text(text, "The intention", MAX_INTENTION)
        session = StudySessions(self.db, self.clock).current(ctx)

        def mutation(conn: sqlite3.Connection) -> dict:
            thread = _thread(conn, ctx, thread_id)
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO thread_intentions (thread_id, owner_id, workspace_id,"
                " study_session_id, text, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, 'open', ?, ?) ON CONFLICT (thread_id) DO UPDATE SET"
                " text = excluded.text, status = 'open', study_session_id ="
                " excluded.study_session_id, updated_at = excluded.updated_at, closed_at = NULL",
                (thread_id, ctx.owner_id, thread["workspace_id"], session, text, now, now),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn,
                ctx,
                request_id,
                "intention.set",
                {"thread_id": thread_id, "text": text},
                mutation,
                self.clock,
            )
            return _intention(conn, ctx, thread_id)

    def close_intention(
        self, ctx: OwnerContext, thread_id: str, status: str, request_id: str
    ) -> dict:
        """He says whether the session did what it was for."""
        if status not in STATUSES:
            raise DomainError("invalid", f"Status must be one of {', '.join(STATUSES)}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            if _intention(conn, ctx, thread_id) is None:
                raise not_found("intention")
            now = stamp(self.clock.now())
            conn.execute(
                "UPDATE thread_intentions SET status = ?, closed_at = ?, updated_at = ?"
                " WHERE thread_id = ?",
                (status, now, now, thread_id),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn,
                ctx,
                request_id,
                "intention.close",
                {"thread_id": thread_id, "status": status},
                mutation,
                self.clock,
            )
            return _intention(conn, ctx, thread_id)

    def intention(self, ctx: OwnerContext, thread_id: str) -> dict | None:
        with self.db.read() as conn:
            _thread(conn, ctx, thread_id)
            return _intention(conn, ctx, thread_id)

    # Tangents

    def propose_tangent(
        self, ctx: OwnerContext, thread_id: str, message_id: str | None, text: str, request_id: str
    ) -> dict:
        """The assistant's offer. It waits for his tap."""
        return self._add(ctx, thread_id, message_id, text, "assistant", request_id)

    def park(
        self, ctx: OwnerContext, thread_id: str, message_id: str | None, text: str, request_id: str
    ) -> dict:
        """He parks one himself."""
        return self._add(ctx, thread_id, message_id, text, "owner", request_id)

    def _add(
        self,
        ctx: OwnerContext,
        thread_id: str,
        message_id: str | None,
        text: str,
        origin: str,
        request_id: str,
    ) -> dict:
        text = clean_text(text, "The tangent", MAX_TANGENT)

        def mutation(conn: sqlite3.Connection) -> dict:
            thread = _thread(conn, ctx, thread_id)
            if message_id is not None:
                found = conn.execute(
                    "SELECT 1 FROM messages WHERE id = ? AND thread_id = ? AND owner_id = ?",
                    (message_id, thread_id, ctx.owner_id),
                ).fetchone()
                if found is None:
                    raise not_found("message")
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO parked_tangents (id, owner_id, workspace_id, thread_id, message_id,"
                " text, state, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?)",
                (
                    new_id, ctx.owner_id, thread["workspace_id"], thread_id, message_id, text,
                    "proposed" if origin == "assistant" else "parked", origin, now, now,
                ),
            )  # fmt: skip
            return {"id": new_id}

        payload = {"thread_id": thread_id, "message_id": message_id, "text": text}
        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, f"tangent.{origin}", payload, mutation, self.clock
            )
            return _tangent_json(_tangent(conn, ctx, made["id"]))

    def decide(self, ctx: OwnerContext, tangent_id: str, action: str, request_id: str) -> dict:
        """park (accept the offer), dismiss, or done (dealt with)."""
        moves = {
            "park": (("proposed",), "parked"),
            "dismiss": (("proposed", "parked"), "dismissed"),
            "done": (("parked",), "done"),
        }
        if action not in moves:
            raise DomainError("invalid", f"Action must be one of {', '.join(moves)}.")
        sources, target = moves[action]

        def mutation(conn: sqlite3.Connection) -> dict:
            row = _tangent(conn, ctx, tangent_id)
            if row["state"] == target:
                return {}
            if row["state"] not in sources:
                raise DomainError("conflict", f"This tangent is already {row['state']}.")
            conn.execute(
                "UPDATE parked_tangents SET state = ?, updated_at = ? WHERE id = ?",
                (target, stamp(self.clock.now()), tangent_id),
            )
            return {}

        with self.db.write() as conn:
            apply_once(
                conn,
                ctx,
                request_id,
                f"tangent.{action}",
                {"id": tangent_id},
                mutation,
                self.clock,
            )
            return _tangent_json(_tangent(conn, ctx, tangent_id))

    def convert(self, ctx: OwnerContext, tangent_id: str, to: str, request_id: str) -> dict:
        """A parked tangent becomes his own to-do, or a new thread in the same workspace."""
        if to not in ("todo", "thread"):
            raise DomainError("invalid", "A tangent can become a to-do or a thread.")
        with self.db.read() as conn:
            row = _tangent(conn, ctx, tangent_id)
        if row["state"] == "converted":
            return _tangent_json(row)
        if row["state"] != "parked":
            raise DomainError("conflict", "Park the tangent first.")
        if to == "todo":
            draft = ActionDraft(
                kind="todo",
                goal_id=None,
                title=row["text"][:200],
                reason="A tangent you parked in a conversation.",
                minutes=15,
                finish_condition="Looked into it.",
                smaller_version=None,
                origin_message_id=row["message_id"],
            )
            made = CoachingService(self.db, self.clock).create(
                ctx, row["workspace_id"], draft, f"{request_id}:todo"
            )
        else:
            made = WorkspaceService(self.db, self.clock).create_thread(
                ctx, row["workspace_id"], row["text"][:200], "tutor", f"{request_id}:thread"
            )
        with self.db.write() as conn:
            conn.execute(
                "UPDATE parked_tangents SET state = 'converted', converted_kind = ?,"
                " converted_id = ?, updated_at = ? WHERE id = ? AND state = 'parked'",
                (to, made["id"], stamp(self.clock.now()), tangent_id),
            )
            return _tangent_json(_tangent(conn, ctx, tangent_id))

    def tangents(
        self, ctx: OwnerContext, workspace_id: str, thread_id: str | None = None
    ) -> list[dict]:
        """Proposed and parked tangents, newest first."""
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM parked_tangents WHERE owner_id = ? AND workspace_id = ?"
                " AND state IN ('proposed', 'parked') AND (? IS NULL OR thread_id = ?)"
                " ORDER BY created_at DESC, rowid DESC",
                (ctx.owner_id, workspace_id, thread_id, thread_id),
            ).fetchall()
            return [_tangent_json(row) for row in rows]

    # For other modules

    def session_intentions(
        self, ctx: OwnerContext, workspace_id: str, study_session_id: str | None
    ) -> list[dict]:
        """Intentions set in one study session, for its bookmark."""
        if study_session_id is None:
            return []
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT i.*, t.title FROM thread_intentions i JOIN threads t ON t.id = i.thread_id"
                " WHERE i.owner_id = ? AND i.workspace_id = ? AND i.study_session_id = ?"
                " ORDER BY i.created_at",
                (ctx.owner_id, workspace_id, study_session_id),
            ).fetchall()
            return [_intention_json(row) | {"thread_title": row["title"]} for row in rows]

    def context_block(self, ctx: OwnerContext, thread_id: str) -> str:
        """The turn's reminder of what the session is for."""
        with self.db.read() as conn:
            found = _intention(conn, ctx, thread_id)
            parked = conn.execute(
                "SELECT COUNT(*) FROM parked_tangents WHERE thread_id = ? AND owner_id = ?"
                " AND state = 'parked'",
                (thread_id, ctx.owner_id),
            ).fetchone()[0]
        if found is None or found["status"] != "open":
            return ""
        lines = [
            f"The owner's intention for this session: {found['text']}",
            "Keep the session on it. If the conversation drifts to something that deserves its"
            " own time, you may offer to park it with park_tangent (the owner decides); then"
            " come back to the intention.",
        ]
        if parked:
            lines.append(f"Tangents parked in this thread so far: {parked}.")
        return "\n".join(lines)


def _thread(conn: sqlite3.Connection, ctx: OwnerContext, thread_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM threads WHERE id = ? AND owner_id = ?", (thread_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("thread")
    return row


def _intention(conn: sqlite3.Connection, ctx: OwnerContext, thread_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM thread_intentions WHERE thread_id = ? AND owner_id = ?",
        (thread_id, ctx.owner_id),
    ).fetchone()
    return _intention_json(row) if row else None


def _intention_json(row: sqlite3.Row) -> dict:
    return {
        "thread_id": row["thread_id"],
        "workspace_id": row["workspace_id"],
        "text": row["text"],
        "status": row["status"],
        "status_text": STATUS_WORDS[row["status"]],
        "created_at": row["created_at"],
        "closed_at": row["closed_at"],
    }


def _tangent(conn: sqlite3.Connection, ctx: OwnerContext, tangent_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM parked_tangents WHERE id = ? AND owner_id = ?", (tangent_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("tangent")
    return row


def _tangent_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "thread_id": row["thread_id"],
        "message_id": row["message_id"],
        "text": row["text"],
        "state": row["state"],
        "origin": row["origin"],
        "converted_kind": row["converted_kind"],
        "converted_id": row["converted_id"],
        "created_at": row["created_at"],
    }


def _exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM parked_tangents WHERE id = ? AND owner_id = ?",
            (ref["id"], ctx.owner_id),
        ).fetchone()
        is not None
    )


refs.register("tangent", _exists)
