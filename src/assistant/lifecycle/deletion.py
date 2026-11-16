"""Erasing records the owner asks to delete, and whatever was built from them.

One transaction removes the target and every row that depends on it through a declared
foreign key (found from the schema, so later tables are covered without being named here),
then handles the loose references: links in actions and bookmarks are kept as unavailable
markers, provenance rows and reminders pointing at deleted rows go, stored request results
are scrubbed so a retried request cannot recreate the record, and the full-text indexes are
rebuilt. Afterwards, memory records that cited the target are forgotten (with anything
derived from them), queued work that names it is cancelled, and unreferenced blobs are
removed. Spending records without prompt text are kept.

The result says what was not erased: exports and operator backups already written, and
notes or messages that may quote the deleted material, which the owner can delete next.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

from assistant.coaching.service import mark_refs_unavailable
from assistant.continuity.memory import MemoryService
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.service import JobService
from assistant.library.blobs import BlobStore
from assistant.lifecycle import tables

# What the owner can delete: kind -> (table, extra condition).
TARGETS = {
    "source": ("sources", ""),
    "note": ("library_nodes", " AND kind IN ('study_guide', 'my_note')"),
    "thread": ("threads", ""),
    "workspace": ("workspaces", ""),
    "reflection": ("reflections", ""),
    "letter": ("letters", ""),
}
# Kinds other records use when they link to a deleted target.
REF_KINDS = {
    "source": ("source",),
    "note": ("note", "study_guide", "my_note"),
    "thread": ("thread",),
    "workspace": ("workspace",),
    "reflection": ("reflection",),
    "letter": ("letter",),
}
NOT_ERASED = [
    "Exports already written (data/exports) keep their copy until you delete those files.",
    "Operator backups (data/backups) keep their copy until they are deleted.",
]


class DeletionService:
    def __init__(self, db: Database, clock: Clock, blobs: BlobStore) -> None:
        self.db = db
        self.clock = clock
        self.blobs = blobs

    def apply(self, ctx: OwnerContext, target_kind: str, target_id: str, request_id: str) -> dict:
        if target_kind not in TARGETS:
            raise DomainError("invalid", f"Unknown kind to delete: {target_kind}.")

        def mutation(conn: sqlite3.Connection) -> dict:
            return self._erase(conn, ctx, target_kind, target_id)

        payload = {"target_kind": target_kind, "target_id": target_id}
        with self.db.write() as conn:
            result = apply_once(conn, ctx, request_id, "deletion", payload, mutation, self.clock)
        # Follow-up steps are idempotent, so a retried request finishes them too.
        memory = MemoryService(self.db, self.clock)
        for record_id in result["forgotten_memory"]:
            try:
                memory.forget(ctx, record_id, f"{request_id}:forget:{record_id}")
            except DomainError as exc:
                if exc.code != "not_found":  # already forgotten
                    raise
        jobs = JobService(self.db, self.clock)
        for job_id in result["cancelled_jobs"]:
            jobs.cancel(ctx, job_id)
        with self.db.read() as conn:
            still_used = tables.referenced_digests(conn)
        for digest in result["blobs"]:
            if digest not in still_used and self.blobs.exists(digest):
                (self.blobs.root / digest[:2] / digest[2:]).unlink(missing_ok=True)
        return result

    def _erase(
        self, conn: sqlite3.Connection, ctx: OwnerContext, kind: str, target_id: str
    ) -> dict:
        table, condition = TARGETS[kind]
        row = conn.execute(
            f"SELECT * FROM {table} WHERE id = ? AND owner_id = ?{condition}",
            (target_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", f"That {kind} was not found.")
        if kind == "source" and row["folder_id"] is not None:
            raise DomainError(
                "invalid", "This file comes from a source folder; remove the folder instead."
            )
        running = conn.execute(
            "SELECT 1 FROM jobs WHERE owner_id = ? AND state = 'running'"
            " AND (payload_json LIKE ? OR workspace_id = ?)",
            (ctx.owner_id, f"%{target_id}%", target_id),
        ).fetchone()
        if running is not None:
            raise DomainError(
                "conflict",
                "Work on this is running right now. Try again in a minute.",
                retryable=True,
            )
        # Queued work that names the target is cancelled after the deletion commits.
        cancelled = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM jobs WHERE owner_id = ? AND state = 'queued'"
                " AND (payload_json LIKE ? OR workspace_id = ?)",
                (ctx.owner_id, f"%{target_id}%", target_id),
            )
        ]
        # Owner notes and messages that came from the target may quote it.
        copies = [
            {"kind": r["from_kind"], "id": r["from_id"]}
            for r in conn.execute(
                "SELECT from_kind, from_id FROM provenance_links"
                " WHERE owner_id = ? AND to_id = ? AND from_kind IN"
                " ('note', 'my_note', 'study_guide', 'message')",
                (ctx.owner_id, target_id),
            )
        ]

        conn.execute("PRAGMA defer_foreign_keys = ON")
        doomed: dict[str, set] = {}
        _collect(conn, table, "id", [target_id], doomed)
        # A workspace's job rows go with it; keep the money ledger whatever links to it.
        for name in tables.LEDGER:
            doomed.pop(name, None)
        if kind == "workspace":
            cancelled = []  # the jobs themselves are erased with the workspace
        blobs = set()
        for name, column in tables.blob_columns(conn):
            keys = doomed.get(name)
            if keys:
                blobs.update(
                    r[0]
                    for r in conn.execute(
                        f"SELECT {column} FROM {name} WHERE rowid IN ({_marks(keys)})", list(keys)
                    )
                )
        ids = _ids(conn, doomed)
        from assistant.notebooks.lifecycle import erase_pages_in, invalidate_source_results_in

        erase_pages_in(conn, ctx, ids)
        for erased_id in ids | {target_id}:
            invalidate_source_results_in(conn, ctx, erased_id)
        removed = {}
        for name, rowids in doomed.items():
            conn.execute(f"DELETE FROM {name} WHERE rowid IN ({_marks(rowids)})", list(rowids))
            removed[name] = len(rowids)

        # Loose references: rows that name a deleted id without a foreign key.
        from assistant.learning.boards.service import invalidate as invalidate_boards
        from assistant.learning.invalidation import invalidate as invalidate_activities
        from assistant.learning.missions.service import invalidate as invalidate_missions
        from assistant.notes.overlays import invalidate as invalidate_overlays

        for erased_id in ids | {target_id}:
            invalidate_overlays(conn, ctx, erased_id, self.clock)
        derived = invalidate_activities(conn, ctx, ids | {target_id}, self.clock)
        ids.update(derived)
        for erased_id in derived:
            invalidate_overlays(conn, ctx, erased_id, self.clock)
        invalidate_boards(conn, ctx, ids | {target_id}, self.clock)
        invalidate_missions(conn, ctx, ids | {target_id}, self.clock)
        id_list = sorted(ids)
        if id_list:
            marks = _marks(id_list)
            for name, column in (
                ("provenance_links", "from_id"),
                ("provenance_links", "to_id"),
                ("reminders", "target_id"),
                ("disputes", "target_id"),
                ("usefulness_signals", "target_id"),
            ):
                cur = conn.execute(
                    f"DELETE FROM {name} WHERE owner_id = ? AND {column} IN ({marks})",
                    (ctx.owner_id, *id_list),
                )
                removed[name] = removed.get(name, 0) + cur.rowcount
        for ref_kind in REF_KINDS[kind]:
            mark_refs_unavailable(conn, ctx, ref_kind, target_id, self.clock)
        _mark_bookmarks(conn, ctx, target_id)
        forgotten = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM memory_records WHERE owner_id = ? AND state != 'forgotten'"
                " AND refs_json LIKE ?",
                (ctx.owner_id, f'%"{target_id}"%'),
            )
        ]
        # Receipts can embed snapshots of any erased child, not just the requested root.
        # Keep their payload hashes as tombstones so retries cannot recreate erased data.
        _scrub_receipts(conn, ctx, ids | {target_id})
        rebuilt = {base for base in ("source_chunks", "note_chunks") if base in doomed}
        tables.rebuild_indexes(conn, rebuilt)
        if rebuilt:
            # Context sentences and section summaries of the erased chunks (retrieval/enrich).
            from assistant.retrieval.enrich import prune as prune_enrichment

            prune_enrichment(conn)
        if "library_nodes" in doomed and kind != "workspace":
            conn.execute(
                "UPDATE library_trees SET revision = ?, updated_at = ? WHERE workspace_id = ?",
                (uuid.uuid4().hex, stamp(self.clock.now()), row["workspace_id"]),
            )
        conn.execute(
            "INSERT INTO deletions (id, owner_id, target_kind, target_id, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, ctx.owner_id, kind, target_id, stamp(self.clock.now())),
        )
        problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"deletion would leave dangling rows: {problems[:3]}")
        return {
            "target_kind": kind,
            "target_id": target_id,
            "removed": removed,
            "forgotten_memory": forgotten,
            "cancelled_jobs": cancelled,
            "blobs": sorted(blobs),
            "may_quote_it": copies,
            "not_erased": NOT_ERASED,
        }


def _scrub_receipts(conn: sqlite3.Connection, ctx: OwnerContext, erased_ids: set[str]) -> None:
    """Erase snapshots mentioning deleted resources, including nested result envelopes.

    Deletion receipts contain IDs for audit/follow-up replay rather than private source
    snapshots. Preserve those envelopes: apply() needs them to finish idempotent cleanup.
    """

    def mentions(value: object) -> bool:
        if isinstance(value, str):
            return value in erased_ids
        if isinstance(value, dict):
            return any(mentions(v) for v in value.values())
        if isinstance(value, list):
            return any(mentions(v) for v in value)
        return False

    rows = conn.execute(
        "SELECT request_id, result_json FROM operation_receipts "
        "WHERE owner_id = ? AND operation != 'deletion'",
        (ctx.owner_id,),
    ).fetchall()
    for row in rows:
        try:
            result = json.loads(row["result_json"])
        except (TypeError, ValueError):
            continue
        if mentions(result):
            conn.execute(
                "UPDATE operation_receipts SET result_json = ? "
                "WHERE owner_id = ? AND request_id = ?",
                (json.dumps({"deleted": True}), ctx.owner_id, row["request_id"]),
            )


def _collect(
    conn: sqlite3.Connection, table: str, column: str, values: list, doomed: dict[str, set]
) -> None:
    """Add the rows of `table` whose `column` is in `values`, and every row depending on them."""
    if not values:
        return
    rows = conn.execute(
        f"SELECT rowid AS _rowid, * FROM {table} WHERE {column} IN ({_marks(values)})", values
    ).fetchall()
    fresh = [r for r in rows if r["_rowid"] not in doomed.get(table, set())]
    if not fresh:
        return
    doomed.setdefault(table, set()).update(r["_rowid"] for r in fresh)
    for child, child_column, parent_column in _children(conn, table):
        keys = [r[parent_column] for r in fresh if r[parent_column] is not None]
        _collect(conn, child, child_column, keys, doomed)


def _children(conn: sqlite3.Connection, parent: str) -> list[tuple[str, str, str]]:
    found = []
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        if name in tables.FTS_TABLES or name.startswith("sqlite_"):
            continue
        for fk in conn.execute(f"PRAGMA foreign_key_list({name})"):
            if fk["table"] == parent:
                found.append((name, fk["from"], fk["to"] or "id"))
    return found


def _ids(conn: sqlite3.Connection, doomed: dict[str, set]) -> set[str]:
    ids: set[str] = set()
    for name, rowids in doomed.items():
        if "id" in tables.columns(conn, name):
            ids.update(
                str(r[0])
                for r in conn.execute(
                    f"SELECT id FROM {name} WHERE rowid IN ({_marks(rowids)})", list(rowids)
                )
            )
    return ids


def _mark_bookmarks(conn: sqlite3.Connection, ctx: OwnerContext, target_id: str) -> None:
    rows = conn.execute(
        "SELECT seq, refs_json FROM bookmarks WHERE owner_id = ? AND refs_json LIKE ?",
        (ctx.owner_id, f'%"{target_id}"%'),
    ).fetchall()
    for row in rows:
        refs = [
            {"kind": ref["kind"], "id": ref["id"], "unavailable": True}
            if ref.get("id") == target_id
            else ref
            for ref in json.loads(row["refs_json"])
        ]
        conn.execute(
            "UPDATE bookmarks SET refs_json = ? WHERE seq = ?", (json.dumps(refs), row["seq"])
        )


def _marks(values) -> str:
    return ", ".join("?" for _ in values)
