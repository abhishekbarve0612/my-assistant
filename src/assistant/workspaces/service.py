"""Workspaces, their threads, and the owner's delivery settings.

Every read and write is scoped by the caller's owner ID. Another owner's workspace is
reported as not found, so its existence never leaks.
"""

from __future__ import annotations

import sqlite3
import uuid
from typing import Literal, get_args
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once

ThreadRole = Literal["tutor", "coach", "mentor", "interviewer", "thinking_partner"]
Directness = Literal["gentle", "direct", "blunt"]
Initiative = Literal["on_request", "within_goals"]
Detail = Literal["brief", "balanced", "deep"]
Language = Literal["english", "hinglish"]
# A tone layered on directness (V3 task F4); evidence rules and care guardrails never change.
Voice = Literal["plain", "senior_engineer", "coach", "socratic", "dry_humour"]

DEFAULT_SETTINGS = {
    "directness": "direct",
    "initiative": "within_goals",
    "detail": "brief",
    "language": "english",
    "voice": "plain",
}
SETTING_CHOICES = {
    "directness": get_args(Directness),
    "initiative": get_args(Initiative),
    "detail": get_args(Detail),
    "language": get_args(Language),
    "voice": get_args(Voice),
}
MAX_TITLE = 200


def _not_found(kind: str) -> DomainError:
    return DomainError("not_found", f"That {kind} was not found.")


def _clean_title(title: str) -> str:
    title = title.strip()
    if not title or len(title) > MAX_TITLE:
        raise DomainError("invalid", f"A title needs 1 to {MAX_TITLE} characters.")
    return title


class WorkspaceService:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def create(self, ctx: OwnerContext, title: str, request_id: str) -> dict:
        title = _clean_title(title)

        def mutation(conn: sqlite3.Connection) -> dict:
            workspace = {
                "id": uuid.uuid4().hex,
                "title": title,
                "created_at": self.clock.now().isoformat(),
            }
            conn.execute(
                "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
                (workspace["id"], ctx.owner_id, title, workspace["created_at"]),
            )
            return workspace

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "workspace.create", {"title": title}, mutation, self.clock
            )

    def list(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id, title, created_at FROM workspaces"
                " WHERE owner_id = ? AND archived_at IS NULL ORDER BY created_at, id",
                (ctx.owner_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, ctx: OwnerContext, workspace_id: str) -> dict:
        with self.db.read() as conn:
            return self._get(conn, ctx, workspace_id)

    def create_thread(
        self, ctx: OwnerContext, workspace_id: str, title: str, role: str, request_id: str
    ) -> dict:
        title = _clean_title(title)
        if role not in get_args(ThreadRole):
            raise DomainError("invalid", f"Unknown role: {role}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            self._get(conn, ctx, workspace_id)
            thread = {
                "id": uuid.uuid4().hex,
                "workspace_id": workspace_id,
                "title": title,
                "role": role,
                "created_at": self.clock.now().isoformat(),
            }
            conn.execute(
                "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (thread["id"], ctx.owner_id, workspace_id, title, role, thread["created_at"]),
            )
            return thread

        payload = {"workspace_id": workspace_id, "title": title, "role": role}
        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "thread.create", payload, mutation, self.clock)

    def list_threads(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        with self.db.read() as conn:
            self._get(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT id, workspace_id, title, role, created_at FROM threads"
                " WHERE owner_id = ? AND workspace_id = ? ORDER BY created_at, id",
                (ctx.owner_id, workspace_id),
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _get(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> dict:
        row = conn.execute(
            "SELECT id, title, created_at FROM workspaces"
            " WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
            (workspace_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise _not_found("workspace")
        return dict(row)


class SettingsService:
    """Delivery preferences and timezone. Changing them never deletes history."""

    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def get(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return self._get(conn, ctx)

    def update(self, ctx: OwnerContext, changes: dict, request_id: str) -> dict:
        for key, value in changes.items():
            if key == "timezone":
                try:
                    ZoneInfo(value)
                except (ZoneInfoNotFoundError, ValueError) as exc:
                    raise DomainError("invalid", f"Unknown timezone: {value}.") from exc
            elif key not in SETTING_CHOICES or value not in SETTING_CHOICES[key]:
                raise DomainError("invalid", f"Invalid setting: {key}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            merged = {**self._get(conn, ctx), **changes}
            conn.execute(
                "INSERT INTO owner_settings"
                " (owner_id, directness, initiative, detail, language, voice, timezone,"
                " updated_at) VALUES (:owner_id, :directness, :initiative, :detail, :language,"
                " :voice, :timezone, :updated_at) ON CONFLICT(owner_id) DO UPDATE SET"
                " directness = excluded.directness, initiative = excluded.initiative,"
                " detail = excluded.detail, language = excluded.language, voice = excluded.voice,"
                " timezone = excluded.timezone, updated_at = excluded.updated_at",
                {**merged, "owner_id": ctx.owner_id, "updated_at": self.clock.now().isoformat()},
            )
            conn.execute(
                "UPDATE owners SET timezone = ? WHERE id = ?", (merged["timezone"], ctx.owner_id)
            )
            return merged

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "settings.update", changes, mutation, self.clock
            )

    @staticmethod
    def _get(conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
        row = conn.execute(
            "SELECT directness, initiative, detail, language, voice, timezone FROM owner_settings"
            " WHERE owner_id = ?",
            (ctx.owner_id,),
        ).fetchone()
        if row is not None:
            return dict(row)
        owner = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
        if owner is None:
            raise _not_found("owner")
        return {**DEFAULT_SETTINGS, "timezone": owner["timezone"]}
