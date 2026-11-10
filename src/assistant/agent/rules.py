"""Study rules: short standing instructions the owner wrote for how a session should run.

"Don't explain up front", "give feedback after every answer". They belong to a workspace and
apply to every study thread in it. A thread may carry its own list instead (an override); a
reset hands it back to the workspace's. The rules are sent with every turn, last in the
volatile layer, where a small model weights them most, and the model never edits them.
"""

from __future__ import annotations

import sqlite3
import uuid

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

MAX_RULES = 8
MAX_RULE_CHARS = 200

HEADER = (
    "Rules the owner set for this session. Follow every one in every reply; they outrank"
    " your usual habits:"
)


def clean(rules: list[str]) -> list[str]:
    """Trimmed, non-empty, de-duplicated rules in order, within the limits."""
    seen, out = set(), []
    for text in rules:
        text = " ".join(str(text).split())
        if not text:
            continue
        if len(text) > MAX_RULE_CHARS:
            raise DomainError("invalid", f"A rule needs at most {MAX_RULE_CHARS} characters.")
        if text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    if len(out) > MAX_RULES:
        raise DomainError("invalid", f"At most {MAX_RULES} rules.")
    return out


class StudyRules:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    # Reading

    def workspace_rules(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            self._workspace(conn, ctx, workspace_id)
            return self._rows(conn, ctx, workspace_id, None)

    def thread_rules(self, ctx: OwnerContext, thread_id: str) -> dict:
        """The thread's view: its own list when it overrides, otherwise the workspace's."""
        with self.db.read() as conn:
            thread = self._thread(conn, ctx, thread_id)
            override = bool(thread["rules_override"])
            own = self._rows(conn, ctx, thread["workspace_id"], thread_id) if override else []
            shared = self._rows(conn, ctx, thread["workspace_id"], None)
        return {
            "override": override,
            "rules": own if override else shared,
            "workspace_rules": shared,
        }

    def effective(self, ctx: OwnerContext, workspace_id: str, thread_id: str | None) -> list[str]:
        with self.db.read() as conn:
            override = False
            if thread_id:
                row = conn.execute(
                    "SELECT rules_override FROM threads WHERE id = ? AND owner_id = ?",
                    (thread_id, ctx.owner_id),
                ).fetchone()
                override = bool(row and row["rules_override"])
            rows = self._rows(conn, ctx, workspace_id, thread_id if override else None)
        return [row["text"] for row in rows]

    def context_block(self, ctx: OwnerContext, workspace_id: str, thread_id: str | None) -> str:
        rules = self.effective(ctx, workspace_id, thread_id)
        if not rules:
            return ""
        return HEADER + "\n" + "\n".join(f"- {rule}" for rule in rules)

    # Writing

    def set_workspace_rules(
        self, ctx: OwnerContext, workspace_id: str, rules: list[str]
    ) -> list[dict]:
        rules = clean(rules)
        with self.db.write() as conn:
            self._workspace(conn, ctx, workspace_id)
            self._replace(conn, ctx, workspace_id, None, rules)
            return self._rows(conn, ctx, workspace_id, None)

    def set_thread_rules(self, ctx: OwnerContext, thread_id: str, rules: list[str]) -> dict:
        """Give the thread its own list. From now on it ignores later changes to the
        workspace's."""
        rules = clean(rules)
        with self.db.write() as conn:
            thread = self._thread(conn, ctx, thread_id)
            self._replace(conn, ctx, thread["workspace_id"], thread_id, rules)
            conn.execute("UPDATE threads SET rules_override = 1 WHERE id = ?", (thread_id,))
        return self.thread_rules(ctx, thread_id)

    def reset_thread_rules(self, ctx: OwnerContext, thread_id: str) -> dict:
        """Hand the thread back to the workspace's rules."""
        with self.db.write() as conn:
            thread = self._thread(conn, ctx, thread_id)
            self._replace(conn, ctx, thread["workspace_id"], thread_id, [])
            conn.execute("UPDATE threads SET rules_override = 0 WHERE id = ?", (thread_id,))
        return self.thread_rules(ctx, thread_id)

    # Internals

    def _replace(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        thread_id: str | None,
        rules: list[str],
    ) -> None:
        conn.execute(
            "DELETE FROM study_rules WHERE owner_id = ? AND workspace_id = ? AND thread_id IS ?",
            (ctx.owner_id, workspace_id, thread_id),
        )
        now = self.clock.now().isoformat()
        for position, text in enumerate(rules):
            conn.execute(
                "INSERT INTO study_rules (id, owner_id, workspace_id, thread_id, position, text,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, ctx.owner_id, workspace_id, thread_id, position, text, now),
            )

    @staticmethod
    def _rows(
        conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, thread_id: str | None
    ) -> list[dict]:
        rows = conn.execute(
            "SELECT id, text FROM study_rules"
            " WHERE owner_id = ? AND workspace_id = ? AND thread_id IS ? ORDER BY position",
            (ctx.owner_id, workspace_id, thread_id),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> None:
        row = conn.execute(
            "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
            (workspace_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That workspace was not found.")

    @staticmethod
    def _thread(conn: sqlite3.Connection, ctx: OwnerContext, thread_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT workspace_id, rules_override FROM threads WHERE id = ? AND owner_id = ?",
            (thread_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That thread was not found.")
        return row
