"""Interview readiness (V2 task B11): what the owner's practice scores say, and no more.

Readiness is read straight from `interview_scores`, per kind and per topic: how many sessions
were scored, when the latest was, and the median score per rubric dimension. Disputed scores
are left out. A confidence label says how much the numbers can carry: fewer than three
sessions is "not enough evidence", and evidence older than 30 days is "old". Nothing here
predicts an interview result; the wording describes past answers only.

Gaps from recent reviews come back as suggestions, each naming material in the owner's
library to review and the question to retry. A suggestion is never stored as work; only the
owner's accept turns it into an action.

Judge calibration (whole-app plan R8): the owner can score a few of the judge's own scores
himself, blind (`to_check` shows the question, his words and the anchors, not the judge's
score). `calibration` compares the two: how many agree exactly and within one point, and
whether the judge leans high or low. The judge counts as calibrated only once at least
CALIBRATE_MIN checks agree within one point at least 80% of the time; until then readiness
says its numbers are unchecked.
"""

from __future__ import annotations

import sqlite3
import statistics
from datetime import datetime

from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.continuity.scope import not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.interview.feedback import ANCHORS, PRACTICE_EXTRA, RUBRIC
from assistant.interview.sessions import TITLES
from assistant.retrieval.service import RetrievalService

MIN_SESSIONS = 3
OLD_DAYS = 30
# A review whose lowest score is at or under this becomes a suggestion.
WEAK = 2
MAX_SUGGESTIONS = 3
CALIBRATE_MIN = 10
CALIBRATE_AGREE = 0.8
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
            "calibration": self.calibration(ctx),
        }

    # Judge calibration

    def to_check(self, ctx: OwnerContext, limit: int = 10) -> list[dict]:
        """Judge scores he hasn't scored himself yet, newest first, without the judge's score."""
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT s.id, s.kind, s.dimension, s.quote, s.quote_from, s.created_at,"
                " v.text AS question FROM interview_scores s"
                " LEFT JOIN interview_questions q ON q.id = s.question_id"
                " LEFT JOIN interview_question_versions v"
                " ON v.question_id = q.id AND v.version = q.current_version"
                " WHERE s.owner_id = ? AND NOT EXISTS (SELECT 1 FROM interview_score_checks c"
                " WHERE c.score_id = s.id) ORDER BY s.created_at DESC, s.rowid DESC LIMIT ?",
                (ctx.owner_id, max(1, min(limit, 50))),
            ).fetchall()
        return [
            {
                "score_id": r["id"],
                "kind": r["kind"],
                "dimension": r["dimension"],
                "question": r["question"] or "",
                "your_words": r["quote"] if r["quote_from"] == "answer" else "",
                "anchors": dict(
                    zip(
                        ("1", "2", "3", "4"),
                        ("missing or wrong", *ANCHORS[r["dimension"]]),
                        strict=True,
                    )
                ),
            }
            for r in rows
        ]

    def check(self, ctx: OwnerContext, score_id: str, score: int, request_id: str) -> dict:
        """Record the owner's own score for one of the judge's scores."""
        if not 1 <= score <= 4:
            raise DomainError("invalid", "A score is from 1 to 4.")

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT score FROM interview_scores WHERE id = ? AND owner_id = ?",
                (score_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("interview score")
            conn.execute(
                "INSERT INTO interview_score_checks (score_id, owner_id, owner_score, created_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT (score_id) DO UPDATE SET"
                " owner_score = excluded.owner_score, created_at = excluded.created_at",
                (score_id, ctx.owner_id, score, stamp(self.clock.now())),
            )
            return {"score_id": score_id, "yours": score, "judge": row["score"]}

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "interview.score.check",
                {"score_id": score_id, "score": score}, mutation, self.clock,
            )  # fmt: skip

    def calibration(self, ctx: OwnerContext) -> dict:
        """How the judge's scores compare with his own, where he has scored them too."""
        with self.db.read() as conn:
            pairs = conn.execute(
                "SELECT s.score AS judge, c.owner_score AS yours FROM interview_score_checks c"
                " JOIN interview_scores s ON s.id = c.score_id WHERE c.owner_id = ?",
                (ctx.owner_id,),
            ).fetchall()
        n = len(pairs)
        exact = sum(1 for p in pairs if p["judge"] == p["yours"])
        within = sum(1 for p in pairs if abs(p["judge"] - p["yours"]) <= 1)
        lean = round(sum(p["judge"] - p["yours"] for p in pairs) / n, 2) if n else 0.0
        calibrated = n >= CALIBRATE_MIN and within / n >= CALIBRATE_AGREE
        if n < CALIBRATE_MIN:
            text = (
                f"The judge's scores are unchecked: you've scored {n} of {CALIBRATE_MIN}"
                " yourself so far."
            )
        elif calibrated:
            text = f"The judge agreed with you within a point on {within} of {n} scores."
        else:
            text = (
                f"The judge agreed with you within a point on only {within} of {n} scores, so"
                " treat its numbers with care."
            )
        if n and abs(lean) >= 0.5:
            text += f" It scores {'higher' if lean > 0 else 'lower'} than you on average."
        return {
            "checked": n,
            "exact": exact,
            "within_one": within,
            "lean": lean,
            "calibrated": calibrated,
            "text": text,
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
