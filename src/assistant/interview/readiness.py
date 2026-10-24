"""Interview readiness (V2 task B11): what the owner's practice scores say, and no more.

Readiness is read straight from `interview_scores`, per kind and per topic: how many sessions
were scored, when the latest was, and the median score per rubric dimension. Disputed scores
are left out. A confidence label says how much the numbers can carry: fewer than three
sessions is "not enough evidence", and evidence older than 30 days is "old". Nothing here
predicts an interview result; the wording describes past answers only.

Gaps from recent reviews come back as suggestions, each naming material in the owner's
library to review and the question to retry. A suggestion is never stored as work; only the
owner's accept turns it into an action.
"""

from __future__ import annotations

import sqlite3
import statistics
from datetime import datetime

from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.continuity.scope import not_found
from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.interview.feedback import PRACTICE_EXTRA, RUBRIC
from assistant.interview.sessions import TITLES
from assistant.retrieval.service import RetrievalService

MIN_SESSIONS = 3
OLD_DAYS = 30
# A review whose lowest score is at or under this becomes a suggestion.
WEAK = 2
MAX_SUGGESTIONS = 3
MATERIAL_SHOWN = 2
NOTE = (
    "These are practice scores from your own sessions, with disputed ones left out. They"
    " describe how your answers went, not how a real interview would go."
)


class InterviewReadiness:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        coaching: CoachingService,
        retrieval: RetrievalService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.coaching = coaching
        self.retrieval = retrieval

    def overview(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT s.* FROM interview_scores s WHERE s.owner_id = ? AND NOT EXISTS ("
                " SELECT 1 FROM disputes d WHERE d.owner_id = s.owner_id"
                " AND d.target_kind = 'interview_score' AND d.target_id = s.id)"
                " ORDER BY s.created_at, s.rowid",
                (ctx.owner_id,),
            ).fetchall()
            weak = _weak_reviews(conn, ctx)
        now = self.clock.now()
        items = []
        for kind in RUBRIC:
            mine = [r for r in rows if r["kind"] == kind]
            if not mine:
                continue
            topics = sorted({r["topic"] or "" for r in mine})
            items.append(
                {
                    "kind": kind,
                    "title": TITLES[kind],
                    **_summary(mine, _dims(kind), now),
                    "topics": [
                        {
                            "topic": t,
                            **_summary(
                                [r for r in mine if (r["topic"] or "") == t], _dims(kind), now
                            ),
                        }
                        for t in topics
                    ],  # fmt: skip
                }
            )
        return {
            "items": items,
            "suggestions": [self._suggestion(ctx, row) for row in weak],
            "note": NOTE,
        }

    def accept(
        self, ctx: OwnerContext, review_id: str, goal_id: str | None, request_id: str
    ) -> dict:
        """The owner takes a suggestion on: it becomes their own accepted action."""
        with self.db.read() as conn:
            row = _review(conn, ctx, review_id)
        if not (row["gap"] or "").strip():
            raise DomainError("invalid", "That review has no gap to work on.")
        suggestion = self._suggestion(ctx, row)
        draft = ActionDraft(
            kind="commitment" if goal_id else "todo",
            goal_id=goal_id,
            title=suggestion["title"],
            reason=suggestion["reason"],
            minutes=30,
            finish_condition="Review the material, then answer the question again in practice.",
            smaller_version="Read the material once.",
            origin_message_id=None,
            smaller_minutes=10,
            refs=[{"kind": m["kind"], "id": m["source_id"]} for m in suggestion["material"]],
        )
        return self.coaching.create(ctx, row["workspace_id"], draft, request_id)

    def _suggestion(self, ctx: OwnerContext, row: sqlite3.Row) -> dict:
        gap = (row["gap"] or "").strip()
        material = []
        if self.retrieval is not None and gap:
            try:
                hits = self.retrieval.search(ctx, row["workspace_id"], gap, MATERIAL_SHOWN)
            except DomainError:
                hits = []
            material = [
                {
                    "kind": hit.kind,
                    "source_id": hit.source_id,
                    "location_id": hit.location_id,
                    "title": hit.title,
                    "heading": hit.heading,
                }
                for hit in hits
            ]
        return {
            "review_id": row["id"],
            "session_id": row["session_id"],
            "workspace_id": row["workspace_id"],
            "kind": row["kind"],
            "retry_question_id": row["question_id"],
            "question_text": row["question_text"] or "",
            "title": f"Work on: {gap}"[:200],
            "reason": f"From your {TITLES[row['kind']]} practice on: {row['question_text'] or ''}"[
                :1_000
            ],
            "lowest_score": row["lowest"],
            "material": material,
        }


def _dims(kind: str) -> tuple[str, ...]:
    # Reasoning is scored only in DSA practice interviews; a summary shows only dimensions
    # that have scores, so other DSA interviews are unaffected.
    return RUBRIC[kind] + (PRACTICE_EXTRA if kind == "dsa" else ())


def _summary(rows: list[sqlite3.Row], dimensions: tuple[str, ...], now: datetime) -> dict:
    sessions = {r["session_id"] for r in rows}
    latest = max(r["created_at"] for r in rows)
    days = (now - datetime.fromisoformat(latest)).days
    if len(sessions) < MIN_SESSIONS:
        label = "not_enough_evidence"
        text = f"Not enough evidence yet: {len(sessions)} of {MIN_SESSIONS} scored sessions."
    elif days > OLD_DAYS:
        label, text = "old", f"Old evidence: the latest scored session was {days} days ago."
    else:
        label = "recent"
        text = f"From {len(sessions)} scored sessions; the latest was {_ago(days)}."
    return {
        "sessions": len(sessions),
        "latest_at": latest,
        "confidence": {"label": label, "text": text},
        "dimensions": [
            {
                "dimension": d,
                "label": d.replace("_", " ").capitalize(),
                "median": statistics.median(scores),
                "count": len(scores),
            }
            for d in dimensions
            if (scores := [r["score"] for r in rows if r["dimension"] == d])
        ],
    }


def _ago(days: int) -> str:
    return "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"


_REVIEW = (
    "SELECT r.id, r.session_id, r.question_id, r.gap, r.updated_at, s.workspace_id, s.kind,"
    " v.text AS question_text,"
    " (SELECT MIN(score) FROM interview_scores sc WHERE sc.review_id = r.id AND NOT EXISTS ("
    "  SELECT 1 FROM disputes d WHERE d.owner_id = sc.owner_id"
    "  AND d.target_kind = 'interview_score' AND d.target_id = sc.id)) AS lowest"
    " FROM interview_reviews r JOIN interview_sessions s ON s.id = r.session_id"
    " LEFT JOIN interview_questions q ON q.id = r.question_id"
    " LEFT JOIN interview_question_versions v"
    " ON v.question_id = q.id AND v.version = q.current_version"
)


def _weak_reviews(conn: sqlite3.Connection, ctx: OwnerContext) -> list[sqlite3.Row]:
    """The latest ready review of each question, when it was weak and named a gap."""
    rows = conn.execute(
        _REVIEW + " WHERE r.owner_id = ? AND r.state = 'ready'"
        " ORDER BY r.updated_at DESC, r.rowid DESC",
        (ctx.owner_id,),
    ).fetchall()
    latest: dict[str, sqlite3.Row] = {}
    for row in rows:
        latest.setdefault(row["question_id"], row)
    weak = [
        r
        for r in latest.values()
        if r["lowest"] is not None and r["lowest"] <= WEAK and (r["gap"] or "").strip()
    ]
    weak.sort(key=lambda r: r["lowest"])  # stable: the most recent first within a score
    return weak[:MAX_SUGGESTIONS]


def _review(conn: sqlite3.Connection, ctx: OwnerContext, review_id: str) -> sqlite3.Row:
    row = conn.execute(
        _REVIEW + " WHERE r.id = ? AND r.owner_id = ?", (review_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("review")
    return row
