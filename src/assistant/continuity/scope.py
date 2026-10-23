"""Small scope helpers shared by the learning, continuity, and mentor modules."""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext


def not_found(kind: str) -> DomainError:
    return DomainError("not_found", f"That {kind} was not found.")


def require_workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
        (workspace_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise not_found("workspace")


def is_personal_workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> bool:
    row = conn.execute(
        "SELECT personal FROM workspaces WHERE id = ? AND owner_id = ?",
        (workspace_id, ctx.owner_id),
    ).fetchone()
    return bool(row and row["personal"])


def owner_today(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock) -> date:
    row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
    if row is None:
        raise not_found("owner")
    return clock.local_date(row["timezone"])


def clean_text(value: str, field: str, limit: int, *, required: bool = True) -> str:
    if not isinstance(value, str):
        raise DomainError("invalid", f"{field} must be text.")
    value = value.strip()
    if (required and not value) or len(value) > limit:
        low = 1 if required else 0
        raise DomainError("invalid", f"{field} needs {low} to {limit} characters.")
    return value


def dumps(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))
