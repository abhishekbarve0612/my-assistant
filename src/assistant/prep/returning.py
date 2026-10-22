"""Session preparation on return (V3 task F3).

Opening a workspace after a break shows, in a few lines, where he left off, what he parked,
what is due, and anything prepared in the background. It only reads records that already
exist; nothing here calls a model.
"""

from __future__ import annotations

from datetime import datetime

from assistant.continuity.scope import require_workspace
from assistant.continuity.service import ContinuityService
from assistant.core.clock import Clock
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.focus.service import FocusService
from assistant.learning.recall import RecallService
from assistant.prep.service import Preparation

# A break long enough to be worth a summary.
AWAY_HOURS = 12
SHOWN = 3


class ReturnBrief:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        continuity: ContinuityService,
        focus: FocusService,
        recall: RecallService,
        preparation: Preparation,
    ) -> None:
        self.db = db
        self.clock = clock
        self.continuity = continuity
        self.focus = focus
        self.recall = recall
        self.preparation = preparation

    def __call__(self, ctx: OwnerContext, workspace_id: str) -> dict | None:
        """The brief, or None when he hasn't been away long (or has never worked here)."""
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
            last = conn.execute(
                "SELECT MAX(created_at) FROM turns WHERE owner_id = ? AND workspace_id = ?",
                (ctx.owner_id, workspace_id),
            ).fetchone()[0]
            upcoming = conn.execute(
                "SELECT id, title, due_at, planned_on FROM actions WHERE owner_id = ?"
                " AND workspace_id = ? AND state IN ('accepted', 'in_progress') AND personal = 0"
                " ORDER BY COALESCE(due_at, planned_on, created_at), rowid LIMIT ?",
                (ctx.owner_id, workspace_id, SHOWN),
            ).fetchall()
        if last is None:
            return None
        away = self.clock.now() - datetime.fromisoformat(last.replace("Z", "+00:00"))
        hours = away.total_seconds() / 3600
        if hours < AWAY_HOURS:
            return None
        bookmark = self.continuity.resume(ctx, workspace_id)
        parked = [t for t in self.focus.tangents(ctx, workspace_id) if t["state"] == "parked"]
        due = self.recall.due(ctx, workspace_id)
        return {
            "workspace_id": workspace_id,
            "away_days": int(hours // 24),
            "last_active_at": last,
            "next_step": bookmark.next_step if bookmark else None,
            "intentions": bookmark.intentions if bookmark else [],
            "parked": [{"id": t["id"], "text": t["text"]} for t in parked[:SHOWN]],
            "parked_count": len(parked),
            "recall_due": len(due),
            "upcoming": [
                {"id": a["id"], "title": a["title"], "due_at": a["due_at"]} for a in upcoming
            ],
            "prepared": self.preparation.ready(ctx, workspace_id)[:SHOWN],
        }
