"""Learn mode (whole-app plan R4): a tutor thread that teaches one map topic in fixed steps.

Answer mode, the usual chat, answers what was asked. Learn mode is opened on a topic, from
the map or from today's session, and walks it in order:

    warm_up   a question or two on the prerequisites or what he already knows
    explain   small pieces from the topic's resources, each one said back or applied
    check     one question that needs the idea applied; its outcome is recorded
    wrap      what he got, what is still shaky, and what comes next

The step lives on the server, not in the model's memory of the chat: the `learn_step` tool
finishes the current step and the server picks the next one, so a step can't be skipped or
repeated by a confused turn. A wrong check sends him back to explain, at most twice. Each
check is evidence on the topic (maps/service.node_evidence). Every turn sees the step's
instruction and the learner summary at the end of its context, where the model attends most.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

from assistant.continuity.scope import clean_text, not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database

STEPS = ("warm_up", "explain", "check", "wrap")
OUTCOMES = ("right", "partly", "wrong")
MAX_REEXPLAINS = 2
INSTRUCTIONS = {
    "warm_up": "Ask one or two short questions on the prerequisites the summary names, or on"
    " what he already knows about the topic. Don't teach yet. When you know where he stands,"
    " finish the step.",
    "explain": "Teach the topic in small pieces from its resources (cite source_id and"
    " location_id) or general knowledge (say so). After each piece, ask him to say it back"
    " or use it on a small case. Fix what he gets wrong before the next piece. Finish the"
    " step once the core idea is covered.",
    "check": "Ask one question that needs the idea applied to a new case, not recalled word"
    " for word. Give no hint before he answers. Then finish the step with the question, the"
    " outcome (right, partly or wrong) and a note on what he missed.",
    "wrap": "In three or four lines: what he now has, what is still shaky, and the next topic"
    " on the map. Offer to bookmark the stopping point. Then finish the step.",
}
REEXPLAIN = (
    "The last check was wrong. Explain the part he missed another way (a different example"
    " or picture), shorter than before, then finish the step to check again."
)


class LearnService:
    def __init__(self, db: Database, clock: Clock, maps, workspaces) -> None:
        self.db = db
        self.clock = clock
        self.maps = maps
        self.workspaces = workspaces

    def start(
        self, ctx: OwnerContext, node_id: str, request_id: str, thread_id: str | None = None
    ) -> dict:
        """Open Learn mode on a topic: in the thread given, or in a new tutor thread."""
        request_id = clean_text(request_id, "The request id", 200)
        with self.db.read() as conn:
            done = conn.execute(
                "SELECT * FROM learn_sessions WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
        if done is not None:
            return self._json(done)
        node = self.maps.node(ctx, node_id)
        if thread_id is None:
            thread_id = self.workspaces.create_thread(
                ctx, node["workspace_id"], f"Learn: {node['title']}"[:120], "tutor",
                f"learn:{request_id}",
            )["id"]  # fmt: skip
        now = stamp(self.clock.now())
        new_id = uuid.uuid4().hex
        with self.db.write() as conn:
            thread = conn.execute(
                "SELECT workspace_id, role FROM threads WHERE id = ? AND owner_id = ?",
                (thread_id, ctx.owner_id),
            ).fetchone()
            if thread is None:
                raise not_found("thread")
            if thread["workspace_id"] != node["workspace_id"]:
                raise DomainError("invalid", "That topic's map is in another workspace.")
            if thread["role"] not in ("study", "tutor"):
                raise DomainError("invalid", "Learn mode works in study and tutor threads.")
            conn.execute(
                "UPDATE learn_sessions SET state = 'ended', ended_at = ?, updated_at = ?"
                " WHERE owner_id = ? AND thread_id = ? AND state = 'active'",
                (now, now, ctx.owner_id, thread_id),
            )
            conn.execute(
                "INSERT INTO learn_sessions (id, owner_id, workspace_id, thread_id, node_id, step,"
                " state, request_id, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, 'warm_up', 'active', ?, ?, ?)",
                (new_id, ctx.owner_id, node["workspace_id"], thread_id, node_id, request_id,
                 now, now),
            )  # fmt: skip
            # Opening a new topic is starting to learn it; his other statuses stay.
            conn.execute(
                "UPDATE map_nodes SET status = 'learning', status_at = ?"
                " WHERE id = ? AND owner_id = ? AND status = 'new'",
                (now, node_id, ctx.owner_id),
            )
            row = conn.execute("SELECT * FROM learn_sessions WHERE id = ?", (new_id,)).fetchone()
        return self._json(row)

    def for_thread(self, ctx: OwnerContext, thread_id: str) -> dict | None:
        """The thread's Learn session (active or finished at the wrap), or None in Answer mode."""
        with self.db.read() as conn:
            row = _current(conn, ctx, thread_id)
        return self._json(row) if row is not None else None

    def end(self, ctx: OwnerContext, thread_id: str) -> dict | None:
        """Back to Answer mode. What was recorded stays."""
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            row = _current(conn, ctx, thread_id)
            if row is None:
                return None
            conn.execute(
                "UPDATE learn_sessions SET state = 'ended', ended_at = COALESCE(ended_at, ?),"
                " updated_at = ? WHERE id = ?",
                (now, now, row["id"]),
            )
            row = conn.execute("SELECT * FROM learn_sessions WHERE id = ?", (row["id"],)).fetchone()
        return self._json(row)

    def finish_step(
        self,
        ctx: OwnerContext,
        thread_id: str,
        finished: str,
        note: str = "",
        question: str = "",
        outcome: str | None = None,
        *,
        activity_run_id: str | None = None,
        checkpoint_id: str | None = None,
        expected_revision: int | None = None,
        request_id: str | None = None,
    ) -> dict:
        """Advance one checkpoint; linked checks derive their result from saved assessment."""
        from assistant.core.receipts import apply_once

        note = clean_text(note or "", "The note", 500, required=False)
        now = stamp(self.clock.now())
        payload = dict(
            thread_id=thread_id,
            finished=finished,
            note=note,
            question=question,
            outcome=outcome,
            activity_run_id=activity_run_id,
            checkpoint_id=checkpoint_id,
            expected_revision=expected_revision,
        )

        def mutation(conn):
            row = _current(conn, ctx, thread_id)
            if row is None or row["state"] != "active" or row["step"] == "done":
                raise DomainError("invalid", "This thread has no active Learn checkpoint.")
            step = row["step"]
            if finished != step:
                raise DomainError(
                    "invalid",
                    f"The current step is {step}, not {finished}.",
                    details={"step": step},
                )
            if expected_revision is not None and expected_revision != row["revision"]:
                raise DomainError("stale_revision", "This lesson checkpoint changed.")
            explains, attempt_id = row["explains"], None
            checked_question, checked_outcome = question, outcome
            if step == "check":
                if activity_run_id:
                    if (
                        not request_id
                        or checkpoint_id != row["checkpoint_id"]
                        or expected_revision is None
                    ):
                        raise DomainError("invalid", "Use the current checkpoint and revision.")
                    run = conn.execute(
                        "SELECT * FROM learning_activity_runs WHERE id = ? AND owner_id = ?",
                        (activity_run_id, ctx.owner_id),
                    ).fetchone()
                    if run is None or (
                        run["workspace_id"],
                        run["thread_id"],
                        run["session_id"],
                        run["checkpoint_id"],
                    ) != (row["workspace_id"], thread_id, row["id"], checkpoint_id):
                        raise DomainError(
                            "invalid", "That answer belongs to another lesson checkpoint."
                        )
                    if not run["feedback_id"] or run["outcome"] not in OUTCOMES:
                        raise DomainError("conflict", "Wait for this answer's assessment first.")
                    if conn.execute(
                        "SELECT 1 FROM disputes WHERE owner_id = ? AND"
                        " target_kind = 'attempt_feedback' AND target_id = ?",
                        (ctx.owner_id, run["feedback_id"]),
                    ).fetchone():
                        raise DomainError("conflict", "This assessment is disputed.")
                    attempt_id = run["attempt_id"]
                    if conn.execute(
                        "SELECT 1 FROM learn_checks WHERE attempt_id = ?", (attempt_id,)
                    ).fetchone():
                        raise DomainError("conflict", "This answer already completed a checkpoint.")
                    checked_outcome = run["outcome"]
                    checked_question = json.loads(run["spec_json"])["prompt"][:500]
                checked_question = clean_text(checked_question or "", "The check question", 500)
                if checked_outcome not in OUTCOMES:
                    raise DomainError(
                        "invalid", "Give the check's outcome: right, partly or wrong."
                    )
                conn.execute(
                    (
                        "INSERT INTO learn_checks (id, owner_id, session_id, node_id, "
                        "question, outcome, created_at, attempt_id, checkpoint_id) VALUES "
                        "(?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    ),
                    (
                        uuid.uuid4().hex,
                        ctx.owner_id,
                        row["id"],
                        row["node_id"],
                        checked_question,
                        checked_outcome,
                        now,
                        attempt_id,
                        checkpoint_id if attempt_id else None,
                    ),
                )
                if checked_outcome == "wrong" and explains < MAX_REEXPLAINS:
                    following, explains = "explain", explains + 1
                else:
                    following = "wrap"
            else:
                following = "done" if step == "wrap" else STEPS[STEPS.index(step) + 1]
            notes = json.loads(row["notes_json"])
            if note:
                notes.append({"step": step, "note": note})
            new_checkpoint = uuid.uuid4().hex if following == "check" else None
            conn.execute(
                "UPDATE learn_sessions SET step = ?, explains = ?, notes_json = ?,"
                " ended_at = CASE WHEN ? = 'done' THEN ? ELSE ended_at END, updated_at = ?,"
                " revision = revision + 1, checkpoint_id = ? WHERE id = ?",
                (
                    following,
                    explains,
                    json.dumps(notes),
                    following,
                    now,
                    now,
                    new_checkpoint,
                    row["id"],
                ),
            )
            return self._json(
                conn.execute("SELECT * FROM learn_sessions WHERE id = ?", (row["id"],)).fetchone()
            )

        with self.db.write() as conn:
            if request_id:
                return apply_once(
                    conn, ctx, request_id, "learn.finish_step", payload, mutation, self.clock
                )
            return mutation(conn)

    def context_block(self, ctx: OwnerContext, thread_id: str) -> str:
        """The step and the learner summary, put last in the turn's context."""
        session = self.for_thread(ctx, thread_id)
        if session is None or session["state"] != "active":
            return ""
        try:
            node = self.maps.node(ctx, session["node_id"])
        except DomainError:
            return ""
        lines = [f"## Learn mode: {node['title']}"]
        if session["step"] == "done":
            lines.append(
                "This topic's Learn session is finished. Answer normally; if he wants to go on,"
                " suggest the next topic on the map."
            )
            return "\n".join(lines)
        number = STEPS.index(session["step"]) + 1
        lines.append(
            f"Step {number} of 4: {session['step'].replace('_', ' ')}. Stay on this step and"
            " call learn_step to finish it; the server moves you to the next. If he asks"
            " something off the topic, answer it briefly and come back."
        )
        again = session["step"] == "explain" and session["explains"] > 0
        lines.append(REEXPLAIN if again else INSTRUCTIONS[session["step"]])
        if getattr(self, "companion_enabled", False):
            lines.append(
                f"Saved lesson revision: {session['revision']}; "
                f"checkpoint_id: {session['checkpoint_id'] or 'not at a check yet'}."
            )
            if session["step"] == "check":
                lines.append(
                    "Offer a small activity for this topic if the owner wants it. "
                    "When a bound submitted activity has saved feedback, finish this "
                    "check using its activity_run_id, checkpoint_id and expected_revision. "
                    "An unlinked conversational judgment is unverified evidence."
                )
        lines.append(f"Why it matters: {node['why']}")
        lines.append(node["learner_summary"])
        if node["resources"]:
            lines.append(
                "Resources: "
                + "; ".join(
                    f"{r.get('title', '')} / {r.get('label', '')}"
                    f" (source_id {r['source_id']}, location_id {r['location_id']})"
                    if r["kind"] == "location"
                    else f"{r.get('label') or r.get('url')}"
                    for r in node["resources"][:5]
                )
                + ". Read one with read_source before teaching from it."
            )
        if node.get("notes"):
            lines.append(
                "Notes made for this topic: "
                + "; ".join(f"{n['title']} (note_id {n['id']})" for n in node["notes"][:3])
                + ". Teach in step with them; he may have read them."
            )
        if session["notes"]:
            lines.append(
                "Notes so far: " + "; ".join(f"{n['step']}: {n['note']}" for n in session["notes"])
            )
        return "\n".join(lines)

    def _json(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "thread_id": row["thread_id"],
            "node_id": row["node_id"],
            "step": row["step"],
            "revision": row["revision"],
            "checkpoint_id": row["checkpoint_id"],
            "explains": row["explains"],
            "notes": json.loads(row["notes_json"]),
            "state": row["state"],
            "created_at": row["created_at"],
            "ended_at": row["ended_at"],
        }


def _current(conn: sqlite3.Connection, ctx: OwnerContext, thread_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM learn_sessions WHERE owner_id = ? AND thread_id = ? AND state = 'active'"
        " ORDER BY created_at DESC LIMIT 1",
        (ctx.owner_id, thread_id),
    ).fetchone()
