"""Personal teaching marks are separate from the note and scoped to its exact revision."""

import hashlib
import json
import uuid
from typing import Literal

from pydantic import Field, ValidationError

from assistant.continuity.scope import not_found
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.learning.activity_models import Strict
from assistant.learning.evidence import validate_refs
from assistant.notes import anchors


class NoteOverlayInput(Strict):
    note_id: str
    revision_id: str
    anchor_key: str = Field(min_length=1, max_length=200)
    kind: Literal["trap", "helpful_example", "question", "connection", "return_here"]
    text: str = Field(min_length=1, max_length=600)
    supporting_refs: list[dict] = Field(default_factory=list, max_length=12)


class OverlayService:
    def __init__(self, db, clock, library, notes):
        self.db, self.clock, self.library, self.notes = db, clock, library, notes

    def _note(self, ctx, note_id, revision_id):
        note = self.library.get_note(ctx, note_id, revision_id)
        with self.db.read() as conn:
            workspace = conn.execute(
                "SELECT personal FROM workspaces WHERE id = ? AND owner_id = ?",
                (note["workspace_id"], ctx.owner_id),
            ).fetchone()
        if workspace is None or workspace[0]:
            raise DomainError(
                "invalid", "Teaching overlays use learning notes, not personal reflections."
            )
        return note

    def manifest(self, ctx, note_id, revision_id):
        note = self._note(ctx, note_id, revision_id)
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT manifest_json FROM note_revision_manifests WHERE id = ?"
                " AND note_id = ? AND owner_id = ?",
                (revision_id, note_id, ctx.owner_id),
            ).fetchone()
        if row:
            return json.loads(row[0])
        return anchors.fallback(note, self.notes.build_for_revision(ctx, note_id, revision_id))

    def propose(self, ctx, input, request_id):
        try:
            body = NoteOverlayInput.model_validate(input)
        except ValidationError as exc:
            raise DomainError(
                "invalid", "Choose a note revision and a short teaching mark."
            ) from exc
        note = self._note(ctx, body.note_id, body.revision_id)
        manifest = self.manifest(ctx, body.note_id, body.revision_id)
        keys = {a["key"] for s in manifest["segments"] for a in s["anchors"]} | {"whole"}

        def mutation(conn):
            if note["trashed"] or body.anchor_key not in keys:
                raise DomainError(
                    "invalid", "That teaching anchor is unavailable on this revision."
                )
            material = validate_refs(conn, ctx, note["workspace_id"], body.supporting_refs)
            dependencies = {ref["id"] for ref in material}
            for ref in material:
                if ref["kind"] == "attempt":
                    attempt = conn.execute(
                        "SELECT source_refs_json FROM attempts WHERE id = ?", (ref["id"],)
                    ).fetchone()
                    dependencies.update(r["id"] for r in json.loads(attempt[0]))
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO note_learning_overlays (id, owner_id, workspace_id, note_id,"
                " revision_id, anchor_key, kind, text, supporting_refs_json,"
                " dependency_ids_json, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id,
                    ctx.owner_id,
                    note["workspace_id"],
                    body.note_id,
                    body.revision_id,
                    body.anchor_key,
                    body.kind,
                    body.text.strip(),
                    json.dumps(material),
                    json.dumps(sorted(dependencies)),
                    now,
                    now,
                ),
            )
            for ref in material:
                link(
                    conn,
                    ctx,
                    ("note_learning_overlay", new_id),
                    (ref["kind"], ref["id"]),
                    "derived_from",
                    self.clock,
                )
            return self._view(self._row(conn, ctx, new_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "overlay.propose", body.model_dump(), mutation, self.clock
            )

    def list(self, ctx, note_id, revision_id):
        note = self._note(ctx, note_id, revision_id)
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM note_learning_overlays WHERE owner_id = ?"
                " AND note_id = ? AND revision_id = ? ORDER BY created_at, rowid",
                (ctx.owner_id, note_id, revision_id),
            ).fetchall()
        items = [self._view(row) for row in rows]
        if note["trashed"]:
            items = [{**item, "state": "unavailable", "text": ""} for item in items]
        manifest = self.manifest(ctx, note_id, revision_id)
        for segment in manifest["segments"]:
            if segment.get("question"):
                segment["question"].pop("answer", None)
        return {
            "note_id": note_id,
            "revision_id": revision_id,
            "items": items,
            "manifest": manifest,
        }

    def decide(self, ctx, overlay_id, decision, expected_revision, request_id):
        if decision not in {"accept", "dismiss"}:
            raise DomainError("invalid", "Accept or dismiss this teaching mark.")

        def mutation(conn):
            row = self._row(conn, ctx, overlay_id)
            if row["revision"] != expected_revision or row["state"] != "proposed":
                raise DomainError("stale_revision", "This teaching mark changed or is unavailable.")
            validate_refs(conn, ctx, row["workspace_id"], json.loads(row["supporting_refs_json"]))
            conn.execute(
                "UPDATE note_learning_overlays SET state = ?, revision = revision + 1,"
                " updated_at = ? WHERE id = ?",
                (
                    "accepted" if decision == "accept" else "dismissed",
                    stamp(self.clock.now()),
                    overlay_id,
                ),
            )
            return self._view(self._row(conn, ctx, overlay_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "overlay.decide",
                {"id": overlay_id, "decision": decision, "revision": expected_revision},
                mutation,
                self.clock,
            )

    def skim(self, ctx, note_id, revision_id):
        manifest = self.manifest(ctx, note_id, revision_id)
        segments = manifest["segments"]
        question = next((s["question"] for s in segments if s.get("question")), None)
        return {
            "note_id": note_id,
            "revision_id": revision_id,
            "complete": manifest["complete"],
            "summary": " ".join(s["summary"] for s in segments if s.get("summary"))[:1200]
            if manifest["complete"]
            else "This revision has incomplete structured content; use the exact stored page.",
            "headings": [
                a["label"] for s in segments for a in s["anchors"] if a["kind"] == "section"
            ],
            "diagram": next((s["diagram"] for s in segments if s.get("diagram")), None),
            "trap": next((s["trap"] for s in segments if s.get("trap")), None),
            "question": {"key": question["key"], "text": question["text"]} if question else None,
        }

    def reveal_question(self, ctx, note_id, revision_id, request_id):
        note = self._note(ctx, note_id, revision_id)
        manifest = self.manifest(ctx, note_id, revision_id)
        question = next((s["question"] for s in manifest["segments"] if s.get("question")), None)
        if question is None:
            raise DomainError("not_found", "This revision has no checked skim question.")

        def mutation(conn):
            fingerprint = hashlib.sha256(
                json.dumps(
                    [question["text"], question["answer"]], sort_keys=True, ensure_ascii=False
                ).encode()
            ).hexdigest()
            conn.execute(
                "INSERT OR IGNORE INTO learning_task_exposures VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    note["workspace_id"],
                    f"note:{note_id}",
                    question["key"],
                    fingerprint,
                    "solution",
                    stamp(self.clock.now()),
                ),
            )
            return {"key": question["key"], "answer": question["answer"]}

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "overlay.reveal",
                {"note_id": note_id, "revision_id": revision_id},
                mutation,
                self.clock,
            )

    @staticmethod
    def _row(conn, ctx, overlay_id):
        row = conn.execute(
            "SELECT * FROM note_learning_overlays WHERE id = ? AND owner_id = ?",
            (overlay_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("teaching mark")
        return row

    @staticmethod
    def _view(row):
        view = dict(row)
        view["supporting_refs"] = json.loads(view.pop("supporting_refs_json"))
        view.pop("dependency_ids_json")
        view.pop("owner_id")
        return view


def invalidate(conn, ctx, target_id, clock):
    rows = conn.execute(
        "SELECT o.* FROM note_learning_overlays o, json_each(o.dependency_ids_json) d"
        " WHERE o.owner_id = ? AND d.value = ?",
        (ctx.owner_id, target_id),
    ).fetchall()
    for row in rows:
        conn.execute(
            "UPDATE note_learning_overlays SET text = '', supporting_refs_json = '[]',"
            " dependency_ids_json = '[]', state = 'unavailable', revision = revision + 1,"
            " updated_at = ? WHERE id = ?",
            (stamp(clock.now()), row["id"]),
        )
        cleared = OverlayService._view(
            conn.execute(
                "SELECT * FROM note_learning_overlays WHERE id = ?", (row["id"],)
            ).fetchone()
        )
        conn.execute(
            "UPDATE operation_receipts SET result_json = ? WHERE owner_id = ?"
            " AND operation IN ('overlay.propose', 'overlay.decide')"
            " AND json_extract(result_json, '$.id') = ?",
            (json.dumps(cleared), ctx.owner_id, row["id"]),
        )
