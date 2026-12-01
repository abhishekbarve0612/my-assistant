"""Read minimal learning signals from an explicitly linked learning workspace."""

from datetime import datetime, timedelta

from assistant.coaching.daily import DailyPlanner
from assistant.core.contracts import DomainError


def workspace_context(db, clock, ctx, workspace_id: str, day: str) -> dict:
    cutoff = clock.now() - timedelta(days=14)
    with db.read() as conn:
        workspace = conn.execute(
            """SELECT id FROM workspaces WHERE owner_id = ? AND id = ?
               AND archived_at IS NULL AND personal = 0""",
            (ctx.owner_id, workspace_id),
        ).fetchone()
        if workspace is None:
            return {}
        recent = conn.execute(
            """SELECT created_at, evidence_type FROM attempts
               WHERE owner_id = ? AND workspace_id = ? AND julianday(created_at) >= julianday(?)
               ORDER BY created_at DESC LIMIT 80""",
            (ctx.owner_id, workspace_id, cutoff.isoformat()),
        ).fetchall()
    result = {
        "practice_days": len(
            {
                datetime.fromisoformat(row["created_at"]).date()
                for row in recent
                if row["evidence_type"] != "self_report"
            }
        )
    }
    if recent:
        result["last_practiced"] = next(
            (item["created_at"] for item in recent if item["evidence_type"] != "self_report"),
            "",
        )
    try:
        plan = DailyPlanner(db, clock).get(ctx, workspace_id, day)
    except DomainError as exc:
        if exc.code != "not_found":
            raise
    else:
        result["plan_revision"] = plan.revision
        result["remaining_minutes"] = max(
            0,
            plan.available_minutes - sum(item["minutes"] for item in plan.items),
        )
    return result
