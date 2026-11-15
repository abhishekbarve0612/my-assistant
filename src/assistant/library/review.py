"""Reviews of the owner's own notes, with teacher-style marks.

A review reads one revision of a my-note and never changes it. It returns marks anchored to
character spans of that revision: mistake (red), missed (amber), clarity (blue), and good
(green), each with a message and, where the reviewer gave one that resolves, a source
reference. It may also offer a polished version that the owner can accept; accepting adds a
new note revision through the library, so the original stays in the history.

Mistake and missed marks are learning evidence: a published review records a
rubric_reviewed attempt with the rubric, and missed points become recall proposals that
wait for the owner. The owner can dispute any mark.

The review runs as a `note_review` job. The reviewer is a port: wave 2 plugs in the
note_review policy (Task 13); until then demo mode returns an empty review. Marks are
validated before they are stored: spans must lie inside the reviewed text, and a source
reference that does not resolve is dropped rather than shown as a link. When the owner edits
the note later, a mark whose quoted text is no longer at its span is shown as stale.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime

from assistant.agent.contracts import ModelMessage, ModelPort, is_live, model_for
from assistant.agent.policies import policy
from assistant.agent.structured import run_policy
from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found
from assistant.continuity.service import ContinuityService
from assistant.core.clock import Clock, FrozenClock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.learning.models import AttemptInput
from assistant.learning.recall import insert_proposals
from assistant.learning.service import MAX_ANSWER, insert_attempt, insert_feedback
from assistant.library.models import MAX_DOCUMENT_BYTES, LibraryResult
from assistant.library.service import LibraryService
from assistant.retrieval.citations import lookup
from assistant.usage.service import BudgetService
from assistant.workspaces.service import SettingsService

NOTE_REVIEW = "note_review"
MARK_KINDS = ("mistake", "missed", "clarity", "good")
MAX_MARKS = 40
MAX_REVIEW_CHARS = 100_000
DEMO_RUBRIC = "Demo mode: no model reviewed this note."

Reviewer = Callable[[JobRuntime, dict], Awaitable[dict]]
_reviewer: Reviewer | None = None


def set_reviewer(reviewer: Reviewer | None) -> None:
    """The live reviewer: `await reviewer(runtime, request) -> draft`.

    `request` has note_id, note_revision, format, title, text, and against (references).
    The draft has rubric, summary, marks [{kind, start, end, message, suggestion?,
    source_ref?}], and polished (text in the note's format, or None). A reviewer that calls
    a paid model must reserve budget and call `runtime.mark_dispatch` first.
    """
    global _reviewer
    _reviewer = reviewer


def get_reviewer() -> Reviewer | None:
    return _reviewer


async def _demo_reviewer(runtime: JobRuntime, request: dict) -> dict:
    return {"rubric": DEMO_RUBRIC, "summary": None, "marks": [], "polished": None}


MAX_MATERIAL = 6


class PolicyReviewer:
    """The reviewer that asks a model, using the note_review policy (Task 13).

    Only a paid model is asked; with the demo model the review stays empty, so demo mode
    never invents marks. `always` asks whatever model is configured (tests script one).
    The policy anchors marks by exact quote; offsets are computed here, and the cited
    locations must be ones we gave.
    """

    def __init__(self, models: dict[str, ModelPort], *, always: bool = False) -> None:
        self.models = models
        self.always = always

    async def __call__(self, runtime: JobRuntime, request: dict) -> dict:
        job = runtime.job
        db, clock = runtime.service.db, runtime.service.clock
        ctx = job.ctx
        settings = SettingsService(db, clock).get(ctx)
        pol = policy("note_review", settings)
        model = model_for(self.models, pol.tier, pol.name)
        if not (is_live(model) or self.always):
            return await _demo_reviewer(runtime, request)
        with db.read() as conn:
            material = _material(conn, ctx, request["against"])
        text = request["text"]
        shape = (
            "The note is Markdown: write polished_html as Markdown text, not HTML."
            if request["format"] == "markdown"
            else "The note is HTML: write polished_html as HTML."
        )
        message = f"Title: {request['title']}\n{shape}\n\nThe note:\n{text}"
        sources = "\n\n".join(
            f"[source_id={m['source_id']} location_id={m['location_id']}] {m['heading']}\n"
            f"{m['text'][:4_000]}"
            for m in material
        )
        result = await run_policy(
            ctx,
            pol,
            pol.request(
                [ModelMessage.text("user", message)],
                volatile=f"Material the note is about:\n{sources or 'None was given.'}",
                attribution={"job_id": job.id, "workspace_id": job.workspace_id},
            ),
            model,
            budgets=BudgetService(db, clock),
            study_session_id=job.study_session_id,
            request_id=f"{job.id}:note_review",
            inputs={"note_text": text, "location_ids": [m["location_id"] for m in material]},
            on_dispatch=runtime.mark_dispatch,
        )
        return to_draft(result.data, text, material)


def _material(conn: sqlite3.Connection, ctx: OwnerContext, against: list[dict]) -> list[dict]:
    """The cited locations of the sources and guides the note is about."""
    found = []
    for ref in against:
        location = ref.get("location_id")
        if isinstance(location, str):
            row = lookup(conn, ctx, ref["id"], ref.get("revision"), location)
            if row is not None:
                found.append(row)
            continue
        # A whole guide/source reference retains the chosen revision, and expands to
        # actual stored locations so the model can quote verifiable citations.
        if ref["kind"] in {"study_guide", "my_note"}:
            rows = conn.execute(
                "SELECT c.location_id FROM note_chunks c JOIN library_nodes n ON n.id = c.note_id"
                " WHERE n.owner_id = ? AND n.id = ?"
                " AND c.revision_id = COALESCE(?, n.current_revision_id) ORDER BY c.ordinal",
                (ctx.owner_id, ref["id"], ref.get("revision")),
            ).fetchall()
        elif ref["kind"] == "source":
            rows = conn.execute(
                "SELECT c.location_id FROM source_chunks c JOIN sources s ON s.id = c.source_id"
                " WHERE s.owner_id = ? AND s.id = ?"
                " AND c.revision_id = COALESCE(?, s.current_revision_id) ORDER BY c.ordinal",
                (ctx.owner_id, ref["id"], ref.get("revision")),
            ).fetchall()
        else:
            continue
        for row in rows[:MAX_MATERIAL]:
            resolved = lookup(conn, ctx, ref["id"], ref.get("revision"), row["location_id"])
            if resolved is not None:
                found.append(resolved)
    return found[:MAX_MATERIAL]


def to_draft(data: dict, text: str, material: list[dict]) -> dict:
    """The policy's quote-anchored marks as span-anchored draft marks."""
    by_location = {(m["source_id"], m["location_id"]): m for m in material}
    used: set[int] = set()
    marks = []
    for mark in data["marks"]:
        start = text.find(mark["quote"])
        while start in used:  # the same quote marked twice anchors to its next occurrence
            following = text.find(mark["quote"], start + 1)
            if following < 0:
                break
            start = following
        used.add(start)
        cited = by_location.get((mark["source_id"], mark["location_id"]))
        source_ref = None
        if cited is not None:
            source_ref = {
                "kind": "source_location",
                "id": cited["source_id"],
                "revision": cited["revision"],
                "location_id": cited["location_id"],
            }
        marks.append(
            {
                "kind": mark["kind"],
                "start": start,
                "end": start + len(mark["quote"]),
                "message": mark["message"],
                "suggestion": mark["suggestion"] or None,
                "source_ref": source_ref,
            }
        )
    return {
        "rubric": data["rubric"],
        "summary": None,
        "marks": marks,
        "polished": data["polished_html"],
    }


@dataclass(frozen=True)
class ReviewMark:
    id: str
    kind: str
    start: int
    end: int
    message: str
    suggestion: str | None
    source_ref: dict | None
    disputed: bool
    quote: str = ""
    stale: bool = False

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class NoteReview:
    id: str
    note_id: str
    note_revision: str
    marks: list[ReviewMark]
    polished: str | None
    rubric: str
    format: str = "markdown"
    summary: str | None = None
    state: str = "ready"
    attempt_id: str | None = None
    accepted_revision: str | None = None
    current_note_revision: str | None = None
    against: list[dict] = field(default_factory=list)
    created_at: str = ""

    def to_json(self) -> dict:
        return asdict(self)


def clean_draft(conn: sqlite3.Connection, ctx: OwnerContext, request: dict, draft: dict) -> dict:
    """Keep only what can be shown truthfully: valid spans and resolving references."""
    text = request["text"]
    rubric = draft.get("rubric")
    if not isinstance(rubric, str) or not rubric.strip():
        raise ValueError("a note review must state its rubric")
    marks = []
    for mark in (draft.get("marks") or [])[:MAX_MARKS]:
        if not isinstance(mark, dict) or mark.get("kind") not in MARK_KINDS:
            continue
        start, end = mark.get("start"), mark.get("end")
        if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(text)):
            continue
        message = mark.get("message")
        if not isinstance(message, str) or not message.strip():
            continue
        suggestion = mark.get("suggestion")
        marks.append(
            {
                "kind": mark["kind"],
                "start": start,
                "end": end,
                "message": message.strip()[:500],
                "suggestion": suggestion.strip()[:1000] if isinstance(suggestion, str) else None,
                "source_ref": _resolved(conn, ctx, mark.get("source_ref")),
            }
        )
    polished = draft.get("polished")
    if not isinstance(polished, str) or not polished.strip() or polished == text:
        polished = None
    elif len(polished.encode()) > MAX_DOCUMENT_BYTES:
        polished = None
    summary = draft.get("summary")
    return {
        "rubric": rubric.strip()[:2000],
        "summary": summary.strip()[:1000] if isinstance(summary, str) else None,
        "marks": marks,
        "polished": polished,
    }


def _resolved(conn: sqlite3.Connection, ctx: OwnerContext, ref: object) -> dict | None:
    if not isinstance(ref, dict):
        return None
    try:
        (cleaned,) = refs.clean([ref])
    except DomainError:
        return None
    return cleaned if refs.exists(conn, ctx, cleaned) is True else None


def _mark(row: sqlite3.Row, disputed: bool, current_text: str | None) -> ReviewMark:
    stale = current_text is not None and (
        current_text[row["start_at"] : row["end_at"]] != row["quote"]
    )
    return ReviewMark(
        id=row["id"],
        kind=row["kind"],
        start=row["start_at"],
        end=row["end_at"],
        message=row["message"],
        suggestion=row["suggestion"],
        source_ref=json.loads(row["source_ref_json"]) if row["source_ref_json"] else None,
        disputed=disputed,
        quote=row["quote"],
        stale=stale,
    )


class ReviewService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        library: LibraryService,
        jobs: JobService | None = None,
        continuity: ContinuityService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.library = library
        self.jobs = jobs or JobService(db, clock)
        self.continuity = continuity or ContinuityService(db, clock, jobs=self.jobs)

    def request(
        self, ctx: OwnerContext, note_id: str, against: list[dict] | None, request_id: str
    ) -> Job:
        """Queue a review of the note's current revision. Returns the job; its ID is the
        review's ID once the job succeeds."""
        note = self.library.get_note(ctx, note_id)
        if note.get("representation") == "notebook":
            raise DomainError(
                "conflict",
                "Use Notebook assistance for this page; "
                "legacy assessment cannot edit its rich document.",
            )
        against = refs.clean(note.get("against", []) if against is None else against)
        if note["kind"] != "my_note":
            raise DomainError("invalid", "Only your own notes get a review.")
        if note["trashed"]:
            raise DomainError("invalid", "Restore this note from Trash before a review.")
        if len(note["content"]) > MAX_REVIEW_CHARS:
            raise DomainError("too_large", "This note is too long to review in one go.")
        session_id = self.continuity.note_use(ctx, note["workspace_id"])
        payload = {
            "note_id": note_id,
            "workspace_id": note["workspace_id"],
            "note_revision": note["revision"],
            "format": note["format"],
            "title": note["title"],
            "text": note["content"],
            "against": against,
        }
        return self.jobs.enqueue(
            ctx,
            note["workspace_id"],
            NOTE_REVIEW,
            payload,
            request_id,
            note["revision"],
            study_session_id=session_id,
        )

    def list(self, ctx: OwnerContext, note_id: str, revision: str | None = None) -> list[dict]:
        # First scope through the library; an owner cannot enumerate another note's jobs.
        note = self.library.get_note(ctx, note_id)
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE owner_id = ? AND workspace_id = ? AND kind = ?"
                " AND json_extract(payload_json, '$.note_id') = ?"
                " AND (? IS NULL OR input_revision = ?) ORDER BY created_at DESC, rowid DESC",
                (ctx.owner_id, note["workspace_id"], NOTE_REVIEW, note_id, revision, revision),
            ).fetchall()
        items = []
        for row in rows:
            job = Job.from_row(row)
            review = self.get(ctx, job.id).to_json() if job.state == "succeeded" else None
            items.append(
                {
                    "review_id": job.id,
                    "note_revision": job.input_revision,
                    "job": job.to_json(),
                    "review": review,
                }
            )
        # Exports intentionally omit queue bookkeeping, so completed reviews must
        # remain discoverable even when their original job record is not retained.
        with self.db.read() as conn:
            completed = conn.execute(
                "SELECT id, note_revision FROM note_reviews WHERE owner_id = ? AND note_id = ?"
                " AND (? IS NULL OR note_revision = ?) ORDER BY created_at DESC, rowid DESC",
                (ctx.owner_id, note_id, revision, revision),
            ).fetchall()
        known = {item["review_id"] for item in items}
        for row in completed:
            if row["id"] in known:
                continue
            review = self.get(ctx, row["id"]).to_json()
            items.append(
                {
                    "review_id": row["id"],
                    "note_revision": row["note_revision"],
                    "job": None,
                    "review": review,
                }
            )
        return sorted(
            items, key=lambda item: (item["review"] or item["job"])["created_at"], reverse=True
        )

    def get(self, ctx: OwnerContext, review_id: str) -> NoteReview:
        with self.db.read() as conn:
            row = self._row(conn, ctx, review_id)
            mark_rows = conn.execute(
                "SELECT * FROM review_marks WHERE review_id = ? ORDER BY position",
                (review_id,),
            ).fetchall()
            disputed = {
                d["target_id"]
                for d in conn.execute(
                    "SELECT target_id FROM disputes WHERE owner_id = ?"
                    " AND target_kind = 'review_mark'",
                    (ctx.owner_id,),
                )
            }
        current = self.library.get_note(ctx, row["note_id"])
        changed = current["revision"] != row["note_revision"]
        current_text = current["content"] if changed else None
        return NoteReview(
            id=row["id"],
            note_id=row["note_id"],
            note_revision=row["note_revision"],
            marks=[_mark(m, m["id"] in disputed, current_text) for m in mark_rows],
            polished=row["polished"],
            rubric=row["rubric"],
            format=row["format"],
            summary=row["summary"],
            state=row["state"],
            attempt_id=row["attempt_id"],
            accepted_revision=row["accepted_revision"],
            current_note_revision=current["revision"],
            against=json.loads(row["against_json"]),
            created_at=row["created_at"],
        )

    def accept(
        self, ctx: OwnerContext, review_id: str, expected_note_revision: str, request_id: str
    ) -> LibraryResult:
        """Save the polished version as the note's next revision, by the owner's hand."""
        with self.db.read() as conn:
            row = self._row(conn, ctx, review_id)
        if row["state"] == "accepted":
            if row["accept_request_id"] == request_id:
                return LibraryResult(**json.loads(row["accept_result_json"]))
            raise DomainError("conflict", "You already accepted this review's polished version.")
        if row["polished"] is None:
            raise DomainError("invalid", "This review has no polished version to accept.")
        current_note = self.library.get_note(ctx, row["note_id"])
        if current_note.get("representation") == "notebook":
            raise DomainError(
                "conflict", "This polished version cannot replace a Notebook document."
            )
        current = current_note["revision"]
        if expected_note_revision != row["note_revision"] or current != row["note_revision"]:
            raise DomainError(
                "stale_revision",
                "The note changed since this review, so its polished version would undo"
                " your edits.",
                details={"current_note_revision": current, "reviewed": row["note_revision"]},
            )
        body = "html" if row["format"] == "html" else "markdown"
        operation = {
            "type": "edit_note",
            "note_id": row["note_id"],
            "expected_note_revision": expected_note_revision,
            body: row["polished"],
            "review_id": review_id,
        }
        tree = self.library.tree(ctx, row["workspace_id"])["revision"]
        result = self.library.apply(
            ctx, row["workspace_id"], operation, tree, request_id, actor="owner"
        )
        with self.db.write() as conn:
            conn.execute(
                "UPDATE note_reviews SET state = 'accepted', accepted_revision = ?,"
                " accept_request_id = ?, accept_result_json = ?, accepted_at = ?"
                " WHERE id = ? AND state = 'ready'",
                (
                    result.note_revision,
                    request_id,
                    json.dumps(result.to_json()),
                    stamp(self.clock.now()),
                    review_id,
                ),
            )
        return result

    def dispute(
        self, ctx: OwnerContext, review_id: str, mark_id: str, reason: str, request_id: str
    ) -> ReviewMark:
        reason = clean_text(reason, "The reason", 4_000)

        def mutation(conn: sqlite3.Connection) -> dict:
            review = self._row(conn, ctx, review_id)
            mark = conn.execute(
                "SELECT id FROM review_marks WHERE id = ? AND review_id = ?",
                (mark_id, review_id),
            ).fetchone()
            if mark is None:
                raise not_found("mark")
            dispute_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO disputes (id, owner_id, target_kind, target_id, reason, created_at)"
                " VALUES (?, ?, 'review_mark', ?, ?, ?)",
                (dispute_id, ctx.owner_id, mark_id, reason, stamp(self.clock.now())),
            )
            link(
                conn, ctx, ("dispute", dispute_id), ("review_mark", mark_id), "disputes", self.clock
            )
            if review["attempt_id"]:
                link(
                    conn,
                    ctx,
                    ("dispute", dispute_id),
                    ("attempt", review["attempt_id"]),
                    "evidence_for",
                    self.clock,
                )
            return {"id": dispute_id}

        payload = {"review_id": review_id, "mark_id": mark_id, "reason": reason}
        with self.db.write() as conn:
            apply_once(conn, ctx, request_id, "review.dispute", payload, mutation, self.clock)
        return next(m for m in self.get(ctx, review_id).marks if m.id == mark_id)

    @staticmethod
    def _row(conn: sqlite3.Connection, ctx: OwnerContext, review_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM note_reviews WHERE id = ? AND owner_id = ?", (review_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("review")
        return row


# The note_review job.


async def _run(job: Job, runtime: JobRuntime) -> dict:
    reviewer = _reviewer or _demo_reviewer
    draft = await reviewer(runtime, dict(job.payload))
    with runtime.service.db.read() as conn:
        cleaned = clean_draft(conn, job.ctx, job.payload, draft)
    return {"review_id": job.id, "created_at": stamp(runtime.service.clock.now()), **cleaned}


def _publish(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        ctx, request = job.ctx, job.payload
        clock = FrozenClock(datetime.fromisoformat(result["created_at"]))
        text, review_id = request["text"], job.id
        conn.execute(
            "INSERT INTO note_reviews (id, owner_id, workspace_id, note_id, note_revision,"
            " format, rubric, summary, polished, against_json, state, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?)",
            (
                review_id,
                ctx.owner_id,
                request["workspace_id"],
                request["note_id"],
                request["note_revision"],
                request["format"],
                result["rubric"],
                result["summary"],
                result["polished"],
                json.dumps(request["against"]),
                result["created_at"],
            ),
        )
        for position, mark in enumerate(result["marks"]):
            conn.execute(
                "INSERT INTO review_marks (id, owner_id, review_id, position, kind, start_at,"
                " end_at, quote, message, suggestion, source_ref_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    review_id,
                    position,
                    mark["kind"],
                    mark["start"],
                    mark["end"],
                    text[mark["start"] : mark["end"]],
                    mark["message"],
                    mark["suggestion"],
                    json.dumps(mark["source_ref"]) if mark["source_ref"] else None,
                ),
            )
        link(conn, ctx, ("note_review", review_id), ("my_note", request["note_id"]), "about", clock)
        gaps = [m for m in result["marks"] if m["kind"] in {"mistake", "missed"}]
        if not gaps:
            return
        # Mistakes and missed points are evidence: a rubric_reviewed attempt with feedback.
        note_ref = {
            "kind": "my_note",
            "id": request["note_id"],
            "revision": request["note_revision"],
        }
        attempt_id = insert_attempt(
            conn,
            ctx,
            clock,
            request["workspace_id"],
            job.study_session_id,
            AttemptInput(
                None,
                f"Write a note: {request['title']}",
                text[:MAX_ANSWER],
                0,
                [note_ref, *request["against"]][: refs.MAX_REFS],
            ),
            "rubric_reviewed",
        )
        feedback = result["summary"] or " ".join(m["message"] for m in gaps)
        insert_feedback(conn, ctx, clock, attempt_id, feedback[:4_000], result["rubric"], "model")
        conn.execute("UPDATE note_reviews SET attempt_id = ? WHERE id = ?", (attempt_id, review_id))
        missed = [m for m in gaps if m["kind"] == "missed"]
        if missed:
            items = [
                {"question": m["message"][:500], "answer_hint": (m["suggestion"] or "")[:500]}
                for m in missed
            ]
            insert_proposals(
                conn,
                ctx,
                clock,
                request["workspace_id"],
                items,
                {"kind": "note_review", "id": review_id},
            )

    return publish


def _note_revision(job: Job):
    def read(conn: sqlite3.Connection) -> str | None:
        row = conn.execute(
            "SELECT current_revision_id FROM library_nodes WHERE id = ? AND owner_id = ?",
            (job.payload["note_id"], job.owner_id),
        ).fetchone()
        return row["current_revision_id"] if row else None

    return read


def _review_exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM note_reviews WHERE id = ? AND owner_id = ?", (ref["id"], ctx.owner_id)
        ).fetchone()
        is not None
    )


register(NOTE_REVIEW, Handler(run=_run, publish=_publish, revision_of=_note_revision))
refs.register("note_review", _review_exists)
