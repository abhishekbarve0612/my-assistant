"""Asking for a note from sources: queue it, say what it will cost first, and show how a
note was built."""

from __future__ import annotations

import html
import json
import math
from pathlib import Path

from assistant.agent import jobs as agent_jobs
from assistant.agent.policies import policy
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.service import Job, JobService
from assistant.library.preview import standard_page
from assistant.notes import engine, points, render, web_notes
from assistant.notes.sketch import STYLES
from assistant.usage.pricing import quote
from assistant.workspaces.service import SettingsService

MAX_FOCUS = 500
# Rough shape of a run, for the estimate: tokens per character, and the model's share of
# allowed output a call really uses is ignored (the estimate is an upper bound).
CHARS_PER_TOKEN = 4
PROMPT_OVERHEAD = 2_500  # system prompt and schema per call
POINTS_PER_BATCH = 18
SECTIONS = 6


class NotesService:
    def __init__(self, db: Database, clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def make(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        source_ids: list[str],
        request_id: str,
        *,
        focus: str = "",
        length: str = "standard",
        figure_style: str = "hand",
        target_note_id: str | None = None,
        input_revision: str | None = None,
        no_rush: bool = False,
        map_node_id: str | None = None,
        editorial_brief: dict | None = None,
        source_revisions: dict[str, str] | None = None,
    ) -> Job:
        payload = self._payload(source_ids, focus, length, figure_style)
        if target_note_id is not None and input_revision is None:
            raise DomainError("invalid", "Adding to a note needs the revision you saw.")
        material, _ = engine.load_material(self.db, ctx, workspace_id, payload["source_ids"])
        if not material:
            raise DomainError("invalid", "Those sources have no readable text yet.")
        return self.jobs.enqueue(
            ctx,
            workspace_id,
            engine.MAKE_NOTES,
            {
                **payload,
                "target_note_id": target_note_id,
                **({"no_rush": True} if no_rush else {}),
                # A note made for a map topic stays linked to it (maps/topic_notes.py).
                **({"map_node_id": map_node_id} if map_node_id else {}),
                **({"editorial_brief": editorial_brief} if editorial_brief is not None else {}),
                **({"source_revisions": source_revisions} if source_revisions is not None else {}),
            },
            request_id,
            input_revision=input_revision,
        )

    @staticmethod
    def _payload(source_ids: list[str], focus: str, length: str, figure_style: str) -> dict:
        ids = list(dict.fromkeys(s for s in source_ids if isinstance(s, str) and s))
        if not ids or len(ids) > engine.MAX_SOURCES:
            raise DomainError("invalid", f"Choose one to {engine.MAX_SOURCES} sources.")
        focus = " ".join((focus or "").split())
        if len(focus) > MAX_FOCUS:
            raise DomainError("invalid", f"Say the focus in {MAX_FOCUS} characters.")
        if length not in engine.LENGTHS:
            raise DomainError("invalid", f"Length is one of {list(engine.LENGTHS)}.")
        if figure_style not in STYLES:
            raise DomainError("invalid", f"Figure style is one of {list(STYLES)}.")
        return {"source_ids": ids, "focus": focus, "length": length, "figure_style": figure_style}

    def estimate(self, ctx: OwnerContext, workspace_id: str, source_ids: list[str]) -> dict:
        """How much would be read and the most it can cost, before asking."""
        payload = self._payload(source_ids, "", "standard", "hand")
        material, unread = engine.load_material(self.db, ctx, workspace_id, payload["source_ids"])
        chars = sum(len(c["text"]) for c in material)
        keys = [points.chunk_key(c) for c in material]
        done = points.cached(self.db, ctx, keys)
        todo = [c for c in material if points.chunk_key(c) not in done]
        read_calls = len(points._batches(todo))
        expected_points = len(material) * 3
        quick = chars <= engine.QUICK_CHARS and expected_points <= engine.QUICK_POINTS
        calls: list[tuple[str, int]] = [
            ("note_points", sum(len(c["text"]) for c in todo) // CHARS_PER_TOKEN
             + read_calls * PROMPT_OVERHEAD)
        ]  # fmt: skip
        listing_tokens = expected_points * 60
        if quick:
            calls.append(("notes_compose", listing_tokens + PROMPT_OVERHEAD))
        else:
            calls.append(("notes_outline", listing_tokens + PROMPT_OVERHEAD))
            per = listing_tokens // SECTIONS + PROMPT_OVERHEAD
            calls += [("notes_section", per)] * SECTIONS
            calls.append(("notes_finish", listing_tokens // 2 + PROMPT_OVERHEAD))
        settings = SettingsService(self.db, self.clock).get(ctx)
        total, priced, models = 0, True, set()
        for name, tokens in calls:
            p = policy(name, settings)
            model = agent_jobs.live_model(p.tier, p.name)
            if model is None:
                priced = False
                continue
            models.add(model.model)
            rounds = read_calls if name == "note_points" else 1
            out = p.max_output_tokens * max(rounds, 1 if name != "note_points" else 0)
            found = quote(model.model, tokens, out)
            try:
                total += found.bound()
            except DomainError:
                priced = False
        return {
            "characters": chars,
            "chunks": len(material),
            "unread_chunks": unread,
            "already_read_chunks": len(material) - len(todo),
            "calls": (read_calls + len(calls) - 1),
            "shape": "one call" if quick else "outline and sections",
            "upper_bound_usd": round(total / 1_000_000, 2) if priced else None,
            "models": sorted(models),
            "live": bool(models),
            "minutes_to_read": max(2, math.ceil(chars / 5 / 230 / 3)),
        }

    def build_for_revision(self, ctx: OwnerContext, note_id: str, revision_id: str) -> dict | None:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM note_builds WHERE owner_id = ? AND note_id = ?"
                " AND note_revision = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (ctx.owner_id, note_id, revision_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "note_id": note_id,
            "note_revision": revision_id,
            "spec": json.loads(row["spec_json"]),
            "points": json.loads(row["points_json"]),
            "report": json.loads(row["report_json"]),
            "created_at": row["created_at"],
        }

    def build(self, ctx: OwnerContext, note_id: str) -> dict:
        """How a note was made: its last build's report and spec."""
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT note_revision, job_id, spec_json, points_json, report_json, created_at"
                " FROM note_builds"
                " WHERE note_id = ? AND owner_id = ? ORDER BY created_at DESC LIMIT 1",
                (note_id, ctx.owner_id),
            ).fetchone()
        if row is None:
            raise DomainError("not_found", "That note was not made from sources.")
        report = json.loads(row["report_json"])
        return {
            "note_id": note_id,
            "note_revision": row["note_revision"],
            "job_id": row["job_id"],
            "created_at": row["created_at"],
            "report": report,
            "style": report.get("style", "hand"),
            "spec": json.loads(row["spec_json"]),
            "points": json.loads(row["points_json"]),
        }

    def to_web_notes(self, ctx: OwnerContext, note_id: str, folder_id: str | None = None) -> dict:
        """Write the note into the owner's Web Notes library as a draft page (or update the
        draft written before), for them to review, move and publish."""
        built = self.build(ctx, note_id)
        with self.db.read() as conn:
            prior = conn.execute(
                "SELECT folder_id, page_id FROM note_drafts WHERE note_id = ? AND owner_id = ?",
                (note_id, ctx.owner_id),
            ).fetchone()
            folder_id = folder_id or (prior["folder_id"] if prior else None)
            query = (
                "SELECT id, path FROM source_folders WHERE owner_id = ? AND kind = 'web_notes'"
                " AND removed_at IS NULL"
            )
            params: tuple = (ctx.owner_id,)
            if folder_id:
                query += " AND id = ?"
                params += (folder_id,)
            folder = conn.execute(query + " ORDER BY created_at LIMIT 1", params).fetchone()
        if folder is None:
            raise DomainError(
                "not_found",
                "Add your Web Notes folder under Sources first; the draft goes into its Library.",
            )
        title = built["spec"]["title"]
        body = render.render(built["spec"], built["points"], built["report"], built["style"])
        page = standard_page(title, f"<h1>{html.escape(title)}</h1>{body}")
        page_id = prior["page_id"] if prior and prior["folder_id"] == folder["id"] else None
        written = web_notes.write_draft(Path(folder["path"]), title, page, page_id)
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO note_drafts (owner_id, note_id, folder_id, page_id, path, written_at)"
                " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (note_id) DO UPDATE SET"
                " folder_id = excluded.folder_id, page_id = excluded.page_id,"
                " path = excluded.path, written_at = excluded.written_at",
                (ctx.owner_id, note_id, folder["id"], written["page_id"], written["path"], now),
            )
        return {**written, "folder_id": folder["id"], "written_at": now}
