"""The library: nested folders of study guides and my notes, with revision history.

Behaviour follows the Web Notes library (catalog.mjs and files.mjs), moved into SQLite:
operations target IDs, siblings cannot share a name, folders cannot move inside
themselves, trash keeps a node's place so restore can put it back, and every change is
checked against the revision the caller last saw.

Two revisions are checked. The library revision belongs to the workspace's tree and
changes with any structural change (create, rename, move, reorder, trash, restore, or a
title change). A note revision is an immutable version of one note's content; editing
content adds a new one and keeps every earlier one. A content-only edit leaves the tree
revision alone, so another tab rearranging folders is not made stale by it.

Content is written to the blob store before the metadata transaction. A crash in between
leaves an unreferenced blob and no visible revision.

The assistant may write study guides. It may never create, change, or trash the owner's
own notes: a my-note changes only by the owner's hand, including when the owner accepts
a review's polished version (Task 14).
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import ValidationError

from assistant.continuity import refs
from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.library.blobs import BlobStore
from assistant.library.models import (
    MAX_DOCUMENT_BYTES,
    MAX_TITLE,
    Actor,
    CreateFolder,
    CreateNote,
    EditNote,
    LibraryResult,
    Move,
    Operation,
    Rename,
    Reorder,
    Restore,
    Trash,
    folder_href,
    note_href,
    parse_operation,
)
from assistant.sources.html import chunk_sections, extract_html, extract_markdown
from assistant.sources.models import Chunk

INITIAL_REVISION = "initial"


def _not_found(kind: str = "item") -> DomainError:
    return DomainError("not_found", f"That {kind} was not found.")


def _clean_title(title: str) -> str:
    title = " ".join(title.split())
    if not title or len(title) > MAX_TITLE:
        raise DomainError("invalid", f"A title needs 1 to {MAX_TITLE} characters.")
    return title


def name_key(title: str) -> str:
    """Siblings collide when their titles match ignoring case, accents, and punctuation."""
    folded = unicodedata.normalize("NFKD", title)
    folded = "".join(c for c in folded if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^\w]+", "-", folded).strip("-") or title.casefold()


def _body(op: CreateNote | EditNote) -> tuple[str, str]:
    """(format, text) of an operation's content, after size and emptiness checks."""
    fmt, text = ("html", op.html) if op.html is not None else ("markdown", op.markdown)
    if len(text.encode()) > MAX_DOCUMENT_BYTES:
        raise DomainError("too_large", "A document must be 2 MiB or smaller.")
    if not text.strip():
        raise DomainError("invalid", "A note needs some content.")
    return fmt, text


@dataclass(frozen=True)
class _Content:
    format: str
    digest: str
    size: int
    chunks: list[Chunk]
    notebook: dict | None = None
    notebook_digest: str | None = None


def _search_chunks(fmt: str, data: bytes) -> list[Chunk]:
    """A note's text cut into search chunks. A note with no readable text has none."""
    try:
        sections = extract_html(data) if fmt == "html" else extract_markdown(data)
    except DomainError:
        return []
    return chunk_sections(sections)


def _href(kind: str, node_id: str) -> str:
    return folder_href(node_id) if kind == "folder" else note_href(node_id)


class LibraryService:
    def __init__(self, db: Database, clock: Clock, blobs: BlobStore) -> None:
        self.db = db
        self.clock = clock
        self.blobs = blobs

    # Reads

    def tree(self, ctx: OwnerContext, workspace_id: str) -> dict:
        with self.db.read() as conn:
            _workspace(conn, ctx, workspace_id)
            revision = _tree_revision(conn, workspace_id)
            rows = conn.execute(
                "SELECT id, parent_id, kind, title, position, trashed_at, updated_at"
                " FROM library_nodes WHERE owner_id = ? AND workspace_id = ?"
                " ORDER BY position, id",
                (ctx.owner_id, workspace_id),
            ).fetchall()
        children: dict[str | None, list[sqlite3.Row]] = {}
        for row in rows:
            children.setdefault(row["parent_id"], []).append(row)

        def build(parent_id: str | None) -> list[dict]:
            nodes = []
            for row in children.get(parent_id, []):
                if row["trashed_at"] is not None:
                    continue
                node = {
                    "id": row["id"],
                    "kind": row["kind"],
                    "title": row["title"],
                    "href": _href(row["kind"], row["id"]),
                    "position": row["position"],
                    "updated_at": row["updated_at"],
                }
                if row["kind"] == "folder":
                    node["children"] = build(row["id"])
                nodes.append(node)
            return nodes

        def notes_in(row: sqlite3.Row) -> int:
            if row["kind"] != "folder":
                return 1
            return sum(
                notes_in(child)
                for child in children.get(row["id"], [])
                if child["trashed_at"] is None
            )

        trash = [
            {
                "id": row["id"],
                "kind": row["kind"],
                "title": row["title"],
                "trashed_at": row["trashed_at"],
                "notes": notes_in(row),
            }
            for row in sorted(rows, key=lambda r: r["trashed_at"] or "", reverse=True)
            if row["trashed_at"] is not None
        ]
        return {"revision": revision, "nodes": build(None), "trash": trash}

    def get_note(self, ctx: OwnerContext, note_id: str, revision: str | None = None) -> dict:
        with self.db.read() as conn:
            node = _note(conn, ctx, note_id)
            chosen = _revision(conn, ctx, node, revision)
            revisions = conn.execute(
                "SELECT id, number, title, author, created_at FROM note_revisions"
                " WHERE note_id = ? ORDER BY number",
                (note_id,),
            ).fetchall()
            trashed = not _is_active(conn, note_id)
        return {
            "id": node["id"],
            "workspace_id": node["workspace_id"],
            "parent_id": node["parent_id"],
            "kind": node["kind"],
            "title": node["title"],
            "href": note_href(node["id"]),
            "trashed": trashed,
            "revision": chosen["id"],
            "revision_number": chosen["number"],
            "current_revision": node["current_revision_id"],
            "format": chosen["format"],
            "author": chosen["author"],
            "content": self.blobs.read(chosen["blob_digest"]).decode(),
            "created_at": node["created_at"],
            "updated_at": node["updated_at"],
            "revisions": [dict(r) for r in revisions],
            "against": json.loads(node["against_json"]),
            "representation": "notebook" if self._is_notebook(node["id"]) else "legacy",
        }

    def _is_notebook(self, note_id: str) -> bool:
        with self.db.read() as conn:
            return (
                conn.execute(
                    "SELECT 1 FROM notebook_pages WHERE note_id = ?", (note_id,)
                ).fetchone()
                is not None
            )

    def note_document(self, ctx: OwnerContext, note_id: str, revision: str) -> dict:
        """One stored revision's original text and format, for the reader and download."""
        with self.db.read() as conn:
            node = _note(conn, ctx, note_id)
            chosen = _revision(conn, ctx, node, revision)
        return {
            "title": chosen["title"],
            "format": chosen["format"],
            "data": self.blobs.read(chosen["blob_digest"]),
        }

    def current_notes(self, ctx: OwnerContext, workspace_id: str) -> list[dict]:
        """Every active note's current revision in a workspace (for search indexing)."""
        with self.db.read() as conn:
            _workspace(conn, ctx, workspace_id)
            rows = conn.execute(
                "SELECT n.id, n.kind, n.title, r.id AS revision, r.format, r.blob_digest"
                " FROM library_nodes n JOIN note_revisions r ON r.id = n.current_revision_id"
                " WHERE n.owner_id = ? AND n.workspace_id = ? ORDER BY n.id",
                (ctx.owner_id, workspace_id),
            ).fetchall()
            active = [row for row in rows if _is_active(conn, row["id"])]
        return [
            {
                "id": row["id"],
                "kind": row["kind"],
                "title": row["title"],
                "revision": row["revision"],
                "format": row["format"],
                "content": self.blobs.read(row["blob_digest"]).decode(),
            }
            for row in active
        ]

    @staticmethod
    def note_revision_reader(note_id: str) -> Callable[[sqlite3.Connection], str | None]:
        """For a job's `revision_of`: the note's current revision, read inside its finish."""

        def read(conn: sqlite3.Connection) -> str | None:
            row = conn.execute(
                "SELECT current_revision_id FROM library_nodes WHERE id = ?", (note_id,)
            ).fetchone()
            return row["current_revision_id"] if row else None

        return read

    # Changes

    def apply(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        operation: Operation | dict,
        expected_revision: str,
        request_id: str,
        *,
        actor: Actor = "owner",
    ) -> LibraryResult:
        raw = operation if isinstance(operation, dict) else operation.model_dump()
        if raw.get("type") == "rename":
            note_id = raw["node_id"]
            with self.db.read() as conn:
                row = conn.execute(
                    "SELECT d.* FROM notebook_documents d JOIN library_nodes n "
                    "ON n.current_revision_id=d.note_revision "
                    "WHERE n.id=? AND n.owner_id=? AND n.workspace_id=?",
                    (note_id, ctx.owner_id, workspace_id),
                ).fetchone()
            if row:
                document = json.loads(self.blobs.read(row["blob_digest"]))
                document["title"] = _clean_title(raw["title"])
                staged = self.prepare_notebook(
                    {
                        "type": "edit_note",
                        "note_id": note_id,
                        "expected_note_revision": row["note_revision"],
                        "title": document["title"],
                    },
                    document,
                )
            else:
                staged = self.prepare(operation)
        else:
            staged = self.prepare(operation)
        with self.db.write() as conn:
            return self.apply_in(
                conn, ctx, workspace_id, staged, request_id, expected_revision, actor=actor
            )

    def prepare(self, operation: Operation | dict) -> StagedOperation:
        """Validate an operation and store its content, outside any transaction.

        Search chunks are cut here, and the blob goes in before the metadata that refers to
        it. A staged operation that is never applied leaves only an orphan blob, which the
        daily sweep removes.
        """
        if isinstance(operation, dict):
            try:
                operation = parse_operation(operation)
            except ValidationError as exc:
                raise DomainError("invalid", "That library operation is not valid.") from exc
        content: _Content | None = None
        if isinstance(operation, CreateNote | EditNote):
            fmt, text = _body(operation)
            data = text.encode()
            content = _Content(fmt, self.blobs.put(data), len(data), _search_chunks(fmt, data))
        return StagedOperation(operation, content)

    def prepare_notebook(self, operation: Operation | dict, document: dict) -> StagedOperation:
        from dataclasses import replace

        from assistant.notebooks.document import canonical_bytes, validate_document
        from assistant.notebooks.render import render_document

        doc = validate_document(document)
        op = dict(operation) if isinstance(operation, dict) else operation.model_dump()
        op.pop("markdown", None)
        op["html"] = render_document(doc)
        staged = self.prepare(op)
        content = replace(
            staged.content, notebook=doc, notebook_digest=self.blobs.put(canonical_bytes(doc))
        )
        return StagedOperation(staged.operation, content)

    def apply_in(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        staged: StagedOperation,
        request_id: str,
        expected_revision: str | None,
        *,
        actor: Actor = "owner",
    ) -> LibraryResult:
        """Apply a staged operation inside the caller's write transaction, e.g. a job's
        publish step. `expected_revision=None` applies against whatever is current."""
        operation, content = staged.operation, staged.content
        payload = {
            "workspace_id": workspace_id,
            "operation": operation.model_dump(),
            "expected_revision": expected_revision,
            "actor": actor,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            _workspace(conn, ctx, workspace_id)
            current = _tree_revision(conn, workspace_id)
            if expected_revision is not None and current != expected_revision:
                raise DomainError(
                    "stale_revision",
                    "The library changed in another tab. Refresh before saving.",
                    details={"current_revision": current},
                )
            change = _Change(conn, ctx, workspace_id, actor, self.clock, current)
            return change.run(operation, content)

        result = apply_once(conn, ctx, request_id, "library.apply", payload, mutation, self.clock)
        return LibraryResult(**result)


@dataclass(frozen=True)
class StagedOperation:
    """A validated library operation whose content is already in the blob store."""

    operation: Operation
    content: _Content | None


class _Change:
    """One operation inside the caller's write transaction."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        workspace_id: str,
        actor: str,
        clock: Clock,
        revision: str,
    ) -> None:
        self.conn = conn
        self.ctx = ctx
        self.workspace_id = workspace_id
        self.actor = actor
        self.now = clock.now().isoformat()
        self.revision = revision

    def run(self, op: Operation, content: _Content | None) -> dict:
        match op:
            case CreateFolder():
                return self.create(op, "folder", None)
            case CreateNote():
                return self.create(op, op.kind, content)
            case EditNote():
                return self.edit(op, content)
            case Rename():
                return self.rename(op)
            case Move():
                return self.move(op)
            case Reorder():
                return self.reorder(op)
            case Trash():
                return self.trash(op)
            case Restore():
                return self.restore(op)
        raise DomainError("invalid", "Unknown library operation.")

    # Operations

    def create(self, op: CreateFolder | CreateNote, kind: str, content: _Content | None) -> dict:
        if kind == "my_note" and self.actor != "owner":
            raise DomainError("forbidden", "Only you can write your own notes.")
        if content is not None and kind == "study_guide" and content.format != "html":
            raise DomainError("invalid", "A study guide is an HTML document.")
        title = _clean_title(op.title)
        parent_id = self.parent(op.parent_id)
        self.no_collision(parent_id, title)
        node_id = (op.note_id if isinstance(op, CreateNote) else None) or uuid.uuid4().hex
        if self.conn.execute("SELECT 1 FROM library_nodes WHERE id = ?", (node_id,)).fetchone():
            raise DomainError("conflict", "That page identity is already in use.")
        # The material a note was written beside, kept at the revisions he saw then.
        against = refs.clean(op.against) if isinstance(op, CreateNote) else []
        self.conn.execute(
            "INSERT INTO library_nodes (id, owner_id, workspace_id, parent_id, kind, title,"
            " name_key, position, created_at, updated_at, against_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                node_id,
                self.ctx.owner_id,
                self.workspace_id,
                parent_id,
                kind,
                title,
                name_key(title),
                len(self.siblings(parent_id)),
                self.now,
                self.now,
                json.dumps(against),
            ),
        )
        note_revision = None
        if content is not None:
            note_revision = self.add_revision(node_id, title, content, None)
        notice = "Folder created." if kind == "folder" else "Note created."
        return self.result(node_id, kind, notice, bump=True, note_revision=note_revision)

    def edit(self, op: EditNote, content: _Content | None) -> dict:
        node = self.node(op.note_id)
        if (
            content.notebook is None
            and self.conn.execute(
                "SELECT 1 FROM notebook_pages WHERE note_id = ?", (op.note_id,)
            ).fetchone()
        ):
            raise DomainError("conflict", "Open this page in Notebook to edit it safely.")
        if node["kind"] == "folder":
            raise DomainError("invalid", "Choose a note to edit.")
        if node["kind"] == "my_note" and self.actor != "owner":
            raise DomainError(
                "forbidden", "The assistant can suggest changes to your notes, never make them."
            )
        if node["kind"] == "study_guide" and content.format != "html":
            raise DomainError("invalid", "A study guide is an HTML document.")
        if not _is_active(self.conn, node["id"]):
            raise DomainError("invalid", "Restore this note from Trash before editing it.")
        if node["current_revision_id"] != op.expected_note_revision:
            raise DomainError(
                "stale_revision",
                "This note changed in another tab. Refresh before saving.",
                details={"current_note_revision": node["current_revision_id"]},
            )
        title = node["title"]
        retitled = op.title is not None and _clean_title(op.title) != title
        if retitled:
            title = _clean_title(op.title)
            self.no_collision(node["parent_id"], title, except_id=node["id"])
        note_revision = self.add_revision(node["id"], title, content, op.review_id)
        self.conn.execute(
            "UPDATE library_nodes SET title = ?, name_key = ?, updated_at = ? WHERE id = ?",
            (title, name_key(title), self.now, node["id"]),
        )
        return self.result(
            node["id"], node["kind"], "Note saved.", bump=retitled, note_revision=note_revision
        )

    def rename(self, op: Rename) -> dict:
        node = self.active_node(op.node_id)
        title = _clean_title(op.title)
        self.no_collision(node["parent_id"], title, except_id=node["id"])
        self.conn.execute(
            "UPDATE library_nodes SET title = ?, name_key = ?, updated_at = ? WHERE id = ?",
            (title, name_key(title), self.now, node["id"]),
        )
        return self.result(node["id"], node["kind"], "Renamed.", bump=True)

    def move(self, op: Move) -> dict:
        node = self.active_node(op.node_id)
        parent_id = self.parent(op.parent_id)
        moved_roots = self.conn.execute(
            "WITH RECURSIVE down(id) AS (SELECT id FROM library_nodes WHERE id=? "
            "UNION ALL SELECT n.id FROM library_nodes n JOIN down ON n.parent_id=down.id) "
            "SELECT root_id FROM notebooks WHERE root_id IN (SELECT id FROM down)",
            (op.node_id,),
        ).fetchall()
        if moved_roots and parent_id:
            ancestor_ids = {r["id"] for r in _ancestry(self.conn, parent_id)}
            roots = {
                r[0]
                for r in self.conn.execute(
                    "SELECT root_id FROM notebooks WHERE workspace_id=?", (self.workspace_id,)
                )
            }
            if ancestor_ids & roots:
                raise DomainError("conflict", "Notebook roots cannot be nested inside one another.")
        if parent_id is not None and node["id"] in {
            r["id"] for r in _ancestry(self.conn, parent_id)
        }:
            raise DomainError("invalid", "A folder cannot move inside itself.")
        self.no_collision(parent_id, node["title"], except_id=node["id"])
        old = [i for i in self.siblings(node["parent_id"]) if i != node["id"]]
        self.renumber(old)
        new = [i for i in self.siblings(parent_id) if i != node["id"]]
        position = len(new) if op.position is None else op.position
        if position > len(new):
            raise DomainError("invalid", "That position is past the end of the folder.")
        self.conn.execute(
            "UPDATE library_nodes SET parent_id = ?, updated_at = ? WHERE id = ?",
            (parent_id, self.now, node["id"]),
        )
        self.renumber(new[:position] + [node["id"]] + new[position:])
        return self.result(node["id"], node["kind"], "Moved.", bump=True)

    def reorder(self, op: Reorder) -> dict:
        node = self.active_node(op.node_id)
        others = [i for i in self.siblings(node["parent_id"]) if i != node["id"]]
        if op.position > len(others):
            raise DomainError("invalid", "Cannot move further.")
        self.renumber(others[: op.position] + [node["id"]] + others[op.position :])
        return self.result(node["id"], node["kind"], "Order updated.", bump=True)

    def trash(self, op: Trash) -> dict:
        node = self.active_node(op.node_id)
        if self.actor != "owner" and self.holds_my_notes(node["id"]):
            raise DomainError("forbidden", "Only you can move your own notes to Trash.")
        # The position stays as it was, so restore can put the node back in its place.
        self.conn.execute(
            "UPDATE library_nodes SET trashed_at = ?, updated_at = ? WHERE id = ?",
            (self.now, self.now, node["id"]),
        )
        self.renumber(self.siblings(node["parent_id"]))
        return self.result(node["id"], node["kind"], "Moved to Trash.", bump=True)

    def restore(self, op: Restore) -> dict:
        node = self.node(op.node_id)
        if node["trashed_at"] is None:
            raise DomainError("invalid", "That item is not in Trash.")
        parent_id = node["parent_id"]
        notice = "Restored."
        if parent_id is not None and not _is_active(self.conn, parent_id):
            parent_id = None
            notice = "Its folder is in Trash, so it was restored to the top of the library."
        title = node["title"]
        suffix = 2
        while self.collides(parent_id, title, except_id=node["id"]):
            title = f"{node['title']} ({suffix})"
            suffix += 1
        siblings = self.siblings(parent_id)
        position = min(node["position"], len(siblings))
        self.conn.execute(
            "UPDATE library_nodes SET parent_id = ?, title = ?, name_key = ?, trashed_at = NULL,"
            " updated_at = ? WHERE id = ?",
            (parent_id, title, name_key(title), self.now, node["id"]),
        )
        self.renumber(siblings[:position] + [node["id"]] + siblings[position:])
        return self.result(node["id"], node["kind"], notice, bump=True)

    # Helpers

    def node(self, node_id: str) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM library_nodes WHERE id = ? AND owner_id = ? AND workspace_id = ?",
            (node_id, self.ctx.owner_id, self.workspace_id),
        ).fetchone()
        if row is None:
            raise _not_found()
        return row

    def active_node(self, node_id: str) -> sqlite3.Row:
        node = self.node(node_id)
        if not _is_active(self.conn, node_id):
            raise DomainError("invalid", "Restore this item from Trash first.")
        return node

    def parent(self, parent_id: str | None) -> str | None:
        """The target folder (None is the library's top level). It must be live."""
        if parent_id is None:
            return None
        node = self.node(parent_id)
        if node["kind"] != "folder":
            raise DomainError("invalid", "Choose a folder.")
        if not _is_active(self.conn, parent_id):
            raise DomainError("invalid", "That folder is in Trash.")
        return parent_id

    def siblings(self, parent_id: str | None) -> list[str]:
        rows = self.conn.execute(
            "SELECT id FROM library_nodes WHERE owner_id = ? AND workspace_id = ?"
            " AND parent_id IS ? AND trashed_at IS NULL ORDER BY position, id",
            (self.ctx.owner_id, self.workspace_id, parent_id),
        ).fetchall()
        return [row["id"] for row in rows]

    def renumber(self, ordered: list[str]) -> None:
        for position, node_id in enumerate(ordered):
            self.conn.execute(
                "UPDATE library_nodes SET position = ? WHERE id = ?", (position, node_id)
            )

    def collides(self, parent_id: str | None, title: str, except_id: str = "") -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM library_nodes WHERE owner_id = ? AND workspace_id = ?"
            " AND parent_id IS ? AND trashed_at IS NULL AND name_key = ? AND id != ?",
            (self.ctx.owner_id, self.workspace_id, parent_id, name_key(title), except_id),
        ).fetchone()
        return row is not None

    def no_collision(self, parent_id: str | None, title: str, except_id: str = "") -> None:
        if self.collides(parent_id, title, except_id):
            raise DomainError("conflict", "That name is already used in this folder.")

    def holds_my_notes(self, node_id: str) -> bool:
        row = self.conn.execute(
            "WITH RECURSIVE down(id, kind) AS ("
            " SELECT id, kind FROM library_nodes WHERE id = ?"
            " UNION ALL SELECT n.id, n.kind FROM library_nodes n JOIN down ON n.parent_id = down.id"
            ") SELECT 1 FROM down WHERE kind = 'my_note' LIMIT 1",
            (node_id,),
        ).fetchone()
        return row is not None

    def add_revision(
        self, note_id: str, title: str, content: _Content, review_id: str | None
    ) -> str:
        number = self.conn.execute(
            "SELECT COALESCE(MAX(number), 0) + 1 FROM note_revisions WHERE note_id = ?",
            (note_id,),
        ).fetchone()[0]
        revision_id = uuid.uuid4().hex
        self.conn.execute(
            "INSERT INTO note_revisions (id, owner_id, note_id, number, title, format,"
            " blob_digest, size, author, review_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                revision_id,
                self.ctx.owner_id,
                note_id,
                number,
                title,
                content.format,
                content.digest,
                content.size,
                self.actor,
                review_id,
                self.now,
            ),
        )
        self.conn.executemany(
            "INSERT INTO note_chunks (owner_id, workspace_id, note_id, revision_id, location_id,"
            " heading, text, ordinal) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (self.ctx.owner_id, self.workspace_id, note_id, revision_id, c.location_id,
                 c.heading, c.text, c.ordinal)
                for c in content.chunks
            ],
        )  # fmt: skip
        for index in ("note_chunks_fts", "note_chunks_tri"):
            self.conn.execute(
                f"INSERT INTO {index} (rowid, heading, text)"
                " SELECT id, heading, text FROM note_chunks WHERE revision_id = ?",
                (revision_id,),
            )
        self.conn.execute(
            "UPDATE library_nodes SET current_revision_id = ?, updated_at = ? WHERE id = ?",
            (revision_id, self.now, note_id),
        )
        if content.notebook is not None:
            from assistant.notebooks.document import document_hash

            self.conn.execute(
                "INSERT OR IGNORE INTO notebook_pages "
                "(note_id,owner_id,workspace_id,created_at) VALUES (?,?,?,?)",
                (note_id, self.ctx.owner_id, self.workspace_id, self.now),
            )
            self.conn.execute(
                "INSERT INTO notebook_documents (note_revision,note_id,owner_id,workspace_id,"
                "schema_version,blob_digest,document_hash,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (
                    revision_id,
                    note_id,
                    self.ctx.owner_id,
                    self.workspace_id,
                    1,
                    content.notebook_digest,
                    document_hash(content.notebook),
                    self.now,
                ),
            )
        return revision_id

    def result(
        self,
        node_id: str,
        kind: str,
        notice: str,
        *,
        bump: bool,
        note_revision: str | None = None,
    ) -> dict:
        revision = self.revision
        if bump:
            revision = uuid.uuid4().hex
            self.conn.execute(
                "INSERT INTO library_trees (workspace_id, owner_id, revision, updated_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(workspace_id) DO UPDATE SET"
                " revision = excluded.revision, updated_at = excluded.updated_at",
                (self.workspace_id, self.ctx.owner_id, revision, self.now),
            )
        return {
            "id": node_id,
            "library_revision": revision,
            "note_revision": note_revision,
            "href": _href(kind, node_id),
            "notice": notice,
        }


def _workspace(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str) -> None:
    row = conn.execute(
        "SELECT 1 FROM workspaces WHERE id = ? AND owner_id = ? AND archived_at IS NULL",
        (workspace_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise _not_found("workspace")


def _tree_revision(conn: sqlite3.Connection, workspace_id: str) -> str:
    row = conn.execute(
        "SELECT revision FROM library_trees WHERE workspace_id = ?", (workspace_id,)
    ).fetchone()
    return row["revision"] if row else INITIAL_REVISION


def _note(conn: sqlite3.Connection, ctx: OwnerContext, note_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT n.* FROM library_nodes n JOIN workspaces w ON w.id = n.workspace_id"
        " WHERE n.id = ? AND n.owner_id = ? AND n.kind != 'folder' AND w.archived_at IS NULL",
        (note_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise _not_found("note")
    return row


def _revision(
    conn: sqlite3.Connection, ctx: OwnerContext, node: sqlite3.Row, revision: str | None
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM note_revisions WHERE id = ? AND note_id = ? AND owner_id = ?",
        (revision or node["current_revision_id"], node["id"], ctx.owner_id),
    ).fetchone()
    if row is None:
        raise _not_found("revision")
    return row


def _ancestry(conn: sqlite3.Connection, node_id: str) -> list[sqlite3.Row]:
    """The node and every folder above it, nearest first."""
    return conn.execute(
        "WITH RECURSIVE up(id, parent_id, trashed_at, depth) AS ("
        " SELECT id, parent_id, trashed_at, 0 FROM library_nodes WHERE id = ?"
        " UNION ALL SELECT n.id, n.parent_id, n.trashed_at, up.depth + 1"
        " FROM library_nodes n JOIN up ON n.id = up.parent_id"
        ") SELECT id, trashed_at FROM up ORDER BY depth",
        (node_id,),
    ).fetchall()


def _is_active(conn: sqlite3.Connection, node_id: str) -> bool:
    """Neither the node nor any folder above it is in Trash."""
    return all(row["trashed_at"] is None for row in _ancestry(conn, node_id))


def note_ref_available(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    """A stored {kind: study_guide|my_note, id, revision?} still points at a live note."""
    row = conn.execute(
        "SELECT n.kind FROM library_nodes n JOIN workspaces w ON w.id = n.workspace_id"
        " WHERE n.id = ? AND n.owner_id = ? AND w.archived_at IS NULL",
        (ref.get("id"), ctx.owner_id),
    ).fetchone()
    if row is None or row["kind"] != ref.get("kind") or not _is_active(conn, ref["id"]):
        return False
    if ref.get("revision") is None:
        return True
    revision = conn.execute(
        "SELECT 1 FROM note_revisions WHERE id = ? AND note_id = ?", (ref["revision"], ref["id"])
    ).fetchone()
    return revision is not None


def note_is_live(conn: sqlite3.Connection, note_id: str) -> bool:
    """For other modules: the note and its folders are out of Trash."""
    return _is_active(conn, note_id)
