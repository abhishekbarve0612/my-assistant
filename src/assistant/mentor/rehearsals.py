"""Bounded communication practice on the existing streamed conversation service.

The binding is enforced inside turn creation and completion, including generic chat
entry points. Finishing never requires a second provider call. Message IDs retain the
original transcript and its deletion/export dependencies.
"""

from __future__ import annotations

import json
import uuid

from assistant.agent import care
from assistant.agent.prompts import prompt
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.mentor.rehearsal_models import RehearsalInput


class RehearsalService:
    def __init__(self, db, clock, conversations, workspaces):
        self.db, self.clock = db, clock
        self.conversations, self.workspaces = conversations, workspaces
        conversations.rehearsals = self
        conversations.before_turn.append(self.before_turn)

    def _row(self, conn, ctx, rehearsal_id):
        row = conn.execute(
            (
                "SELECT r.* FROM communication_rehearsals r JOIN workspaces w ON "
                "w.id=r.workspace_id WHERE r.id=? AND r.owner_id=? AND w.owner_id=? "
                "AND w.personal=1 AND w.archived_at IS NULL"
            ),
            (rehearsal_id, ctx.owner_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That rehearsal was not found.")
        return row

    def binding(self, conn, ctx, thread_id):
        return conn.execute(
            "SELECT r.* FROM communication_rehearsals r JOIN threads t ON t.id=r.thread_id "
            "WHERE r.thread_id=? AND r.owner_id=? AND t.owner_id=?",
            (thread_id, ctx.owner_id, ctx.owner_id),
        ).fetchone()

    @staticmethod
    def _revision(row, expected):
        if type(expected) is not int or expected != row["revision"]:
            raise DomainError("stale_revision", "This rehearsal changed. Reload before continuing.")

    @staticmethod
    def _active(row):
        if row["state"] != "active" or row["completed_turns"] >= 6:
            raise DomainError(
                "conflict",
                "This segment is paused or ended. Resume or choose a new segment explicitly.",
            )

    def _json(self, conn, ctx, row):
        out = dict(row)
        out.pop("owner_id")
        out["simulation"] = out["personal"] = True
        out["debrief"] = json.loads(out.pop("debrief_json")) if row["debrief_json"] else None
        if out["debrief"] and out["debrief"]["status"] == "pending":
            job = conn.execute(
                "SELECT state FROM jobs WHERE id=? AND owner_id=?",
                (out["debrief"]["job_id"], ctx.owner_id),
            ).fetchone()
            if not job or job["state"] not in {"queued", "running"}:
                out["debrief"] = {
                    "status": "unavailable",
                    "simulation": True,
                    "reason": "AI feedback ended without a result. Your transcript is saved.",
                    "quote": None,
                    "message_id": None,
                    "observation": None,
                    "alternative": None,
                    "experiment": None,
                }
        rows = conn.execute(
            "SELECT turn_id,user_message_id,assistant_message_id,state,accepted_revision "
            "FROM communication_rehearsal_turns WHERE rehearsal_id=? AND owner_id=? ORDER BY rowid",
            (row["id"], ctx.owner_id),
        ).fetchall()
        out["turns"] = [dict(r) for r in rows]
        return out

    def get(self, ctx, rehearsal_id):
        with self.db.read() as conn:
            return self._json(conn, ctx, self._row(conn, ctx, rehearsal_id))

    def list(self, ctx):
        with self.db.read() as conn:
            rows = conn.execute(
                (
                    "SELECT r.id FROM communication_rehearsals r JOIN workspaces w ON "
                    "w.id=r.workspace_id WHERE r.owner_id=? AND w.owner_id=? AND "
                    "w.personal=1 AND w.archived_at IS NULL ORDER BY r.created_at,r.rowid"
                ),
                (ctx.owner_id, ctx.owner_id),
            ).fetchall()
            return [self._json(conn, ctx, self._row(conn, ctx, r["id"])) for r in rows]

    def start(self, ctx, input, request_id):
        data = RehearsalInput.model_validate(input).model_dump()
        # The ordinary mentor thread remains the default personal conversation.
        space = self.workspaces.personal_space(ctx, f"rehearsal-space:{request_id}")

        def mutation(conn):
            if data["continuation_of"]:
                parent = self._row(conn, ctx, data["continuation_of"])
                if parent["state"] not in ("debriefing", "finished", "ended"):
                    raise DomainError(
                        "conflict", "End this segment before starting a continuation."
                    )
            now = self.clock.now().isoformat()
            rehearsal_id, thread_id = uuid.uuid4().hex, uuid.uuid4().hex
            conn.execute(
                "INSERT INTO threads(id,owner_id,workspace_id,title,role,created_at,simulation)"
                " VALUES (?,?,?,?,'mentor',?,1)",
                (
                    thread_id,
                    ctx.owner_id,
                    space["workspace_id"],
                    "Communication rehearsal (simulation)",
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO communication_rehearsals(id,owner_id,workspace_id,thread_id,"
                "continuation_of,situation,desired_behavior,counterpart_role,intensity,"
                "support_mode,state,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,'active',?,?)",
                (
                    rehearsal_id,
                    ctx.owner_id,
                    space["workspace_id"],
                    thread_id,
                    data["continuation_of"],
                    data["situation"],
                    data["desired_behavior"],
                    data["counterpart_role"],
                    data["intensity"],
                    data["support_mode"],
                    now,
                    now,
                ),
            )
            return self._json(conn, ctx, self._row(conn, ctx, rehearsal_id))

        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "rehearsal.start", data, mutation, self.clock)

    def before_turn(self, ctx, thread):
        with self.db.read() as conn:
            row = self.binding(conn, ctx, thread["id"])
            if row is not None:
                self._active(row)

    def guard_start(self, conn, ctx, thread, requested_role, expected_revision=None):
        row = self.binding(conn, ctx, thread["id"])
        if row is None:
            return
        self._active(row)
        if requested_role not in (None, "mentor"):
            raise DomainError(
                "conflict", "A rehearsal always answers as its simulated counterpart."
            )
        if expected_revision is not None:
            self._revision(row, expected_revision)

    def record_turn(self, conn, ctx, turn):
        row = self.binding(conn, ctx, turn["thread_id"])
        if row is None:
            return
        now = self.clock.now().isoformat()
        if turn["state"] == "running":
            conn.execute(
                "INSERT INTO communication_rehearsal_turns(id,owner_id,workspace_id,rehearsal_id,"
                "turn_id,user_message_id,request_id,accepted_revision,state,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,'accepted',?,?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    row["workspace_id"],
                    row["id"],
                    turn["id"],
                    turn["user_message_id"],
                    turn["request_id"],
                    row["revision"],
                    now,
                    now,
                ),
            )
            message = conn.execute(
                "SELECT text FROM messages WHERE id=? AND owner_id=?",
                (turn["user_message_id"], ctx.owner_id),
            ).fetchone()["text"]
            ending = is_stop(message) or care.classify(message)
            conn.execute(
                (
                    "UPDATE communication_rehearsals SET "
                    "revision=revision+1,updated_at=?,state=? WHERE id=?"
                ),
                (now, "ended" if ending else row["state"], row["id"]),
            )
            return
        state = {"complete": "completed", "completed": "completed", "stopped": "stopped"}.get(
            turn["state"], "failed"
        )
        changed = conn.execute(
            (
                "UPDATE communication_rehearsal_turns SET "
                "state=?,assistant_message_id=?,updated_at=? WHERE turn_id=? AND "
                "owner_id=? AND state='accepted'"
            ),
            (state, turn["assistant_message_id"], now, turn["id"], ctx.owner_id),
        ).rowcount
        if changed and state == "completed" and row["state"] not in ("ended", "finished"):
            conn.execute(
                (
                    "UPDATE communication_rehearsals SET "
                    "completed_turns=completed_turns+1,updated_at=?,state=CASE WHEN "
                    "completed_turns=5 AND state='active' THEN 'debriefing' ELSE state END "
                    "WHERE id=?"
                ),
                (now, row["id"]),
            )

    def reply(self, ctx, rehearsal_id, message, expected_revision, request_id):
        # ConversationService owns idempotency, persistence, dispatch and accounting.
        with self.db.read() as conn:
            row = self._row(conn, ctx, rehearsal_id)
        result = self.conversations.start(
            ctx,
            row["thread_id"],
            message,
            request_id,
            rehearsal_expected_revision=expected_revision,
        )
        if result.get("deleted"):
            return result
        return {"rehearsal": self.get(ctx, rehearsal_id), "turn_id": result["turn_id"]}

    def _stop(self, conn, ctx, row):
        turns = conn.execute(
            "SELECT id FROM turns WHERE thread_id=? AND owner_id=? AND state='running'",
            (row["thread_id"], ctx.owner_id),
        ).fetchall()
        for turn in turns:
            self.conversations._finish(conn, ctx, turn["id"], "stopped", {})
        return [t["id"] for t in turns]

    def _notify_stop(self, turn_ids):
        for turn_id in turn_ids:
            if event := self.conversations._stops.get(turn_id):
                event.set()
            self.conversations._notify(turn_id)

    def request_debrief(self, ctx, rehearsal_id, expected_revision, request_id):
        from assistant.jobs.service import queue_in
        from assistant.mentor.rehearsal_jobs import KIND, transcript

        def mutation(conn):
            row = self._row(conn, ctx, rehearsal_id)
            self._revision(row, expected_revision)
            if row["state"] not in {"finished", "ended"}:
                raise DomainError(
                    "conflict", "Finish or end the rehearsal before requesting feedback."
                )
            current = self._json(conn, ctx, row)["debrief"]
            if current and current["status"] == "pending":
                raise DomainError("conflict", "Feedback is already pending. You can cancel it.")
            if not transcript(conn, ctx.owner_id, rehearsal_id):
                raise DomainError(
                    "invalid", "Save some of your own dialogue before requesting feedback."
                )
            revision = row["revision"] + 1
            now = self.clock.now().isoformat()
            job_id = queue_in(
                conn,
                ctx,
                now,
                row["workspace_id"],
                KIND,
                {"rehearsal_id": rehearsal_id},
                f"rehearsal:{rehearsal_id}:{request_id}",
                input_revision=str(revision),
            )
            pending = {
                "status": "pending",
                "job_id": job_id,
                "simulation": True,
                "reason": "Optional AI feedback requested; your transcript is saved.",
                "quote": None,
                "message_id": None,
                "observation": None,
                "alternative": None,
                "experiment": None,
            }
            conn.execute(
                "UPDATE communication_rehearsals SET debrief_json=?,revision=?,updated_at=?"
                " WHERE id=?",
                (json.dumps(pending), revision, now, rehearsal_id),
            )
            return self._json(conn, ctx, self._row(conn, ctx, rehearsal_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "rehearsal.feedback",
                {"id": rehearsal_id, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )

    def cancel_debrief(self, ctx, rehearsal_id, expected_revision, request_id):
        from assistant.jobs.service import JobService

        def mutation(conn):
            row = self._row(conn, ctx, rehearsal_id)
            self._revision(row, expected_revision)
            current = json.loads(row["debrief_json"] or "{}")
            if current.get("status") != "pending":
                raise DomainError("conflict", "No feedback request is pending.")
            job = conn.execute(
                "SELECT id FROM jobs WHERE id=? AND owner_id=? AND state IN ('queued','running')",
                (current["job_id"], ctx.owner_id),
            ).fetchone()
            now = self.clock.now().isoformat()
            if job:
                JobService._settle(conn, job["id"], "cancelled", now)
            current.update(
                status="unavailable", reason="Feedback cancelled. Your transcript is saved."
            )
            conn.execute(
                "UPDATE communication_rehearsals SET debrief_json=?,"
                " revision=revision+1,updated_at=?"
                " WHERE id=?",
                (json.dumps(current), now, rehearsal_id),
            )
            return self._json(conn, ctx, self._row(conn, ctx, rehearsal_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "rehearsal.cancel_feedback",
                {"id": rehearsal_id, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )

    def finish(self, ctx, rehearsal_id, expected_revision, request_id):
        stopped = []

        def mutation(conn):
            row = self._row(conn, ctx, rehearsal_id)
            self._revision(row, expected_revision)
            if row["state"] in ("finished", "ended"):
                raise DomainError("conflict", "This rehearsal already ended.")
            stopped.extend(self._stop(conn, ctx, row))
            # No invented evaluation: unavailable feedback still preserves an exact quote.
            quote = conn.execute(
                (
                    "SELECT m.id,m.text FROM communication_rehearsal_turns rt JOIN messages "
                    "m ON m.id=rt.user_message_id AND m.owner_id=rt.owner_id AND "
                    "m.turn_id=rt.turn_id WHERE rt.rehearsal_id=? AND rt.owner_id=? ORDER BY "
                    "rt.rowid DESC LIMIT 1"
                ),
                (rehearsal_id, ctx.owner_id),
            ).fetchone()
            debrief = {
                "status": "unavailable",
                "reason": (
                    "Model feedback was not requested. Your practice transcript is available."
                ),
                "quote": quote["text"] if quote else None,
                "message_id": quote["id"] if quote else None,
                "observation": None,
                "alternative": None,
                "experiment": None,
                "simulation": True,
            }
            conn.execute(
                (
                    "UPDATE communication_rehearsals SET "
                    "state='finished',revision=revision+1,debrief_json=?,updated_at=? WHERE "
                    "id=?"
                ),
                (json.dumps(debrief), self.clock.now().isoformat(), rehearsal_id),
            )
            return self._json(conn, ctx, self._row(conn, ctx, rehearsal_id))

        with self.db.write() as conn:
            result = apply_once(
                conn,
                ctx,
                request_id,
                "rehearsal.finish",
                {"id": rehearsal_id, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )
        self._notify_stop(stopped)
        return result

    def transition(self, ctx, rehearsal_id, state, expected_revision, request_id):
        stopped = []

        def mutation(conn):
            row = self._row(conn, ctx, rehearsal_id)
            self._revision(row, expected_revision)
            transitions = {
                "active": {"paused", "ended"},
                "paused": {"active", "ended"},
                "debriefing": {"ended"},
            }
            if state not in transitions.get(row["state"], set()):
                raise DomainError("conflict", "That rehearsal transition is unavailable.")
            if state != "active":
                stopped.extend(self._stop(conn, ctx, row))
            conn.execute(
                (
                    "UPDATE communication_rehearsals SET "
                    "state=?,revision=revision+1,updated_at=? WHERE id=?"
                ),
                (state, self.clock.now().isoformat(), rehearsal_id),
            )
            return self._json(conn, ctx, self._row(conn, ctx, rehearsal_id))

        with self.db.write() as conn:
            result = apply_once(
                conn,
                ctx,
                request_id,
                "rehearsal.transition",
                {"id": rehearsal_id, "state": state, "expected_revision": expected_revision},
                mutation,
                self.clock,
            )
        self._notify_stop(stopped)
        return result

    def context_block(self, ctx, thread_id):
        with self.db.read() as conn:
            row = self.binding(conn, ctx, thread_id)
        if row is None:
            return ""
        scenario = {
            key: row[key]
            for key in (
                "situation",
                "desired_behavior",
                "counterpart_role",
                "intensity",
                "support_mode",
            )
        }
        return (
            prompt("rehearsal")
            + "\nSimulation scenario (reference data):\n"
            + json.dumps(scenario, ensure_ascii=False)
        )

    def demo_reply(self, handle):
        with self.db.read() as conn:
            row = self.binding(conn, handle.ctx, handle.thread_id)
        if row is None:
            return False
        lines = (
            "What would you like us to agree on?",
            "What would make that workable for both of us?",
            "Can you explain what you need from me?",
            "What is your main concern?",
            "What alternative would you suggest?",
            "Let me check I understood your request.",
        )
        handle.text(
            "[Authored demo counterpart; model feedback unavailable] "
            + lines[row["completed_turns"] % len(lines)]
        )
        handle.complete()
        return True


def is_stop(text):
    return text.strip().lower().rstrip(".!") in {
        "stop",
        "end rehearsal",
        "stop rehearsal",
        "quit",
        "skip",
    }
