"""A small, bounded repair conversation, never a diagnosis of the learner."""

import uuid
from typing import Literal

from pydantic import Field, ValidationError

from assistant.continuity.scope import not_found
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.learning.activity_models import Strict
from assistant.learning.evidence import validate_scope

INTERVENTIONS = {"clarify", "prerequisite_check", "new_example", "diagram", "smaller_step", "pause"}
ALTERNATIVES = {"prerequisite_check", "smaller_step", "pause"}
PROMPTS = {
    "clarify": "Which word or step stopped making sense?",
    "prerequisite_check": "Let's check one prerequisite before continuing.",
    "new_example": "Let's try one smaller example with a different setting.",
    "diagram": "Let's represent the relationship with labels and connections.",
    "smaller_step": "What is the smallest useful part we can try right now?",
    "pause": "The stopping point is saved. You can return when you choose.",
}


class StuckInput(Strict):
    thread_id: str
    topic_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)
    reason: (
        Literal[
            "unclear_term",
            "missing_prerequisite",
            "cannot_apply",
            "too_large",
            "hard_to_start",
            "unknown",
        ]
        | None
    ) = None


class StuckService:
    def __init__(self, db, clock, visual_enabled=False):
        self.db, self.clock, self.visual_enabled = db, clock, visual_enabled

    def start(self, ctx, input, request_id):
        try:
            body = StuckInput.model_validate(input)
        except ValidationError as exc:
            raise DomainError(
                "invalid", "Give a thread, a short difficulty, and an optional reason."
            ) from exc

        def mutation(conn):
            thread = conn.execute(
                "SELECT * FROM threads WHERE id = ? AND owner_id = ?",
                (body.thread_id, ctx.owner_id),
            ).fetchone()
            if thread is None or thread["role"] not in {"study", "tutor", "coach"}:
                raise not_found("study thread")
            session = conn.execute(
                "SELECT * FROM learn_sessions WHERE thread_id = ? AND state = 'active'",
                (body.thread_id,),
            ).fetchone()
            topic_id = body.topic_id or (session["node_id"] if session else None)
            validate_scope(conn, ctx, thread["workspace_id"], topic_id, body.thread_id)
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO stuck_episodes (id, owner_id, workspace_id, thread_id, topic_id,"
                " message, reason, reason_confirmed, return_step, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id,
                    ctx.owner_id,
                    thread["workspace_id"],
                    body.thread_id,
                    topic_id,
                    body.message.strip(),
                    body.reason or "unknown",
                    int(body.reason is not None),
                    session["step"] if session else None,
                    now,
                    now,
                ),
            )
            return self._view(self._row(conn, ctx, new_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "stuck.start", body.model_dump(), mutation, self.clock
            )

    def get(self, ctx, episode_id):
        with self.db.read() as conn:
            return self._view(self._row(conn, ctx, episode_id))

    def choose(self, ctx, episode_id, intervention, expected_revision, request_id):
        if intervention not in INTERVENTIONS:
            raise DomainError("invalid", "Choose an offered way to help.")
        if intervention == "diagram" and not self.visual_enabled:
            raise DomainError("not_found", "Drawing is not enabled; try a different example.")
        return self._change(ctx, episode_id, "choose", intervention, expected_revision, request_id)

    def finish(self, ctx, episode_id, outcome, expected_revision, request_id):
        if outcome not in {"helped", "not_yet", "paused", "dismissed"}:
            raise DomainError("invalid", "Choose helped, not yet, pause or dismiss.")
        return self._change(ctx, episode_id, "outcome", outcome, expected_revision, request_id)

    def _change(self, ctx, episode_id, action, value, expected_revision, request_id):
        payload = {
            "id": episode_id,
            "action": action,
            "value": value,
            "revision": expected_revision,
        }

        def mutation(conn):
            row = self._row(conn, ctx, episode_id)
            if row["revision"] != expected_revision:
                raise DomainError("stale_revision", "This help session changed; reload it.")
            if row["state"] != "active":
                raise DomainError("conflict", "This help session is paused or finished.")
            if action == "choose":
                if row["intervention"]:
                    raise DomainError(
                        "conflict", "Tell me whether the current approach helped first."
                    )
                if row["failed_interventions"] >= 2 and value not in ALTERNATIVES:
                    raise DomainError("conflict", "Try a prerequisite, smaller step or pause.")
                conn.execute(
                    "UPDATE stuck_episodes SET intervention = ?, state = ? WHERE id = ?",
                    (value, "paused" if value == "pause" else "active", episode_id),
                )
            else:
                if not row["intervention"] and value not in {"paused", "dismissed"}:
                    raise DomainError(
                        "conflict", "Choose an approach before reporting its outcome."
                    )
                state = (
                    "active" if value == "not_yet" else "paused" if value == "paused" else "ended"
                )
                conn.execute(
                    "UPDATE stuck_episodes SET outcome = ?, state = ?, intervention = NULL,"
                    " failed_interventions = failed_interventions + ? WHERE id = ?",
                    (value, state, int(value == "not_yet"), episode_id),
                )
            revision, now = row["revision"] + 1, stamp(self.clock.now())
            conn.execute(
                "UPDATE stuck_episodes SET revision = ?, updated_at = ? WHERE id = ?",
                (revision, now, episode_id),
            )
            conn.execute(
                "INSERT INTO stuck_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    row["workspace_id"],
                    episode_id,
                    revision,
                    action,
                    value,
                    now,
                ),
            )
            return self._view(self._row(conn, ctx, episode_id))

        with self.db.write() as conn:
            return apply_once(conn, ctx, request_id, "stuck.change", payload, mutation, self.clock)

    @staticmethod
    def _row(conn, ctx, episode_id):
        row = conn.execute(
            "SELECT * FROM stuck_episodes WHERE id = ? AND owner_id = ?", (episode_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise not_found("help session")
        return row

    def _view(self, row):
        result = dict(row)
        result.pop("owner_id")
        alternatives = row["failed_interventions"] >= 2
        offered = ALTERNATIVES if alternatives else INTERVENTIONS
        result.update(
            needs_alternative=alternatives,
            interventions=sorted(v for v in offered if v != "diagram" or self.visual_enabled),
            prompt=PROMPTS.get(row["intervention"], "Choose one small way to work through this."),
        )
        return result
