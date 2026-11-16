"""Turn a saved notebook page into study material: a study guide or recall questions.

Both are explicit owner actions on a pinned, committed page revision (spec "Later study
outputs"). Nothing here runs on typing, saving or reading.

A study guide reuses the notes engine. The page is snapshotted as the owner's own authored
material (a source named "Notebook page: <title>"), and the readable sources attached to the
page go in beside it as separate sources, so the guide can tell the owner's claims from
independently sourced ones. The guide is a new linked `study_guide` record; the notebook page
itself is never replaced.

Recall questions reuse the existing "Make recall questions" path for Library notes: a notebook
page is a `my_note` whose committed revision already has search chunks.
"""

from __future__ import annotations

import json

from assistant.core.contracts import DomainError
from assistant.notebooks.document import document_text
from assistant.notebooks.render import render_document
from assistant.notebooks.service import derived_request_id
from assistant.notes import engine
from assistant.sources.models import SourceInput
from assistant.sources.service import MAX_NAME, VISIBLE_IN_WORKSPACE

PREFIX = "Notebook page: "
MIN_CHARS = 40
GUIDE_FOCUS = (
    "One source is the owner's own notebook page ('Notebook page: ...'). Treat it as the "
    "owner's current understanding, not as an authority. Keep the owner's examples and "
    "questions, follow the other attached sources where they disagree, and say plainly "
    "where the page and a source differ."
)
LENGTHS = ("short", "standard", "deep")


class NotebookStudy:
    def __init__(self, db, clock, notebooks, sources, notes, recall) -> None:
        self.db, self.clock = db, clock
        self.notebooks, self.sources, self.notes, self.recall = notebooks, sources, notes, recall

    # Shared checks

    def _page(self, ctx, page_id: str, note_revision: str) -> dict:
        state = self.notebooks.get(ctx, page_id)
        if state["read_only"]:
            raise DomainError("conflict", "This page can't be used for study material right now.")
        if state["note_revision"] != note_revision:
            raise DomainError(
                "stale_revision", "The page changed. Save it, then ask again for this version."
            )
        if len(document_text(state["document"]).strip()) < MIN_CHARS:
            raise DomainError("empty", "Write a little more on this page first.")
        return state

    def _snapshot(self, ctx, state: dict, request_id: str) -> dict:
        """The page as a source. Same words give the same revision; no new copy is made."""
        doc = state["document"]
        title = (doc.get("title") or "Untitled page").strip() or "Untitled page"
        name = (PREFIX + title)[:MAX_NAME]
        result = self.sources.ingest(
            ctx,
            state["workspace_id"],
            SourceInput(
                kind="html",
                name=name,
                data=render_document(doc).encode(),
                origin={
                    "notebook_page_id": state["page_id"],
                    "note_revision": state["note_revision"],
                },
            ),
            derived_request_id(request_id, "study-source"),
        )
        return {"source_id": result.source_id, "revision": result.revision, "name": name}

    def _attached(self, ctx, state: dict) -> tuple[list[str], list[str]]:
        """Readable attached sources, and the labels of any no longer available."""
        found, missing = [], []
        with self.db.read() as conn:
            for ref in state["document"]["sources"]:
                sid = ref.get("source_id")
                if not sid:
                    continue
                row = conn.execute(
                    "SELECT 1 FROM sources s WHERE s.id = ? AND s.owner_id = ?"
                    " AND s.state = 'active' AND " + VISIBLE_IN_WORKSPACE,
                    (sid, ctx.owner_id, state["workspace_id"], state["workspace_id"]),
                ).fetchone()
                if row is None:
                    missing.append(ref.get("label") or "A source")
                elif sid not in found:
                    found.append(sid)
        return found[: engine.MAX_SOURCES - 1], missing

    # Study guide

    def guide_estimate(self, ctx, page_id: str, command: dict) -> dict:
        state = self._page(ctx, page_id, command["note_revision"])
        own = self._snapshot(ctx, state, command["request_id"])
        attached, missing = self._attached(ctx, state)
        estimate = self.notes.estimate(ctx, state["workspace_id"], [own["source_id"], *attached])
        return {
            **estimate,
            "page_source": own,
            "attached_sources": len(attached),
            "unavailable_sources": missing,
        }

    def guide(self, ctx, page_id: str, command: dict) -> dict:
        prior = self._find(ctx, command["request_id"])
        if prior is not None:
            if prior["page_id"] != page_id or prior["note_revision"] != command["note_revision"]:
                raise DomainError("request_id_conflict", "This request belongs to another page.")
            return prior
        if command.get("length", "standard") not in LENGTHS:
            raise DomainError("invalid", f"Length is one of {list(LENGTHS)}.")
        state = self._page(ctx, page_id, command["note_revision"])
        own = self._snapshot(ctx, state, command["request_id"])
        attached, _ = self._attached(ctx, state)
        extra = " ".join((command.get("focus") or "").split())
        focus = (GUIDE_FOCUS + (" Owner's focus: " + extra if extra else ""))[:500]
        job = self.notes.make(
            ctx,
            state["workspace_id"],
            [own["source_id"], *attached],
            derived_request_id(command["request_id"], "study-guide"),
            focus=focus,
            length=command.get("length", "standard"),
        )
        with self.db.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO notebook_study_guides (job_id, owner_id, workspace_id,"
                " page_id, note_revision, page_source_id, request_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    job.id,
                    ctx.owner_id,
                    state["workspace_id"],
                    page_id,
                    state["note_revision"],
                    own["source_id"],
                    command["request_id"],
                    self.clock.now().isoformat(),
                ),
            )
        return self._find(ctx, command["request_id"])

    def _find(self, ctx, request_id: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM notebook_study_guides WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
            return _item(conn, row) if row else None

    def guides(self, ctx, page_id: str) -> list[dict]:
        self.notebooks.get(ctx, page_id)
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM notebook_study_guides WHERE owner_id = ? AND page_id = ?"
                " ORDER BY created_at DESC",
                (ctx.owner_id, page_id),
            ).fetchall()
            return [_item(conn, r) for r in rows]

    # Recall questions

    def recall_questions(self, ctx, page_id: str, command: dict) -> dict:
        state = self._page(ctx, page_id, command["note_revision"])
        return self.recall.queue(ctx, state["workspace_id"], "note", page_id, command["request_id"])


def _item(conn, row) -> dict:
    job = conn.execute(
        "SELECT state, result_json, error_json FROM jobs WHERE id = ?", (row["job_id"],)
    ).fetchone()
    result = json.loads(job["result_json"]) if job and job["result_json"] else {}
    guide = None
    if result.get("note_id"):
        node = conn.execute(
            "SELECT title, trashed_at FROM library_nodes WHERE id = ?", (result["note_id"],)
        ).fetchone()
        if node is not None and node["trashed_at"] is None:
            guide = {"note_id": result["note_id"], "title": node["title"]}
    return {
        "job_id": row["job_id"],
        "page_id": row["page_id"],
        "note_revision": row["note_revision"],
        "state": job["state"] if job else "unavailable",
        "skipped": result.get("skipped"),
        "guide": guide,
        "created_at": row["created_at"],
    }
