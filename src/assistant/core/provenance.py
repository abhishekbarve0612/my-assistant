"""Provenance: explicit rows saying where a record came from or what it refers to."""

import sqlite3

from assistant.core.clock import Clock
from assistant.core.contracts import OwnerContext

Ref = tuple[str, str]  # (kind, id)


def link(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    source: Ref,
    target: Ref,
    relation: str,
    clock: Clock,
) -> None:
    conn.execute(
        "INSERT INTO provenance_links"
        " (owner_id, from_kind, from_id, to_kind, to_id, relation, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (ctx.owner_id, *source, *target, relation, clock.now().isoformat()),
    )


def links_from(conn: sqlite3.Connection, ctx: OwnerContext, source: Ref) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT to_kind, to_id, relation FROM provenance_links"
        " WHERE owner_id = ? AND from_kind = ? AND from_id = ? ORDER BY id",
        (ctx.owner_id, *source),
    ).fetchall()


def links_to(conn: sqlite3.Connection, ctx: OwnerContext, target: Ref) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT from_kind, from_id, relation FROM provenance_links"
        " WHERE owner_id = ? AND to_kind = ? AND to_id = ? ORDER BY id",
        (ctx.owner_id, *target),
    ).fetchall()
