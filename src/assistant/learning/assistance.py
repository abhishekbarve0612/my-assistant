"""No-call suggestions for the next amount of help, always optional."""

from assistant.learning.evidence import LearningEvidence


class AssistancePlanner:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def suggest(self, ctx, topic_id):
        summary = LearningEvidence(self.db, self.clock).summary(ctx, topic_id)
        result = {
            "level": "choice",
            "reason": "Choose an explanation or a small attempt.",
            "attempt_ids": summary["attempt_ids"],
            "optional": True,
            "reviewed_variant": None,
            "evidence": summary,
        }
        with self.db.read() as conn:
            latest = conn.execute(
                "SELECT c.* FROM attempt_contexts c JOIN attempt_feedback f ON f.id=c.feedback_id"
                " WHERE c.owner_id = ? AND c.topic_id = ? AND f.origin IN ('model','rule')"
                " AND NOT EXISTS (SELECT 1 FROM disputes d WHERE d.owner_id=c.owner_id"
                " AND d.target_kind='attempt_feedback' AND d.target_id=c.feedback_id)"
                " ORDER BY c.submitted_at DESC, c.rowid DESC LIMIT 1",
                (ctx.owner_id, topic_id),
            ).fetchone()
        if latest is None:
            return result
        if latest["outcome"] in {"wrong", "partly"}:
            result.update(level="guided", reason="Try a smaller step or check a prerequisite.")
        elif latest["outcome"] == "right" and latest["assistance"] == "independent":
            result.update(
                level="revisit", reason="You answered independently in this session; revisit later."
            )
        elif latest["outcome"] == "right" and latest["assistance"] in {"guided", "worked_example"}:
            from assistant.learning.activities import fingerprint
            from assistant.learning.activity_catalog import catalog, fixture
            from assistant.learning.activity_models import parse_spec

            # Offer only an unexposed authored sibling of the same reviewed skill.
            with self.db.read() as conn:
                for item in catalog():
                    spec = parse_spec(fixture(item["id"]))
                    if (
                        spec.task_family != latest["task_family"]
                        or spec.variant_id == latest["variant_id"]
                    ):
                        continue
                    seen = conn.execute(
                        "SELECT 1 FROM learning_task_exposures WHERE owner_id = ? AND"
                        " ((task_family = ? AND variant_id = ?) OR fingerprint = ?)",
                        (ctx.owner_id, spec.task_family, spec.variant_id, fingerprint(spec)),
                    ).fetchone()
                    if not seen:
                        result.update(
                            level="independent",
                            reviewed_variant=item,
                            reason="Try a different reviewed task without hints, if you want.",
                        )
                        break
            if result["reviewed_variant"] is None:
                result.update(
                    level="choice",
                    reason=(
                        "That answer used help. No fresh reviewed task is available yet; choose "
                        "an explanation or self-review."
                    ),
                )
        return result
