"""Conservative evidence about recorded work, separate from owner-selected topic status."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService, evidence_for, insert_attempt


@dataclass(frozen=True)
class SubmissionContext:
    topic_id: str | None = None
    activity_run_id: str | None = None
    assistance: str = "unknown"
    assessment: str = "self_report"
    task_family: str = ""
    variant_id: str = ""
    reviewed: bool = False
    source_refs: list[dict] = field(default_factory=list)


def validate_scope(conn, ctx, workspace_id, topic_id=None, thread_id=None):
    require_workspace(conn, ctx, workspace_id)
    if (
        topic_id
        and not conn.execute(
            "SELECT 1 FROM map_nodes n JOIN learning_maps m ON m.id = n.map_id"
            " WHERE n.id = ? AND n.owner_id = ? AND m.workspace_id = ?",
            (topic_id, ctx.owner_id, workspace_id),
        ).fetchone()
    ):
        raise not_found("topic")
    if (
        thread_id
        and not conn.execute(
            "SELECT 1 FROM threads WHERE id = ? AND owner_id = ? AND workspace_id = ?",
            (thread_id, ctx.owner_id, workspace_id),
        ).fetchone()
    ):
        raise not_found("thread")


def validate_refs(conn, ctx, workspace_id, material):
    material = refs.clean(material)
    tables = {
        "source": "sources",
        "attempt": "attempts",
        "note": "library_nodes",
        "study_guide": "library_nodes",
        "my_note": "library_nodes",
    }
    for ref in material:
        table = tables.get(ref["kind"])
        if (
            table is None
            or not conn.execute(
                f"SELECT 1 FROM {table} WHERE id = ? AND owner_id = ? AND workspace_id = ?",
                (ref["id"], ctx.owner_id, workspace_id),
            ).fetchone()
        ):
            raise DomainError("invalid", "A learning reference is unavailable in this workspace.")
    return material


class LearningEvidence:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def record_submission(self, ctx, workspace_id, attempt, context, request_id):
        payload = {
            "workspace_id": workspace_id,
            "attempt": asdict(attempt),
            "context": asdict(context),
        }

        def mutation(conn):
            return {"id": self.insert(conn, ctx, workspace_id, attempt, context)}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "learning.submission", payload, mutation, self.clock
            )
        if made.get("deleted"):
            raise not_found("attempt")
        return LearningService(self.db, self.clock).result(ctx, made["id"])

    def insert(self, conn, ctx, workspace_id, attempt, context):
        validate_scope(conn, ctx, workspace_id, context.topic_id)
        material = validate_refs(conn, ctx, workspace_id, context.source_refs)
        if context.assistance not in {"unknown", "worked_example", "guided", "independent"}:
            raise DomainError("invalid", "Unknown assistance level.")
        if context.assessment not in {"self_report", "model_rubric", "deterministic"}:
            raise DomainError("invalid", "Unknown assessment type.")
        if context.activity_run_id:
            row = conn.execute(
                "SELECT * FROM learning_activity_runs WHERE id = ? AND owner_id = ?"
                " AND workspace_id = ?",
                (context.activity_run_id, ctx.owner_id, workspace_id),
            ).fetchone()
            if row is None or row["topic_id"] != context.topic_id:
                raise not_found("activity")
        answer = clean_text(attempt.answer, "The answer", 4000)
        prompt = clean_text(attempt.prompt, "The prompt", 4000)
        submitted = AttemptInput(attempt.action_id, prompt, answer, attempt.hints_used, material)
        attempt_id = insert_attempt(
            conn, ctx, self.clock, workspace_id, None, submitted, evidence_for(answer)
        )
        assistance = context.assistance if context.activity_run_id else "unknown"
        conn.execute(
            "INSERT INTO attempt_contexts (attempt_id, owner_id, workspace_id, topic_id,"
            " activity_run_id, assistance, assessment, task_family, variant_id, reviewed,"
            " source_refs_json, submitted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                attempt_id,
                ctx.owner_id,
                workspace_id,
                context.topic_id,
                context.activity_run_id,
                assistance,
                context.assessment,
                context.task_family,
                context.variant_id,
                int(context.reviewed),
                json.dumps(material),
                stamp(self.clock.now()),
            ),
        )
        return attempt_id

    def summary(self, ctx, topic_id):
        with self.db.read() as conn:
            node = conn.execute(
                "SELECT m.workspace_id FROM map_nodes n JOIN learning_maps m ON m.id = n.map_id"
                " WHERE n.id = ? AND n.owner_id = ?",
                (topic_id, ctx.owner_id),
            ).fetchone()
            if node is None:
                raise not_found("topic")
            rows = conn.execute(
                "SELECT c.*, f.origin, EXISTS(SELECT 1 FROM disputes d"
                " WHERE d.owner_id = c.owner_id"
                " AND d.target_kind = 'attempt_feedback' AND d.target_id = c.feedback_id) disputed"
                " FROM attempt_contexts c LEFT JOIN attempt_feedback f ON f.id = c.feedback_id"
                " WHERE c.owner_id = ? AND c.topic_id = ? ORDER BY c.submitted_at, c.rowid",
                (ctx.owner_id, topic_id),
            ).fetchall()
            legacy = conn.execute(
                "SELECT COUNT(*) FROM learn_checks WHERE owner_id = ? AND node_id = ?"
                " AND attempt_id IS NULL",
                (ctx.owner_id, topic_id),
            ).fetchone()[0]
        result = dict.fromkeys(
            [
                "with_help",
                "independent_in_session",
                "different_task",
                "delayed",
                "unknown",
                "disputed",
            ],
            0,
        )
        result["attempt_ids"] = []
        result["unknown"] = legacy
        variants, first = set(), None
        for row in rows:
            result["attempt_ids"].append(row["attempt_id"])
            if row["disputed"]:
                result["disputed"] += 1
                continue
            if row["outcome"] != "right" or row["origin"] not in {"model", "rule"}:
                result["unknown"] += 1
                continue
            assisted = row["assistance"] in {"guided", "worked_example"}
            independent = row["assistance"] == "independent"
            if not assisted and not independent:
                result["unknown"] += 1
                continue
            result[
                "with_help" if assisted else "independent_in_session" if independent else "unknown"
            ] += 1
            at = datetime.fromisoformat(row["submitted_at"])
            if first is not None and at - first >= timedelta(hours=24):
                result["delayed"] += 1
            first = at if first is None else first
            identity = (row["task_family"], row["variant_id"])
            if independent and row["reviewed"] and row["task_family"]:
                if variants and identity not in variants:
                    result["different_task"] += 1
                variants.add(identity)
        return result
