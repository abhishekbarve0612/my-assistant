"""Bookmarks, session-boundary work, and the continuity inputs for a context pack.

A bookmark is a workspace's short re-entry note: what was resolved, the current difficulty,
the references in play (with the revision used), and the next step. The owner saves it
with the expected revision; every save is a new revision.

Bookmarks are written explicitly or at a session boundary, never per message. Foreground
work notes which workspaces it touched (`note_use`). When the study session closes,
explicitly or after 30 idle minutes, `sweep` queues exactly one `write_bookmark` job per
workspace used. That job asks the registered bookmark writer (`set_bookmark_writer`, the
bookmark policy) when there is one; without one, or when it declines (demo mode, budget),
it writes a deterministic fallback from the open actions, open repair work, due recall
items, and the last references. A bookmark the owner saved during that session is kept.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field, replace

from assistant.continuity import followups, recall, recaps, refs
from assistant.continuity.memory import read_settings
from assistant.continuity.profile import ProfileService, profile_json
from assistant.continuity.scope import (
    clean_text,
    is_personal_workspace,
    owner_today,
    require_workspace,
)
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.retrieval import embeddings
from assistant.usage.service import StudySessions

WRITE_BOOKMARK = "write_bookmark"
MEMORY_PASS = "memory.pass"  # continuity/consolidation registers the handler
NO_BOOKMARK = "none"  # the input revision of a job queued before any bookmark existed
MAX_RESOLVED = 10
FALLBACK_REFS = 8
EVIDENCE_LIMIT = 5
REFLECTION_LIMIT = 3
ROLES = {"study", "tutor", "coach", "mentor", "interviewer", "thinking_partner", "dsa_tutor"}


@dataclass(frozen=True)
class Bookmark:
    resolved: list[str]
    difficulty: str | None
    next_step: str
    refs: list[dict]
    revision: str
    origin: str = "owner"
    created_at: str = ""
    workspace_id: str = ""
    study_session_id: str | None = None
    # What the session's threads were for, and whether he met it (V3 task D1).
    intentions: list[dict] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class _Fallback:
    next_step: str
    refs: list[dict] = field(default_factory=list)


def _bookmark(row: sqlite3.Row, annotated: list[dict] | None = None) -> Bookmark:
    return Bookmark(
        resolved=json.loads(row["resolved_json"]),
        difficulty=row["difficulty"],
        next_step=row["next_step"],
        refs=annotated if annotated is not None else json.loads(row["refs_json"]),
        revision=row["revision"],
        origin=row["origin"],
        created_at=row["created_at"],
        workspace_id=row["workspace_id"],
        study_session_id=row["study_session_id"],
    )


def _latest(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str):
    return conn.execute(
        "SELECT * FROM bookmarks WHERE owner_id = ? AND workspace_id = ? ORDER BY seq DESC LIMIT 1",
        (ctx.owner_id, workspace_id),
    ).fetchone()


# The session's own conversation, as the bookmark writer reads it: the latest messages, each
# trimmed, so a long session still fits a light model's prompt.
CONVERSATION_MESSAGES = 30
CONVERSATION_CHARS = 600


def _conversation(
    conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, study_session_id: str
) -> list[dict]:
    rows = conn.execute(
        "SELECT m.role, m.text FROM messages m JOIN turns t ON t.id = m.turn_id"
        " WHERE t.owner_id = ? AND t.workspace_id = ? AND t.study_session_id = ?"
        " AND NOT EXISTS (SELECT 1 FROM threads th WHERE th.id=t.thread_id AND th.simulation=1)"
        " ORDER BY m.created_at DESC, m.rowid DESC LIMIT ?",
        (ctx.owner_id, workspace_id, study_session_id, CONVERSATION_MESSAGES),
    ).fetchall()
    out = []
    for row in reversed(rows):
        text = " ".join(row["text"].split())
        if len(text) > CONVERSATION_CHARS:
            text = text[: CONVERSATION_CHARS - 3] + "..."
        out.append({"role": row["role"], "text": text})
    return out


def _insert(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    workspace_id: str,
    fields: dict,
    *,
    revision: str,
    parent: str | None,
    origin: str,
    created_at: str,
    study_session_id: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO bookmarks (owner_id, workspace_id, revision, parent_revision,"
        " resolved_json, difficulty, next_step, refs_json, origin, study_session_id,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ctx.owner_id,
            workspace_id,
            revision,
            parent,
            json.dumps(fields["resolved"]),
            fields["difficulty"],
            fields["next_step"],
            json.dumps(fields["refs"]),
            origin,
            study_session_id,
            created_at,
        ),
    )


class ContinuityService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        sessions: StudySessions | None = None,
        jobs: JobService | None = None,
        profiles: ProfileService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.sessions = sessions or StudySessions(db, clock)
        self.jobs = jobs or JobService(db, clock)
        self.profiles = profiles or ProfileService(db, clock)
        # (ctx, workspace_id, study_session_id) -> the session's intentions; set by the app.
        self.intentions = None

    # Bookmarks

    def save(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        bookmark: Bookmark,
        expected_revision: str | None,
        request_id: str,
        *,
        origin: str = "owner",
    ) -> Bookmark:
        if origin not in {"owner", "assistant"}:
            raise DomainError("invalid", f"Unknown bookmark origin: {origin}.")
        if not isinstance(bookmark.resolved, list) or len(bookmark.resolved) > MAX_RESOLVED:
            raise DomainError("invalid", f"List at most {MAX_RESOLVED} resolved points.")
        fields = {
            "resolved": [clean_text(p, "A resolved point", 300) for p in bookmark.resolved],
            "difficulty": (
                clean_text(bookmark.difficulty, "The difficulty", 300, required=False) or None
                if bookmark.difficulty is not None
                else None
            ),
            "next_step": clean_text(bookmark.next_step, "The next step", 500),
            "refs": refs.clean(bookmark.refs),
        }
        payload = {
            **fields,
            "workspace_id": workspace_id,
            "expected_revision": expected_revision,
            "origin": origin,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            require_workspace(conn, ctx, workspace_id)
            current = _latest(conn, ctx, workspace_id)
            current_revision = current["revision"] if current else None
            if current_revision != expected_revision:
                raise DomainError(
                    "stale_revision",
                    "This bookmark changed since you opened it.",
                    details={"current_revision": current_revision},
                )
            revision = uuid.uuid4().hex
            _insert(
                conn,
                ctx,
                workspace_id,
                fields,
                revision=revision,
                parent=current_revision,
                origin=origin,
                created_at=stamp(self.clock.now()),
            )
            return _bookmark(_latest(conn, ctx, workspace_id)).to_json()

        with self.db.write() as conn:
            saved = apply_once(
                conn, ctx, request_id, "bookmark.save", payload, mutation, self.clock
            )
        return Bookmark(**saved)

    def resume(self, ctx: OwnerContext, workspace_id: str) -> Bookmark | None:
        """The current bookmark, each reference marked available, unavailable or unverified."""
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            row = _latest(conn, ctx, workspace_id)
            if row is None:
                return None
            found = _bookmark(row, refs.annotate(conn, ctx, json.loads(row["refs_json"])))
        if self.intentions is not None:
            found = replace(
                found, intentions=self.intentions(ctx, workspace_id, found.study_session_id)
            )
        return found

    # Session boundaries

    def note_use(self, ctx: OwnerContext, workspace_id: str) -> str:
        """Record foreground work in a workspace; returns the current study session."""
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
        session_id = self.sessions.current(ctx)
        with self.db.write() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO study_session_workspaces (owner_id, study_session_id,"
                " workspace_id, first_used_at) VALUES (?, ?, ?, ?)",
                (ctx.owner_id, session_id, workspace_id, stamp(self.clock.now())),
            )
        self.sweep(ctx)  # the previous session may just have closed for idleness
        return session_id

    def close_session(self, ctx: OwnerContext) -> list[str]:
        self.sessions.close(ctx)
        return self.sweep(ctx)

    def sweep(self, ctx: OwnerContext) -> list[str]:
        """Queue one write_bookmark job and one memory pass per workspace used in each closed
        session."""
        self.sessions.peek(ctx)  # applies the 30-minute idle close
        with self.db.read() as conn:
            pending = conn.execute(
                "SELECT u.study_session_id, u.workspace_id FROM study_session_workspaces u"
                " JOIN study_sessions s ON s.id = u.study_session_id"
                " WHERE u.owner_id = ? AND u.swept_at IS NULL AND s.closed_at IS NOT NULL"
                " ORDER BY u.first_used_at, u.workspace_id",
                (ctx.owner_id,),
            ).fetchall()
            revisions = {}
            for row in pending:
                latest = _latest(conn, ctx, row["workspace_id"])
                revisions[row["workspace_id"]] = latest["revision"] if latest else NO_BOOKMARK
        queued = []
        for row in pending:
            session_id, workspace_id = row["study_session_id"], row["workspace_id"]
            try:
                # The request ID makes this exactly one job per session and workspace.
                job = self.jobs.enqueue(
                    ctx,
                    workspace_id,
                    WRITE_BOOKMARK,
                    {"study_session_id": session_id, "workspace_id": workspace_id},
                    f"{WRITE_BOOKMARK}:{session_id}:{workspace_id}",
                    revisions[workspace_id],
                    study_session_id=session_id,
                )
                job_id = job.id
                queued.append(job_id)
                # The session memory pass (memory research R2), once per session and workspace.
                self.jobs.enqueue(
                    ctx,
                    workspace_id,
                    MEMORY_PASS,
                    {"study_session_id": session_id, "workspace_id": workspace_id},
                    f"memory_pass:{session_id}:{workspace_id}",
                    study_session_id=session_id,
                )
            except DomainError as exc:
                if exc.code != "not_found":
                    raise
                job_id = None  # the workspace was archived meanwhile
            with self.db.write() as conn:
                if job_id is not None:
                    recaps.build(conn, ctx, self.clock, session_id, workspace_id)
                conn.execute(
                    "UPDATE study_session_workspaces SET bookmark_job_id = ?, swept_at = ?"
                    " WHERE study_session_id = ? AND workspace_id = ? AND owner_id = ?",
                    (job_id, stamp(self.clock.now()), session_id, workspace_id, ctx.owner_id),
                )
        return queued

    def sweep_all(self) -> None:
        """At startup: sessions that closed while the app was not running."""
        with self.db.read() as conn:
            owners = [row["id"] for row in conn.execute("SELECT id FROM owners")]
        for owner_id in owners:
            self.sweep(OwnerContext(owner_id=owner_id, auth_session_id="system:sweep"))

    def fallback(self, ctx: OwnerContext, workspace_id: str, study_session_id: str) -> dict:
        """The deterministic bookmark for a closed session (no model call)."""
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            previous = _latest(conn, ctx, workspace_id)
            session = conn.execute(
                "SELECT started_at FROM study_sessions WHERE id = ? AND owner_id = ?",
                (study_session_id, ctx.owner_id),
            ).fetchone()
            if (
                previous is not None
                and previous["origin"] not in AUTOMATIC
                and session is not None
                and previous["created_at"] >= session["started_at"]
            ):
                return {"skipped": "bookmark_saved_this_session"}
            plan = self._fallback_plan(conn, ctx, workspace_id, study_session_id)
            prior = json.loads(previous["refs_json"]) if previous else []
            attempts = [
                {"id": row["id"], "prompt": row["prompt"], "answer": row["answer"]}
                for row in conn.execute(
                    "SELECT id, prompt, answer FROM attempts WHERE owner_id = ?"
                    " AND workspace_id = ? AND study_session_id = ? ORDER BY created_at, rowid",
                    (ctx.owner_id, workspace_id, study_session_id),
                )
            ]
            actions = refs.open_actions(conn, ctx, workspace_id)
            conversation = _conversation(conn, ctx, workspace_id, study_session_id)
        merged: list[dict] = []
        for ref in plan.refs + prior:
            key = (ref["kind"], ref["id"], ref.get("revision"))
            if key not in {(r["kind"], r["id"], r.get("revision")) for r in merged}:
                merged.append(ref)
        return {
            "revision": uuid.uuid4().hex,
            "created_at": stamp(self.clock.now()),
            "bookmark": {
                "resolved": json.loads(previous["resolved_json"]) if previous else [],
                "difficulty": previous["difficulty"] if previous else None,
                "next_step": plan.next_step,
                "refs": merged[:FALLBACK_REFS],
            },
            # What a bookmark writer sees; the job drops it before storing a result.
            "inputs": {
                "previous": _bookmark(previous).to_json() if previous else None,
                "conversation": conversation,
                "attempts": attempts,
                "open_actions": actions,
                "refs": merged[:FALLBACK_REFS],
            },
        }

    def _fallback_plan(
        self, conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str, session_id: str
    ) -> _Fallback:
        last_refs: list[dict] = []
        for row in conn.execute(
            "SELECT source_refs_json FROM attempts WHERE owner_id = ? AND workspace_id = ?"
            " AND study_session_id = ? ORDER BY created_at DESC, rowid DESC",
            (ctx.owner_id, workspace_id, session_id),
        ):
            last_refs.extend(json.loads(row["source_refs_json"]))
        actions = refs.open_actions(conn, ctx, workspace_id)
        if actions:
            first = actions[0]
            action_ref = {"kind": "action", "id": str(first["id"])}
            return _Fallback(f"Continue: {first['title']}", last_refs + [action_ref])
        repair = conn.execute(
            "SELECT id, title FROM repair_proposals WHERE owner_id = ? AND workspace_id = ?"
            " AND state IN ('suggested', 'accepted')"
            " ORDER BY state = 'accepted' DESC, created_at DESC LIMIT 1",
            (ctx.owner_id, workspace_id),
        ).fetchone()
        if repair is not None:
            return _Fallback(
                f"Try the repair exercise: {repair['title']}",
                last_refs + [{"kind": "repair", "id": repair["id"]}],
            )
        due = conn.execute(
            "SELECT COUNT(*) FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
            " AND state = 'active' AND due_on <= ?",
            (ctx.owner_id, workspace_id, owner_today(conn, ctx, self.clock).isoformat()),
        ).fetchone()[0]
        if due:
            noun = "question" if due == 1 else "questions"
            return _Fallback(f"Review {due} recall {noun}.", last_refs)
        last = conn.execute(
            "SELECT prompt FROM attempts WHERE owner_id = ? AND workspace_id = ?"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (ctx.owner_id, workspace_id),
        ).fetchone()
        if last is None:
            # No attempts: what he last asked about in this session is the thread to pick up.
            last = conn.execute(
                "SELECT m.text AS prompt FROM messages m JOIN turns t ON t.id = m.turn_id"
                " WHERE t.owner_id = ? AND t.workspace_id = ? AND t.study_session_id = ?"
                " AND NOT EXISTS (SELECT 1 FROM threads th"
                " WHERE th.id=t.thread_id AND th.simulation=1)"
                " AND m.role = 'user' ORDER BY m.created_at DESC, m.rowid DESC LIMIT 1",
                (ctx.owner_id, workspace_id, session_id),
            ).fetchone()
        if last is not None:
            prompt = " ".join(last["prompt"].split())
            short = prompt if len(prompt) <= 80 else prompt[:77] + "..."
            return _Fallback(f"Pick up where you left off: {short}", last_refs)
        return _Fallback(
            "Pick a topic from this workspace's notes or goals to start on.", last_refs
        )

    # Context

    def context_inputs(self, ctx: OwnerContext, workspace_id: str | None, role: str) -> dict:
        """What continuity contributes to a context pack. Reads only; queues nothing.

        Personal records are left out of tutor and coach contexts unless the owner allows
        them. Forgotten memory is gone, and corrected memory appears only as corrected.
        """
        if role not in ROLES:
            raise DomainError("invalid", f"Unknown role: {role}.")
        profile = profile_json(self.profiles.get(ctx))
        bookmark = self.resume(ctx, workspace_id) if workspace_id else None
        with self.db.read() as conn:
            if workspace_id is not None:
                require_workspace(conn, ctx, workspace_id)
            settings = read_settings(conn, ctx)
            # The mentor sees personal records in the personal space (or with no workspace),
            # never inside a learning workspace unless the owner allowed it.
            mentor_space = role == "mentor" and (
                workspace_id is None or is_personal_workspace(conn, ctx, workspace_id)
            )
            personal = mentor_space or settings["personal_in_learning"]
            memory = []
            today = owner_today(conn, ctx, self.clock)
            if settings["memory_enabled"]:
                # The sketch (continuity/recall.py): the memories that matter most, in a stable
                # order that changes only when it is refreshed.
                memory = recall.sketch(
                    conn, ctx, workspace_id, bool(personal), today, self.clock
                )
            evidence, recall_due = [], 0
            if workspace_id is not None:
                evidence = [
                    dict(row)
                    for row in conn.execute(
                        "SELECT a.id, a.prompt, a.evidence_type, a.hints_used, a.created_at,"
                        " (SELECT text FROM attempt_feedback f WHERE f.attempt_id = a.id"
                        "  ORDER BY f.created_at DESC, f.rowid DESC LIMIT 1) AS feedback"
                        " FROM attempts a WHERE a.owner_id = ? AND a.workspace_id = ?"
                        " ORDER BY a.created_at DESC, a.rowid DESC LIMIT ?",
                        (ctx.owner_id, workspace_id, EVIDENCE_LIMIT),
                    )
                ]
                recall_due = conn.execute(
                    "SELECT COUNT(*) FROM recall_items WHERE owner_id = ? AND workspace_id = ?"
                    " AND state = 'active' AND due_on <= ?",
                    (ctx.owner_id, workspace_id, owner_today(conn, ctx, self.clock).isoformat()),
                ).fetchone()[0]
            reflections = []
            if personal:
                reflections = [
                    dict(row)
                    for row in conn.execute(
                        "SELECT id, summary, next_step, created_at FROM reflections"
                        " WHERE owner_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                        (ctx.owner_id, REFLECTION_LIMIT),
                    )
                ]
            follow_ups = []
            if settings["memory_enabled"] and role not in ("interviewer", "dsa_tutor"):
                follow_ups = followups.due(conn, ctx, today, workspace_id, bool(personal))
        inputs = {
            "profile": profile,
            "bookmark": bookmark.to_json() if bookmark else None,
            "memory": memory,
            "today": today.isoformat(),
            "follow_ups": follow_ups,
            "evidence": evidence,
            "recall_due": recall_due,
            "includes_personal": bool(personal),
        }
        if personal:
            inputs["reflections"] = reflections
        return inputs

    def recall_inputs(
        self,
        ctx: OwnerContext,
        workspace_id: str | None,
        role: str,
        message: str,
        *,
        exclude: set[str],
        personal: bool,
    ) -> list[dict]:
        """Memories outside the sketch that this message matches (no model call)."""
        with self.db.read() as conn:
            if not read_settings(conn, ctx)["memory_enabled"]:
                return []
            today = owner_today(conn, ctx, self.clock)
            return recall.recall(
                conn, ctx, workspace_id, personal, today, message, clock=self.clock,
                exclude=exclude, embedder=embeddings.current(),
            )  # fmt: skip

    def refresh_sketch(self, ctx: OwnerContext) -> list[str]:
        with self.db.write() as conn:
            today = owner_today(conn, ctx, self.clock)
            return recall.refresh_sketch(conn, ctx, self.clock, today)


# The write_bookmark job: the registered writer, else the deterministic fallback.

# Origins of bookmarks written at a session boundary rather than by the owner.
AUTOMATIC = {"fallback", "model"}
BookmarkWriter = Callable[[JobRuntime, Job, dict], Awaitable[dict | None]]
_writer: BookmarkWriter | None = None


def set_bookmark_writer(writer: BookmarkWriter | None) -> None:
    """`await writer(runtime, job, inputs)` returns {resolved, difficulty, next_step}, or None
    to keep the fallback (no live model, budget refused). What to remember is the session
    memory pass's job (continuity/consolidation.py), not the bookmark's."""
    global _writer
    _writer = writer


def get_bookmark_writer() -> BookmarkWriter | None:
    return _writer


def _written(value: dict) -> dict:
    try:
        resolved = [clean_text(item, "A resolved item", 300) for item in value["resolved"]][:5]
        difficulty = value.get("difficulty") or None
        if difficulty is not None:
            difficulty = clean_text(difficulty, "The difficulty", 300)
        next_step = clean_text(value["next_step"], "The next step", 500)
    except (KeyError, TypeError) as exc:
        raise DomainError("invalid", "The bookmark writer returned an unexpected shape.") from exc
    return {"resolved": resolved, "difficulty": difficulty, "next_step": next_step}


async def _run_write_bookmark(job: Job, runtime: JobRuntime) -> dict:
    service = ContinuityService(runtime.service.db, runtime.service.clock, jobs=runtime.service)
    result = service.fallback(job.ctx, job.workspace_id, job.payload["study_session_id"])
    inputs = result.pop("inputs", None)
    if "bookmark" not in result or _writer is None:
        return result
    written = await _writer(runtime, job, inputs)
    if written is None:
        return result
    if runtime.service.get(job.ctx, job.id).state != "running":
        return {"skipped": "memory_changed"}
    try:
        result["bookmark"] = {**result["bookmark"], **_written(written)}
    except DomainError:
        return result  # an unusable answer keeps the fallback
    result["origin"] = "model"
    return result


def _publish_write_bookmark(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if "bookmark" not in result:
            return
        parent = None if job.input_revision == NO_BOOKMARK else job.input_revision
        _insert(
            conn,
            job.ctx,
            job.workspace_id,
            result["bookmark"],
            revision=result["revision"],
            parent=parent,
            origin=result.get("origin", "fallback"),
            created_at=result["created_at"],
            study_session_id=job.payload["study_session_id"],
        )

    return publish


def _bookmark_revision(job: Job):
    def revision(conn: sqlite3.Connection) -> str:
        latest = _latest(conn, job.ctx, job.workspace_id)
        return latest["revision"] if latest else NO_BOOKMARK

    return revision


register(
    WRITE_BOOKMARK,
    Handler(
        run=_run_write_bookmark,
        publish=_publish_write_bookmark,
        revision_of=_bookmark_revision,
    ),
)
