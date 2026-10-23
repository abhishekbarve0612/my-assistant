"""Citations: a reference resolves to a stored location, or it is rejected.

A citation names a source (or library note), one of its revisions, and a location ID
inside that revision. It resolves only if that exact chunk is stored for the owner, so an
invented location never becomes a working link. Older revisions stay resolvable while
they are retained, even after a source leaves search.
"""

from __future__ import annotations

import sqlite3

from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.library.service import note_is_live


def _not_found() -> DomainError:
    return DomainError("not_found", "That source location was not found.")


def lookup(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    source_id: str,
    revision: str | None,
    location_id: str,
) -> dict | None:
    """The stored location, or None. `revision` None means the current revision."""
    row = conn.execute(
        "SELECT c.source_id, c.revision_id, c.location_id, c.heading, c.text, c.page,"
        " s.name AS title, s.current_revision_id, s.state FROM source_chunks c"
        " JOIN sources s ON s.id = c.source_id"
        " WHERE c.source_id = ? AND c.location_id = ? AND s.owner_id = ?"
        " AND c.revision_id = COALESCE(?, s.current_revision_id)",
        (source_id, location_id, ctx.owner_id, revision),
    ).fetchone()
    if row is not None:
        current = row["revision_id"] == row["current_revision_id"] and row["state"] == "active"
        return {
            "kind": "source",
            "source_id": row["source_id"],
            "revision": row["revision_id"],
            "location_id": row["location_id"],
            "heading": row["heading"],
            "text": row["text"],
            "page": row["page"],
            "title": row["title"],
            "current": current,
            "href": f"/sources/{row['source_id']}/locations/{row['location_id']}"
            f"?revision={row['revision_id']}",
        }
    row = conn.execute(
        "SELECT c.note_id, c.revision_id, c.location_id, c.heading, c.text, n.kind, n.title,"
        " n.current_revision_id FROM note_chunks c JOIN library_nodes n ON n.id = c.note_id"
        " JOIN workspaces w ON w.id = n.workspace_id"
        " WHERE c.note_id = ? AND c.location_id = ? AND n.owner_id = ? AND w.archived_at IS NULL"
        " AND c.revision_id = COALESCE(?, n.current_revision_id)",
        (source_id, location_id, ctx.owner_id, revision),
    ).fetchone()
    if row is None:
        return None
    current = row["revision_id"] == row["current_revision_id"] and note_is_live(
        conn, row["note_id"]
    )
    return {
        "kind": row["kind"],
        "source_id": row["note_id"],
        "revision": row["revision_id"],
        "location_id": row["location_id"],
        "heading": row["heading"],
        "text": row["text"],
        "page": None,
        "title": row["title"],
        "current": current,
        "href": f"/library/notes/{row['note_id']}#{row['location_id']}",
    }


class Citations:
    def __init__(self, db: Database) -> None:
        self.db = db

    def locations(
        self, ctx: OwnerContext, source_id: str, revision: str | None = None
    ) -> list[dict]:
        """Extracted text from one retained source revision, scoped to its owner."""
        with self.db.read() as conn:
            source = conn.execute(
                "SELECT s.id FROM sources s LEFT JOIN workspaces w ON w.id = s.workspace_id"
                " WHERE s.id = ? AND s.owner_id = ? AND s.state != 'deleted'"
                " AND (s.workspace_id IS NULL OR w.archived_at IS NULL)",
                (source_id, ctx.owner_id),
            ).fetchone()
            if source is None:
                raise _not_found()
            rows = conn.execute(
                "SELECT c.location_id FROM source_chunks c JOIN sources s ON s.id = c.source_id"
                " WHERE s.id = ? AND s.owner_id = ?"
                " AND c.revision_id = COALESCE(?, s.current_revision_id)"
                " ORDER BY c.ordinal LIMIT 500",
                (source_id, ctx.owner_id, revision),
            ).fetchall()
            found = [lookup(conn, ctx, source_id, revision, row["location_id"]) for row in rows]
            if not found:
                raise _not_found()
            return [row for row in found if row is not None]

    def resolve_citation(
        self, ctx: OwnerContext, source_id: str, revision: str | None, location_id: str
    ) -> dict:
        with self.db.read() as conn:
            found = lookup(conn, ctx, source_id, revision, location_id)
        if found is None:
            raise _not_found()
        return found

    def verify(self, ctx: OwnerContext, citations: list[dict]) -> tuple[list[dict], list[dict]]:
        """Split model-proposed citations into resolved locations and rejected ones."""
        resolved, rejected = [], []
        with self.db.read() as conn:
            for citation in citations:
                found = None
                if isinstance(citation, dict) and all(
                    isinstance(citation.get(k), str) for k in ("source_id", "location_id")
                ):
                    revision = citation.get("revision")
                    found = lookup(
                        conn,
                        ctx,
                        citation["source_id"],
                        revision if isinstance(revision, str) else None,
                        citation["location_id"],
                    )
                (resolved if found else rejected).append(found or citation)
        return resolved, rejected


def location_ref_available(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    """A stored {kind: source_location, id, revision, location_id} still resolves."""
    if not isinstance(ref.get("location_id"), str):
        return False
    return lookup(conn, ctx, ref.get("id"), ref.get("revision"), ref["location_id"]) is not None
