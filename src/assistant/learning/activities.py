"""Durable activity runs. Reveals, answers and receipts commit together."""

from __future__ import annotations

import hashlib
import json
import uuid

from pydantic import ValidationError

from assistant.continuity.scope import not_found
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.learning.activity_models import ActivityAction, parse_spec
from assistant.learning.evidence import (
    LearningEvidence,
    SubmissionContext,
    validate_refs,
    validate_scope,
)
from assistant.learning.models import AttemptInput
from assistant.learning.service import insert_feedback


def fingerprint(spec):
    content = json.dumps([spec.prompt, spec.solution], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()


def checked_spec(value):
    try:
        return parse_spec(value)
    except (ValidationError, ValueError) as exc:
        raise DomainError("invalid", "That activity description is not valid.") from exc


def record_tutor_output(conn, ctx, thread_id, clock):
    """Conservatively retain possible answer exposure without inspecting prose semantics."""
    for row in conn.execute(
        "SELECT * FROM learning_activity_runs WHERE owner_id=? AND thread_id=?"
        " AND state IN ('ready','active','paused','preparing')",
        (ctx.owner_id, thread_id),
    ).fetchall():
        spec = checked_spec(json.loads(row["spec_json"]))
        ActivityService(None, clock)._expose(conn, ctx, row, spec, "tutor_output")
        conn.execute(
            "INSERT OR IGNORE INTO learning_activity_events"
            " (id,owner_id,workspace_id,run_id,sequence,action,payload_json,created_at)"
            " VALUES (?,?,?,?,0,'tutor_output','{}',?)",
            (uuid.uuid4().hex, ctx.owner_id, row["workspace_id"], row["id"], stamp(clock.now())),
        )


class ActivityService:
    def __init__(self, db, clock, jobs=None):
        self.db, self.clock = db, clock
        self.jobs = jobs
        self.evidence = LearningEvidence(db, clock)

    def request(
        self,
        ctx,
        workspace_id,
        kind,
        request_id,
        *,
        topic_id=None,
        thread_id=None,
        fixture_id=None,
        target_kind=None,
        target_id=None,
    ):
        from assistant.learning.activity_catalog import fixture, relevant

        if fixture_id:
            found = fixture(fixture_id)
            if found is None or found["kind"] != kind:
                raise DomainError("invalid", "Choose an activity of the requested format.")
            with self.db.read() as conn:
                validate_scope(conn, ctx, workspace_id, topic_id, thread_id)
                title = conn.execute(
                    "SELECT title FROM map_nodes WHERE id=?", (topic_id,)
                ).fetchone()
            bound_topic = topic_id if title and relevant(fixture_id, title[0]) else None
            return self.create(
                ctx,
                workspace_id,
                {**found, "topic_id": bound_topic, "thread_id": thread_id},
                request_id,
            )
        topic = "the concept you are studying"
        with self.db.read() as conn:
            validate_scope(conn, ctx, workspace_id, topic_id, thread_id)
            if topic_id:
                topic = conn.execute(
                    "SELECT title FROM map_nodes WHERE id = ?", (topic_id,)
                ).fetchone()[0]
            if target_kind or target_id:
                if target_kind not in {"misconception", "recall_item"} or not target_id:
                    raise DomainError("invalid", "Choose an existing practice target.")
                table = "misconceptions" if target_kind == "misconception" else "recall_items"
                target = conn.execute(
                    f"SELECT * FROM {table} WHERE id = ? AND owner_id = ? AND workspace_id = ?",
                    (target_id, ctx.owner_id, workspace_id),
                ).fetchone()
                if target is None:
                    raise not_found("practice target")
                topic = (
                    target["statement"] if target_kind == "misconception" else target["question"]
                )
        # With no checked task or provider, retain a useful honest self-review path.
        found = {
            "kind": "teach_back",
            "topic_id": topic_id,
            "thread_id": thread_id,
            "prompt": f"Explain {topic} in your own words. Give an example and one uncertainty.",
            "solution": (
                "Compare your explanation with your sources; no checked answer is available."
            ),
            "rubric": "States the idea, gives an example and identifies an uncertainty.",
            "reviewed": False,
        }
        from assistant.agent.jobs import live_model

        generation = self.jobs is not None and live_model("background", "activity") is not None
        run = self.create(
            ctx,
            workspace_id,
            found,
            request_id,
            request_context={
                "requested_kind": kind,
                "target_kind": target_kind,
                "target_id": target_id,
                "generation": generation,
            },
        )
        if run.get("deleted"):
            return run
        if generation:
            from assistant.learning.activity_jobs import queue_generation

            return queue_generation(self, ctx, run, kind, topic)
        return run

    def create(self, ctx, workspace_id, spec, request_id, *, request_context=None):
        spec = checked_spec(spec)
        payload = {"workspace_id": workspace_id, "spec": spec.model_dump()}
        if request_context is not None:
            payload["request_context"] = request_context
        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "activity.create",
                payload,
                lambda current: self.create_in_transaction(current, ctx, workspace_id, spec),
                self.clock,
            )

    def create_in_transaction(self, conn, ctx, workspace_id, spec, *, bind_learn=True):
        """Share the same checked creation path with an atomic mission checkpoint."""
        spec = checked_spec(spec)
        validate_scope(conn, ctx, workspace_id, spec.topic_id, spec.thread_id)
        material = validate_refs(conn, ctx, workspace_id, spec.source_refs)
        new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
        conn.execute(
            "INSERT INTO learning_activity_runs (id, owner_id, workspace_id, topic_id,"
            " thread_id, spec_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id,
                ctx.owner_id,
                workspace_id,
                spec.topic_id,
                spec.thread_id,
                spec.model_dump_json(),
                now,
                now,
            ),
        )
        if bind_learn and spec.thread_id and spec.topic_id:
            session = conn.execute(
                "SELECT * FROM learn_sessions WHERE owner_id = ? AND thread_id = ?"
                " AND state = 'active' AND step = 'check'",
                (ctx.owner_id, spec.thread_id),
            ).fetchone()
            if session is not None:
                if session["node_id"] != spec.topic_id:
                    raise DomainError("invalid", "Use the current lesson's topic for its check.")
                checkpoint = session["checkpoint_id"] or uuid.uuid4().hex
                conn.execute(
                    "UPDATE learn_sessions SET checkpoint_id = ? WHERE id = ?",
                    (checkpoint, session["id"]),
                )
                conn.execute(
                    "UPDATE learning_activity_runs SET session_id = ?, checkpoint_id = ?"
                    " WHERE id = ?",
                    (session["id"], checkpoint, new_id),
                )
        for ref in material:
            link(
                conn,
                ctx,
                ("learning_activity", new_id),
                (ref["kind"], ref["id"]),
                "derived_from",
                self.clock,
            )
        return self._view(conn, ctx, self._row(conn, ctx, new_id))

    def get(self, ctx, run_id):
        with self.db.write() as conn:
            from assistant.learning.activity_jobs import reconcile

            reconcile(conn, ctx, run_id)
            return self._view(conn, ctx, self._row(conn, ctx, run_id))

    def act(self, ctx, run_id, action, expected_revision, request_id):
        try:
            action = ActivityAction.model_validate(action)
        except ValidationError as exc:
            raise DomainError("invalid", "That activity action is not valid.") from exc
        payload = {"id": run_id, "action": action.model_dump(), "revision": expected_revision}

        def mutation(conn):
            from assistant.learning.activity_jobs import reconcile

            reconcile(conn, ctx, run_id)
            row = self._row(conn, ctx, run_id)
            if row["revision"] != expected_revision:
                raise DomainError(
                    "stale_revision",
                    "This activity changed. Reload its saved state.",
                    details={"current_revision": row["revision"]},
                )
            spec = checked_spec(json.loads(row["spec_json"]))
            validate_refs(conn, ctx, row["workspace_id"], spec.source_refs)
            kind = action.type
            if row["state"] == "preparing":
                raise DomainError("conflict", "This activity is still being prepared.")
            if row["state"] == "submitted" or row["state"] == "ended":
                raise DomainError("conflict", "This activity has already ended.")
            if row["state"] == "paused" and kind != "resume":
                raise DomainError("conflict", "Resume this activity before continuing.")
            if kind == "hint":
                if row["hints"] >= len(spec.hints):
                    raise DomainError(
                        "conflict", "There are no more hints. Try or reveal the answer."
                    )
                self._expose(conn, ctx, row, spec, "hint")
                conn.execute(
                    "UPDATE learning_activity_runs SET hints = hints + 1 WHERE id = ?", (run_id,)
                )
            elif kind == "reveal":
                self._expose(conn, ctx, row, spec, "solution")
                conn.execute(
                    "UPDATE learning_activity_runs SET revealed = 1 WHERE id = ?", (run_id,)
                )
            elif kind == "submit":
                self._submit(conn, ctx, row, spec, action.value)
            elif kind in {"pause", "resume"}:
                if kind == "resume" and row["state"] != "paused":
                    raise DomainError("conflict", "This activity is not paused.")
                conn.execute(
                    "UPDATE learning_activity_runs SET state = ? WHERE id = ?",
                    ("paused" if kind == "pause" else "active", run_id),
                )
            new_revision = row["revision"] + 1
            conn.execute(
                "INSERT INTO learning_activity_events (id, owner_id, workspace_id, run_id,"
                " sequence, action, payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    row["workspace_id"],
                    run_id,
                    new_revision,
                    kind,
                    action.model_dump_json(),
                    stamp(self.clock.now()),
                ),
            )
            conn.execute(
                "UPDATE learning_activity_runs SET revision = ?, updated_at = ? WHERE id = ?",
                (new_revision, stamp(self.clock.now()), run_id),
            )
            return self._view(conn, ctx, self._row(conn, ctx, run_id))

        with self.db.write() as conn:
            result = apply_once(
                conn, ctx, request_id, "activity.act", payload, mutation, self.clock
            )
        if (
            self.jobs is not None
            and not result.get("deleted")
            and result["attempt_id"]
            and not result["feedback"]
        ):
            from assistant.agent.jobs import live_model

            if live_model("conversation", "activity_grade") is not None:
                from assistant.learning.activity_jobs import queue_grade

                return queue_grade(self, ctx, result)
        return result

    def _submit(self, conn, ctx, row, spec, value):
        if value is None or len(json.dumps(value, ensure_ascii=False)) > 4002:
            raise DomainError("invalid", "An answer must contain at most 4,000 characters.")
        if spec.kind == "choose" and value not in {c.id for c in spec.choices}:
            raise DomainError("invalid", "Choose one of the offered answers.")
        if spec.kind == "order" and (
            not isinstance(value, list)
            or len(value) != len(spec.items)
            or len(set(value)) != len(value)
            or set(value) != {i.id for i in spec.items}
        ):
            raise DomainError("invalid", "Order every offered item exactly once.")
        if spec.kind == "predict" and (
            not isinstance(value, int | float | bool)
            or isinstance(value, bool) != isinstance(spec.solution, bool)
        ):
            raise DomainError("invalid", "Use the prediction's numeric or boolean answer type.")
        if spec.kind in {"explain", "compare", "teach_back", "spot_mistake"} and (
            not isinstance(value, str) or not value.strip()
        ):
            raise DomainError("invalid", "Explain your answer in words.")
        if spec.kind == "complete_diagram" and (
            not isinstance(value, dict) or set(value) != set(spec.solution)
        ):
            raise DomainError("invalid", "Label every requested diagram node.")
        if conn.execute(
            "SELECT 1 FROM learning_activity_events WHERE run_id=? AND action='tutor_output'",
            (row["id"],),
        ).fetchone():
            self._expose(conn, ctx, row, spec, "tutor_output")
        exposures = conn.execute(
            "SELECT exposure FROM learning_task_exposures WHERE owner_id = ? AND"
            " ((task_family != '' AND variant_id != '' AND task_family = ? AND variant_id = ?)"
            " OR fingerprint = ?)",
            (ctx.owner_id, spec.task_family, spec.variant_id, fingerprint(spec)),
        ).fetchall()
        exposure = {r["exposure"] for r in exposures}
        assistance = (
            "worked_example"
            if row["revealed"] or "solution" in exposure
            else (
                "guided"
                if row["hints"] or exposure - {"tutor_output"}
                else "unknown"
                if "tutor_output" in exposure
                else "independent"
            )
        )
        deterministic = spec.reviewed and spec.kind in {"choose", "order", "predict"}
        context = SubmissionContext(
            topic_id=row["topic_id"],
            activity_run_id=row["id"],
            assistance=assistance,
            assessment="deterministic" if deterministic else "self_report",
            task_family=spec.task_family,
            variant_id=spec.variant_id,
            reviewed=spec.reviewed,
            source_refs=spec.source_refs,
        )
        answer = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        attempt_id = self.evidence.insert(
            conn,
            ctx,
            row["workspace_id"],
            AttemptInput(None, spec.prompt, answer, row["hints"], spec.source_refs),
            context,
        )
        feedback_id, outcome = None, None
        if deterministic:
            outcome = "right" if value == spec.solution else "wrong"
            text = (
                f"{'Correct' if outcome == 'right' else 'Try a different approach'}. {spec.rubric}"
            )
            feedback_id = insert_feedback(
                conn, ctx, self.clock, attempt_id, text, spec.rubric, "rule"
            )
            conn.execute(
                "UPDATE attempts SET evidence_type = 'rubric_reviewed' WHERE id = ?", (attempt_id,)
            )
        conn.execute(
            "UPDATE attempt_contexts SET feedback_id = ?, outcome = ? WHERE attempt_id = ?",
            (feedback_id, outcome, attempt_id),
        )
        conn.execute(
            "UPDATE learning_activity_runs SET state = 'submitted', attempt_id = ?,"
            " feedback_id = ?, outcome = ?, revealed = 1 WHERE id = ?",
            (attempt_id, feedback_id, outcome, row["id"]),
        )
        # Answers become visible after submission. Record that exposure before returning.
        self._expose(conn, ctx, row, spec, "solution")

    def _expose(self, conn, ctx, row, spec, exposure):
        conn.execute(
            (
                "INSERT OR IGNORE INTO learning_task_exposures (id, owner_id, "
                "workspace_id, task_family, variant_id, fingerprint, exposure, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            (
                uuid.uuid4().hex,
                ctx.owner_id,
                row["workspace_id"],
                spec.task_family,
                spec.variant_id,
                fingerprint(spec),
                exposure,
                stamp(self.clock.now()),
            ),
        )

    @staticmethod
    def _row(conn, ctx, run_id):
        row = conn.execute(
            "SELECT * FROM learning_activity_runs WHERE id = ? AND owner_id = ?",
            (run_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("activity")
        return row

    def _view(self, conn, ctx, row):
        spec = checked_spec(json.loads(row["spec_json"]))
        public = spec.model_dump(
            exclude={"solution", "rubric", "hints", "reviewed", "task_family", "variant_id"}
        )
        result = {
            **public,
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "state": row["state"],
            "revision": row["revision"],
            "hints": spec.hints[: row["hints"]],
            "hints_remaining": len(spec.hints) - row["hints"],
            "attempt_id": row["attempt_id"],
            "feedback": None,
            "session_id": row["session_id"],
            "checkpoint_id": row["checkpoint_id"],
        }
        if spec.kind == "predict":
            result["prediction_type"] = "boolean" if isinstance(spec.solution, bool) else "number"
        if row["revealed"]:
            result["revealed_answer"] = spec.solution
        if row["feedback_id"]:
            feedback = conn.execute(
                "SELECT * FROM attempt_feedback WHERE id = ? AND owner_id = ?",
                (row["feedback_id"], ctx.owner_id),
            ).fetchone()
            result["feedback"] = {
                "id": feedback["id"],
                "text": feedback["text"],
                "rubric": feedback["rubric"],
                "outcome": row["outcome"],
                "origin": feedback["origin"],
            }
        if row["attempt_id"] and not row["feedback_id"]:
            result["review_status"] = (
                "pending" if row["review_state"] == "pending" else "self_review"
            )
            result["review_message"] = "Your answer is saved. No model review has been requested."
        if row["problem"]:
            result["problem"] = row["problem"]
        return result
