"""Conditional notebook checkpoints and atomic owner-authored Library publication."""

from __future__ import annotations

import hashlib
import json
import uuid

from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.library.service import _is_active, _workspace, name_key
from assistant.notebooks.document import (
    canonical_bytes,
    document_hash,
    document_text,
    validate_document,
)


def derived_request_id(request_id: str, step: str) -> str:
    return hashlib.sha256(f"notebook-library:{request_id}:{step}".encode()).hexdigest()


class NotebookService:
    def __init__(self, db, clock, library):
        self.db, self.clock, self.library = db, clock, library
        self.blobs = library.blobs

    def _scope(self, conn, ctx, workspace_id, page_id=None):
        _workspace(conn, ctx, workspace_id)
        if page_id:
            if not isinstance(page_id, str) or len(page_id) != 32:
                raise DomainError("invalid", "Invalid page identity.")
            row = conn.execute("SELECT * FROM library_nodes WHERE id=?", (page_id,)).fetchone()
            if row and (row["owner_id"] != ctx.owner_id or row["workspace_id"] != workspace_id):
                raise DomainError("not_found", "That page was not found.")
            if row and (row["kind"] != "my_note" or not _is_active(conn, page_id)):
                raise DomainError("conflict", "Restore this note before editing it.")
            if (
                row
                and not conn.execute(
                    "SELECT 1 FROM notebook_pages WHERE note_id=?", (page_id,)
                ).fetchone()
            ):
                raise DomainError(
                    "conflict", "Make an explicit Notebook copy of this Library note."
                )
            return row

    def _state(self, conn, ctx, row):
        node = conn.execute(
            "SELECT current_revision_id FROM library_nodes WHERE id=? AND owner_id=?",
            (row["page_id"], ctx.owner_id),
        ).fetchone()
        return dict(
            page_id=row["page_id"],
            workspace_id=row["workspace_id"],
            note_revision=node[0] if node else None,
            draft_revision=row["revision"],
            checkpoint_id=row["id"],
            document=json.loads(self.blobs.read(row["blob_digest"])),
            document_hash=row["document_hash"],
            parent_id=row["parent_id"],
            read_only=json.loads(self.blobs.read(row["blob_digest"])).get("schema_version") != 1,
            representation="notebook",
        )

    def draft(self, ctx, workspace_id, page_id):
        with self.db.read() as conn:
            self._scope(conn, ctx, workspace_id, page_id)
            row = conn.execute(
                (
                    "SELECT c.* FROM notebook_drafts d JOIN notebook_checkpoints c ON "
                    "c.id=d.checkpoint_id WHERE d.page_id=? AND d.owner_id=? AND "
                    "d.workspace_id=?"
                ),
                (page_id, ctx.owner_id, workspace_id),
            ).fetchone()
            if row:
                return self._state(conn, ctx, row)
        return self.get(ctx, page_id)

    def checkpoint(self, ctx, workspace_id, page_id, command):
        doc = validate_document(command["document"])
        digest = self.blobs.put(canonical_bytes(doc))
        now = self.clock.now().isoformat()
        with self.db.write() as conn:

            def change(conn):
                for origin in doc["origins"]:
                    if origin["kind"] == "assistant":
                        events = conn.execute(
                            "SELECT patch_ids_json FROM notebook_assistance_events "
                            "WHERE owner_id=? "
                            "AND page_id=? AND assistance_id=? AND action='accept'",
                            (ctx.owner_id, page_id, origin.get("assistance_id")),
                        ).fetchall()
                        if not any(
                            origin.get("patch_id") in json.loads(event[0]) for event in events
                        ):
                            raise DomainError(
                                "invalid",
                                "This assistant-origin label does not match "
                                "an accepted suggestion.",
                            )
                node = self._scope(conn, ctx, workspace_id, page_id)
                current = node["current_revision_id"] if node else None
                if current != command.get("expected_note_revision"):
                    raise DomainError(
                        "stale_revision", "The saved page changed. Your local writing is preserved."
                    )
                draft = conn.execute(
                    "SELECT * FROM notebook_drafts WHERE page_id=?", (page_id,)
                ).fetchone()
                if draft and (
                    draft["owner_id"] != ctx.owner_id or draft["workspace_id"] != workspace_id
                ):
                    raise DomainError("not_found", "That draft was not found.")
                base = draft["revision"] if draft else 0
                if base != command["base_draft_revision"]:
                    raise DomainError(
                        "stale_revision",
                        "Another editor saved this draft. Compare your versions.",
                        details={"draft_revision": base},
                    )
                parent = command.get("parent_id")
                if parent:
                    folder = conn.execute(
                        "SELECT * FROM library_nodes WHERE id=? AND owner_id=? AND workspace_id=?",
                        (parent, ctx.owner_id, workspace_id),
                    ).fetchone()
                    if not folder or folder["kind"] != "folder" or not _is_active(conn, parent):
                        raise DomainError("not_found", "That section was not found.")
                cid = uuid.uuid4().hex
                conn.execute(
                    (
                        "INSERT INTO notebook_checkpoints "
                        "(id,page_id,owner_id,workspace_id,revision,blob_digest,document_hash,base_note_revision,parent_id,device_id,created_at)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?)"
                    ),
                    (
                        cid,
                        page_id,
                        ctx.owner_id,
                        workspace_id,
                        base + 1,
                        digest,
                        document_hash(doc),
                        current,
                        parent,
                        command["device_id"],
                        now,
                    ),
                )
                conn.execute(
                    (
                        "INSERT INTO notebook_drafts VALUES (?,?,?,?,?,?,?,?,?) ON "
                        "CONFLICT(page_id) DO UPDATE SET "
                        "checkpoint_id=excluded.checkpoint_id,revision=excluded.revision,expected_note_revision=excluded.expected_note_revision,parent_id=excluded.parent_id,device_id=excluded.device_id,updated_at=excluded.updated_at"
                    ),
                    (
                        page_id,
                        ctx.owner_id,
                        workspace_id,
                        cid,
                        base + 1,
                        current,
                        parent,
                        command["device_id"],
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM notebook_checkpoints WHERE id=?", (cid,)
                ).fetchone()
                return self._state(conn, ctx, row)

            return apply_once(
                conn,
                ctx,
                command["request_id"],
                "notebook.checkpoint",
                {"workspace_id": workspace_id, "page_id": page_id, **command},
                change,
                self.clock,
            )

    def _register_in(self, conn, ctx, workspace_id, root_id, is_unfiled=False):
        folder = conn.execute(
            "SELECT * FROM library_nodes WHERE id=? AND owner_id=? AND workspace_id=?",
            (root_id, ctx.owner_id, workspace_id),
        ).fetchone()
        if not folder or folder["kind"] != "folder" or not _is_active(conn, root_id):
            raise DomainError("not_found", "Choose an available folder.")
        roots = {
            r[0]
            for r in conn.execute(
                "SELECT root_id FROM notebooks WHERE workspace_id=?", (workspace_id,)
            )
        }
        parent = root_id
        while parent:
            if parent in roots:
                raise DomainError("conflict", "Notebook folders cannot overlap.")
            parent = conn.execute(
                "SELECT parent_id FROM library_nodes WHERE id=?", (parent,)
            ).fetchone()[0]
        descendants = {
            r[0]
            for r in conn.execute(
                (
                    "WITH RECURSIVE down(id) AS (SELECT id FROM library_nodes WHERE id=? "
                    "UNION ALL SELECT n.id FROM library_nodes n JOIN down ON "
                    "n.parent_id=down.id) SELECT id FROM down"
                ),
                (root_id,),
            )
        }
        if roots & descendants:
            raise DomainError("conflict", "Notebook folders cannot overlap.")
        conn.execute(
            "INSERT INTO notebooks VALUES (?,?,?,?,?)",
            (root_id, ctx.owner_id, workspace_id, int(is_unfiled), self.clock.now().isoformat()),
        )
        return {"root_id": root_id, "title": folder["title"], "is_unfiled": is_unfiled}

    def register(self, ctx, workspace_id, command):
        staged = (
            self.library.prepare(
                {"type": "create_folder", "title": command.get("title") or "Notebook"}
            )
            if not command.get("root_id")
            else None
        )
        with self.db.write() as conn:

            def change(conn):
                _workspace(conn, ctx, workspace_id)
                root = command.get("root_id")
                if not root:
                    root = self.library.apply_in(
                        conn,
                        ctx,
                        workspace_id,
                        staged,
                        derived_request_id(command["request_id"], "root"),
                        command.get("expected_tree_revision"),
                        actor="owner",
                    ).id
                return self._register_in(conn, ctx, workspace_id, root)

            return apply_once(
                conn,
                ctx,
                command["request_id"],
                "notebook.register",
                {"workspace_id": workspace_id, **command},
                change,
                self.clock,
            )

    def commit(self, ctx, workspace_id, page_id, command):
        from assistant.core.receipts import payload_hash

        with self.db.read() as conn:
            receipt = conn.execute(
                (
                    "SELECT payload_hash,result_json FROM operation_receipts WHERE "
                    "owner_id=? AND request_id=?"
                ),
                (ctx.owner_id, command["request_id"]),
            ).fetchone()
            if receipt:
                expected = payload_hash(
                    "notebook.commit", {"workspace_id": workspace_id, "page_id": page_id, **command}
                )
                if receipt["payload_hash"] != expected:
                    raise DomainError(
                        "request_id_conflict", "This request ID belongs to another operation."
                    )
                result = json.loads(receipt["result_json"])
                if result == {"deleted": True}:
                    raise DomainError("not_found", "That page was removed.")
                return result
        # Stage blobs outside the transaction; repeat comparisons inside.
        with self.db.read() as conn:
            ck = conn.execute(
                (
                    "SELECT * FROM notebook_checkpoints WHERE id=? AND page_id=? AND "
                    "owner_id=? AND workspace_id=?"
                ),
                (command["checkpoint_id"], page_id, ctx.owner_id, workspace_id),
            ).fetchone()
            if not ck:
                raise DomainError("not_found", "That saved draft was not found.")
            doc = validate_document(json.loads(self.blobs.read(ck["blob_digest"])))
            node = self._scope(conn, ctx, workspace_id, page_id)
            parent = node["parent_id"] if node else ck["parent_id"]
            title = doc["title"].strip()
            if not title:
                title = "Untitled"
                if conn.execute(
                    (
                        "SELECT 1 FROM library_nodes WHERE owner_id=? AND workspace_id=? AND "
                        "parent_id IS ? AND name_key=? AND id!=? AND trashed_at IS NULL"
                    ),
                    (ctx.owner_id, workspace_id, parent, name_key(title), page_id),
                ).fetchone():
                    title = f"Untitled {page_id[:8]}"
            doc["title"] = title
        if not document_text(doc).strip() and not any(
            n["type"] == "image" for n in doc["content"].get("content", [])
        ):
            raise DomainError(
                "invalid",
                "This empty page is kept as a draft. Add some content to save a revision.",
            )
        op = (
            {
                "type": "edit_note",
                "note_id": page_id,
                "expected_note_revision": command["expected_note_revision"],
                "title": title,
            }
            if node
            else {
                "type": "create_note",
                "note_id": page_id,
                "kind": "my_note",
                "parent_id": parent,
                "title": title,
            }
        )
        staged = self.library.prepare_notebook(op, doc)
        folder_staged = self.library.prepare({"type": "create_folder", "title": "Unfiled"})
        with self.db.write() as conn:

            def change(conn):
                current = self._scope(conn, ctx, workspace_id, page_id)
                revision = current["current_revision_id"] if current else None
                if revision != command.get("expected_note_revision") or ck[
                    "base_note_revision"
                ] != command.get("expected_note_revision"):
                    raise DomainError(
                        "stale_revision", "The saved note changed. Your draft is still available."
                    )
                if current:
                    prior = conn.execute(
                        "SELECT document_hash FROM notebook_documents WHERE note_revision=?",
                        (revision,),
                    ).fetchone()
                    if prior and prior[0] == document_hash(doc):
                        return self.get_in(conn, ctx, page_id)
                if not current and parent is None:
                    root = conn.execute(
                        "SELECT root_id FROM notebooks WHERE owner_id=? "
                        "AND workspace_id=? AND is_unfiled=1",
                        (ctx.owner_id, workspace_id),
                    ).fetchone()
                    if root:
                        root_id = root[0]
                    else:
                        root_id = self.library.apply_in(
                            conn,
                            ctx,
                            workspace_id,
                            folder_staged,
                            derived_request_id(command["request_id"], "root"),
                            None,
                        ).id
                        self._register_in(conn, ctx, workspace_id, root_id, True)
                    from dataclasses import replace

                    operation = staged.operation.model_copy(update={"parent_id": root_id})
                    actual = replace(staged, operation=operation)
                else:
                    actual = staged
                self.library.apply_in(
                    conn,
                    ctx,
                    workspace_id,
                    actual,
                    derived_request_id(command["request_id"], "note"),
                    command.get("expected_tree_revision") if not current else None,
                    actor="owner",
                )
                result = self.get_in(conn, ctx, page_id)
                conn.execute(
                    "UPDATE notebook_drafts SET expected_note_revision=? "
                    "WHERE page_id=? AND checkpoint_id=?",
                    (result["note_revision"], page_id, ck["id"]),
                )
                active = conn.execute(
                    "SELECT * FROM notebook_drafts WHERE page_id=?", (page_id,)
                ).fetchone()
                if active and active["checkpoint_id"] == ck["id"]:
                    normalized_id = uuid.uuid4().hex
                    normalized_revision = active["revision"] + 1
                    conn.execute(
                        (
                            "INSERT INTO notebook_checkpoints "
                            "(id,page_id,owner_id,workspace_id,revision,blob_digest,document_hash,base_note_revision,parent_id,device_id,created_at)"
                            " VALUES (?,?,?,?,?,?,?,?,?,?,?)"
                        ),
                        (
                            normalized_id,
                            page_id,
                            ctx.owner_id,
                            workspace_id,
                            normalized_revision,
                            staged.content.notebook_digest,
                            document_hash(doc),
                            result["note_revision"],
                            result["parent_id"],
                            active["device_id"],
                            self.clock.now().isoformat(),
                        ),
                    )
                    conn.execute(
                        (
                            "UPDATE notebook_drafts SET "
                            "checkpoint_id=?,revision=?,expected_note_revision=?,parent_id=? WHERE "
                            "page_id=?"
                        ),
                        (
                            normalized_id,
                            normalized_revision,
                            result["note_revision"],
                            result["parent_id"],
                            page_id,
                        ),
                    )
                    result = self.get_in(conn, ctx, page_id)
                return result

            return apply_once(
                conn,
                ctx,
                command["request_id"],
                "notebook.commit",
                {"workspace_id": workspace_id, "page_id": page_id, **command},
                change,
                self.clock,
            )

    def get_in(self, conn, ctx, page_id, revision=None):
        node = conn.execute(
            "SELECT * FROM library_nodes WHERE id=? AND owner_id=?", (page_id, ctx.owner_id)
        ).fetchone()
        if not node:
            raise DomainError("not_found", "That page was not found.")
        selected = revision or node["current_revision_id"]
        row = conn.execute(
            "SELECT * FROM notebook_documents WHERE note_id=? AND note_revision=? AND owner_id=?",
            (page_id, selected, ctx.owner_id),
        ).fetchone()
        if not row:
            raise DomainError(
                "not_found", "This is a Library note. Convert a copy to edit it in Notebook."
            )
        doc = json.loads(self.blobs.read(row["blob_digest"]))
        draft = conn.execute(
            "SELECT * FROM notebook_drafts WHERE page_id=? AND owner_id=?", (page_id, ctx.owner_id)
        ).fetchone()
        history = [
            dict(r)
            for r in conn.execute(
                (
                    "SELECT id,number,title,created_at FROM note_revisions WHERE note_id=? "
                    "ORDER BY number DESC"
                ),
                (page_id,),
            )
        ]
        return dict(
            page_id=page_id,
            workspace_id=node["workspace_id"],
            note_revision=selected,
            draft_revision=draft["revision"] if draft else 0,
            checkpoint_id=draft["checkpoint_id"] if draft else None,
            document=doc,
            document_hash=row["document_hash"],
            parent_id=node["parent_id"],
            read_only=doc.get("schema_version") != 1 or not _is_active(conn, page_id),
            representation="notebook",
            revisions=history,
        )

    def get(self, ctx, page_id, revision=None):
        with self.db.read() as conn:
            return self.get_in(conn, ctx, page_id, revision)

    def index(self, ctx, workspace_id):
        tree = self.library.tree(ctx, workspace_id)
        with self.db.read() as conn:
            roots = [
                dict(r)
                for r in conn.execute(
                    (
                        "SELECT n.*,l.title FROM notebooks n JOIN library_nodes l ON "
                        "l.id=n.root_id WHERE n.owner_id=? AND n.workspace_id=? AND "
                        "l.trashed_at IS NULL"
                    ),
                    (ctx.owner_id, workspace_id),
                )
            ]
            page_ids = {
                r[0]
                for r in conn.execute(
                    "SELECT note_id FROM notebook_pages WHERE owner_id=? AND workspace_id=?",
                    (ctx.owner_id, workspace_id),
                )
            }
            drafts = [
                dict(r)
                for r in conn.execute(
                    (
                        "SELECT page_id,revision,updated_at FROM notebook_drafts WHERE "
                        "owner_id=? AND workspace_id=? ORDER BY updated_at DESC"
                    ),
                    (ctx.owner_id, workspace_id),
                )
            ]

        def mark(nodes):
            for n in nodes:
                n["representation"] = "notebook" if n["id"] in page_ids else "legacy"
                mark(n.get("children", []))

        mark(tree["nodes"])
        return {
            "owner_id": ctx.owner_id,
            "library_revision": tree["revision"],
            "registrations": roots,
            "entries": tree["nodes"],
            "drafts": drafts,
            "trash": tree["trash"],
        }
