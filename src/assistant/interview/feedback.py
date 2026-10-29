"""Interview feedback (V2 task B10): a debrief per question, scored on the kind's rubric.

When an interview ends (or, in practice mode, when the owner moves past a question) the
questions answered so far are queued for review. The `interview.feedback` job splits the
thread's transcript per question, by the message each question event was asked after, and
asks the interview_feedback policy for a score from 1 to 4 on each rubric dimension. Every
score must quote the owner's own words (or the question, for something left out), cover
exactly the kind's dimensions, and name only questions we gave; `check_output` rejects the
whole answer otherwise, and nothing from it is stored.

A scored question becomes a rubric_reviewed attempt with its feedback, so it counts as
learning evidence, carries the hints used, and can be disputed. Its scores go to
`interview_scores` for readiness, and a gap worth remembering waits as a recall proposal.
Without a live model, or without an answer, a question is marked as such and nothing is
invented.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime

from assistant.agent.jobs import call_policy
from assistant.agent.policies import squash
from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found
from assistant.core.clock import Clock, FrozenClock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.provenance import link
from assistant.core.receipts import apply_once
from assistant.interview import delivery
from assistant.interview.sessions import TITLES
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.learning.models import AttemptInput
from assistant.learning.recall import insert_proposals
from assistant.learning.service import (
    MAX_ANSWER,
    MAX_FEEDBACK,
    MAX_HINTS,
    MAX_PROMPT,
    insert_attempt,
    insert_feedback,
)

FEEDBACK_JOB = "interview.feedback"
# Rubric dimensions per kind. Every kind also scores communication.
RUBRIC = {
    "dsa": ("approach", "correctness", "complexity", "edge_cases", "communication"),
    "java_spring": ("accuracy", "depth", "practical_use", "communication"),
    "lld": ("entities", "relationships", "extensibility", "oop_principles", "communication"),
    "hld": ("requirements", "components", "scaling", "trade_offs", "communication"),
    "hr": ("star_structure", "specificity", "ownership", "communication"),
    "screening": ("star_structure", "specificity", "ownership", "communication"),
}
# Extra dimensions for a DSA interview run from a practice problem (dsa/): there, reasoning
# is judged apart from the answer, since a right answer can rest on a wrong reason.
PRACTICE_EXTRA = ("reasoning",)
# Score anchors per dimension (whole-app plan R8): what a 2, a 3 and a 4 look like, so a score
# means the same thing from one session to the next. A 1 is always "missing or wrong".
ANCHORS = {
    "approach": ("names an approach that could work but not why", "a working approach with the"
                 " key insight said out loud", "compares it with the brute force and picks it"
                 " for a stated reason"),
    "correctness": ("right idea, but a step or condition is wrong", "correct for the normal"
                    " cases", "correct, and checked against an example or two"),
    "complexity": ("a time or space bound without a reason", "correct time and space with a"
                   " reason", "also says what limits it and whether that fits the constraints"),
    "edge_cases": ("one obvious case", "the empty, single and boundary cases that matter",
                   "finds a case that would break a careless version"),
    "communication": ("hard to follow, or long silences", "clear steps a listener can follow",
                      "structured, checks in, and recovers cleanly from a mistake"),
    "accuracy": ("partly right, with a wrong claim", "right on the facts asked",
                 "right, and precise about versions, defaults or limits"),
    "depth": ("names the idea only", "explains how it works underneath",
              "explains how it works and when it breaks"),
    "practical_use": ("textbook only", "a real example of using it",
                      "a real example with a trade-off or a failure they handled"),
    "entities": ("some objects, with missing or blurry ones", "the main objects with clear"
                 " responsibilities", "clean responsibilities, and says what was left out"),
    "relationships": ("objects listed without links", "correct links and ownership",
                      "links justified by how the objects change"),
    "extensibility": ("adding a case means editing many places", "one obvious extension point",
                      "extension points matched to likely changes, with a reason"),
    "oop_principles": ("terms named without use", "a principle applied where it helps",
                       "applies principles and says where it chose not to"),
    "requirements": ("starts designing without asking", "asks the functional and scale"
                     " questions that matter", "turns them into numbers that drive the design"),
    "components": ("boxes without responsibilities", "the main components and how a request"
                   " flows", "each component justified, with the data model"),
    "scaling": ("says it will scale", "names the bottleneck and a fix for it",
                "estimates load and scales the part that needs it"),
    "trade_offs": ("one option only", "two options with a pro and con each",
                   "chooses between them for this case and says what it costs"),
    "star_structure": ("a story without a clear result", "situation, task, action and result"
                       " in order", "a crisp story with a measured result and a lesson"),
    "specificity": ("general claims", "one concrete example", "concrete details, numbers"
                    " and their own part in it"),
    "ownership": ("we did it, unclear role", "clear about what they did",
                  "owns a decision or a mistake and what they changed"),
    "reasoning": ("an answer with a missing or wrong reason", "a correct reason for each claim",
                  "reasons that would convince a sceptical interviewer"),
}  # fmt: skip


def anchor_lines(dims: tuple[str, ...]) -> str:
    """The score anchors for these dimensions, one line each, for the feedback prompt."""
    lines = []
    for dim in dims:
        two, three, four = ANCHORS[dim]
        lines.append(f"- {dim}: 1 missing or wrong; 2 {two}; 3 {three}; 4 {four}.")
    return "Score anchors:\n" + "\n".join(lines)


def dimensions(conn: sqlite3.Connection, session: sqlite3.Row) -> tuple[str, ...]:
    linked = conn.execute(
        "SELECT 1 FROM dsa_sessions WHERE interview_session_id = ?", (session["id"],)
    ).fetchone()
    return RUBRIC[session["kind"]] + (PRACTICE_EXTRA if linked else ())


def practice_flags(conn: sqlite3.Connection, session: sqlite3.Row) -> str:
    """Flags the interviewer raised during a DSA practice interview, for the feedback."""
    rows = conn.execute(
        "SELECT e.category, e.detail FROM dsa_events e JOIN dsa_sessions d ON d.id = e.session_id"
        " WHERE d.interview_session_id = ? AND e.kind = 'flag' ORDER BY e.id",
        (session["id"],),
    ).fetchall()
    if not rows:
        return ""
    return "Flags raised during the interview: " + "; ".join(
        f"{r['category'].replace('_', ' ')} ({r['detail']})" for r in rows
    )


# The most transcript one question shows the model; longer answers are cut from the start.
MAX_TRANSCRIPT = 20_000
RETRYABLE = ("rejected", "no_model")


class InterviewFeedback:
    def __init__(self, db: Database, clock: Clock, jobs: JobService) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    # Queueing

    def enqueue_due(self, ctx: OwnerContext) -> int:
        """Queue reviews for questions that are finished and not reviewed yet. Returns how many
        jobs were queued; calling it again queues nothing new."""
        with self.db.read() as conn:
            batches = _due(conn, ctx)
        for session_id, workspace_id, question_ids in batches:
            key = ".".join(question_ids)
            self._enqueue(ctx, session_id, workspace_id, question_ids, f"interview-feedback:{key}")
        return len(batches)

    def retry(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        """Ask again for questions whose review was rejected or had no model."""
        with self.db.read() as conn:
            session = _session(conn, ctx, session_id)
            again = [
                row["question_id"]
                for row in conn.execute(
                    "SELECT question_id FROM interview_reviews WHERE session_id = ?"
                    f" AND state IN {RETRYABLE} ORDER BY position",
                    (session_id,),
                )
            ]
        if not again:
            raise DomainError("conflict", "There is nothing to review again in this interview.")
        self._enqueue(
            ctx,
            session_id,
            session["workspace_id"],
            again,
            f"interview-feedback-retry:{request_id}",
        )
        return self.for_session(ctx, session_id)

    def _enqueue(
        self,
        ctx: OwnerContext,
        session_id: str,
        workspace_id: str,
        question_ids: list[str],
        request_id: str,
    ) -> None:
        payload = {"session_id": session_id, "question_ids": question_ids}
        job = self.jobs.enqueue(ctx, workspace_id, FEEDBACK_JOB, payload, request_id)
        now = stamp(self.clock.now())
        with self.db.write() as conn:
            questions = json.loads(_session(conn, ctx, session_id)["question_ids_json"])
            for question_id in question_ids:
                # A job that already published for this question keeps its result.
                conn.execute(
                    "INSERT INTO interview_reviews (id, owner_id, session_id, question_id,"
                    " position, job_id, state, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?)"
                    " ON CONFLICT (session_id, question_id) DO UPDATE SET"
                    " job_id = excluded.job_id, state = 'queued', problem = NULL,"
                    " updated_at = excluded.updated_at"
                    " WHERE interview_reviews.job_id IS NOT excluded.job_id"
                    f" AND interview_reviews.state IN {RETRYABLE}",
                    (
                        uuid.uuid4().hex,
                        ctx.owner_id,
                        session_id,
                        question_id,
                        questions.index(question_id),
                        job.id,
                        now,
                        now,
                    ),
                )

    # Reading

    def for_session(self, ctx: OwnerContext, session_id: str) -> dict:
        with self.db.read() as conn:
            session = _session(conn, ctx, session_id)
            asked = _questions(conn, session, json.loads(session["question_ids_json"] or "[]"))
            reviews = conn.execute(
                "SELECT r.*, v.text AS question_text FROM interview_reviews r"
                " LEFT JOIN interview_questions q ON q.id = r.question_id"
                " LEFT JOIN interview_question_versions v"
                " ON v.question_id = q.id AND v.version = q.current_version"
                " WHERE r.session_id = ? AND r.owner_id = ? ORDER BY r.position",
                (session_id, ctx.owner_id),
            ).fetchall()
            return {
                "session_id": session_id,
                "reviews": [_review_json(conn, ctx, row) for row in reviews],
                # Pace, filler words and length of spoken answers; None when none were.
                "delivery": delivery.summary(session["kind"], asked),
            }

    # Disputes

    def dispute_score(self, ctx: OwnerContext, score_id: str, reason: str, request_id: str) -> dict:
        reason = clean_text(reason, "The reason", MAX_FEEDBACK)

        def mutation(conn: sqlite3.Connection) -> dict:
            row = conn.execute(
                "SELECT s.id, r.attempt_id FROM interview_scores s"
                " JOIN interview_reviews r ON r.id = s.review_id"
                " WHERE s.id = ? AND s.owner_id = ?",
                (score_id, ctx.owner_id),
            ).fetchone()
            if row is None:
                raise not_found("score")
            dispute_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO disputes (id, owner_id, target_kind, target_id, reason, created_at)"
                " VALUES (?, ?, 'interview_score', ?, ?, ?)",
                (dispute_id, ctx.owner_id, score_id, reason, stamp(self.clock.now())),
            )
            link(
                conn,
                ctx,
                ("dispute", dispute_id),
                ("interview_score", score_id),
                "disputes",
                self.clock,
            )
            if row["attempt_id"]:
                link(
                    conn,
                    ctx,
                    ("dispute", dispute_id),
                    ("attempt", row["attempt_id"]),
                    "evidence_for",
                    self.clock,
                )
            return {"id": dispute_id}

        payload = {"score_id": score_id, "reason": reason}
        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "interview.score.dispute", payload, mutation, self.clock
            )
            score = conn.execute(
                "SELECT * FROM interview_scores WHERE id = ?", (score_id,)
            ).fetchone()
            return _score_json(conn, ctx, score)


def tick_all(feedback: InterviewFeedback) -> None:
    with feedback.db.read() as conn:
        owners = [row["owner_id"] for row in conn.execute(
            "SELECT DISTINCT owner_id FROM interview_sessions WHERE mode != 'retrospective'"
        )]  # fmt: skip
    for owner_id in owners:
        feedback.enqueue_due(OwnerContext(owner_id=owner_id, auth_session_id="worker:feedback"))


# What is due


def _due(conn: sqlite3.Connection, ctx: OwnerContext) -> list[tuple[str, str, list[str]]]:
    """(session, workspace, question IDs) batches: one per finished interview, and one per
    finished question in practice mode."""
    sessions = conn.execute(
        "SELECT * FROM interview_sessions WHERE owner_id = ? AND mode != 'retrospective'"
        " AND (state IN ('ended', 'switched_to_tutoring') OR mode = 'practice')"
        " ORDER BY created_at, rowid",
        (ctx.owner_id,),
    ).fetchall()
    batches = []
    for session in sessions:
        asked = _asked(conn, session["id"])
        if session["state"] in ("running", "paused"):
            current = json.loads(session["question_ids_json"])[session["current_index"]]
            asked = [q for q in asked if q != current]
        reviewed = {
            row["question_id"]
            for row in conn.execute(
                "SELECT question_id FROM interview_reviews WHERE session_id = ?", (session["id"],)
            )
        }
        todo = [q for q in asked if q not in reviewed]
        if not todo:
            continue
        groups = [[q] for q in todo] if session["mode"] == "practice" else [todo]
        batches += [(session["id"], session["workspace_id"], group) for group in groups]
    return batches


def _asked(conn: sqlite3.Connection, session_id: str) -> list[str]:
    asked: list[str] = []
    for row in conn.execute(
        "SELECT question_id FROM interview_events WHERE session_id = ? AND kind = 'question'"
        " ORDER BY id",
        (session_id,),
    ):
        if row["question_id"] not in asked:
            asked.append(row["question_id"])
    return asked


def _session(conn: sqlite3.Connection, ctx: OwnerContext, session_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM interview_sessions WHERE id = ? AND owner_id = ?",
        (session_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise not_found("interview")
    return row


# The job


def _questions(
    conn: sqlite3.Connection, session: sqlite3.Row, question_ids: list[str]
) -> list[dict]:
    """Each question with its transcript slice and the help used on it."""
    events = conn.execute(
        "SELECT * FROM interview_events WHERE session_id = ? ORDER BY id", (session["id"],)
    ).fetchall()
    messages = conn.execute(
        "SELECT m.ordinal, m.role, m.text, t.spoken, t.spoken_seconds FROM messages m"
        " LEFT JOIN turns t ON t.id = m.turn_id WHERE m.thread_id = ? ORDER BY m.ordinal",
        (session["thread_id"],),
    ).fetchall()
    items = []
    for question_id in question_ids:
        start = next(
            (i for i, e in enumerate(events) if e["kind"] == "question"
             and e["question_id"] == question_id),
            None,
        )  # fmt: skip
        if start is None:
            continue
        after = events[start]["after_ordinal"]
        until = next(
            (e["after_ordinal"] for e in events[start + 1 :]
             if e["kind"] in ("question", "switch", "end")),
            None,
        )  # fmt: skip
        lines = [
            m for m in messages if m["ordinal"] > after and (until is None or m["ordinal"] <= until)
        ]
        found = conn.execute(
            "SELECT q.topic, v.text, v.rubric_notes, v.reference_notes"
            " FROM interview_questions q JOIN interview_question_versions v"
            " ON v.question_id = q.id AND v.version = q.current_version WHERE q.id = ?",
            (question_id,),
        ).fetchone()
        mine = [e for e in events if e["question_id"] == question_id]
        items.append(
            {
                "question_id": question_id,
                "topic": found["topic"] if found else session["topic"],
                "text": found["text"] if found else "",
                "rubric_notes": found["rubric_notes"] if found else "",
                "reference_notes": found["reference_notes"] if found else "",
                "transcript": [
                    ("Owner" if m["role"] == "user" else "Interviewer", m["text"]) for m in lines
                ],
                "answer": "\n\n".join(m["text"] for m in lines if m["role"] == "user"),
                # Answered aloud in live voice mode: the answer is a speech-to-text transcript.
                "spoken": any(m["role"] == "user" and m["spoken"] for m in lines),
                "spoken_turns": [
                    {"text": m["text"], "seconds": m["spoken_seconds"]}
                    for m in lines
                    if m["role"] == "user" and m["spoken"]
                ],
                "help": {
                    "hints": sum(1 for e in mine if e["kind"] == "hint"),
                    "clarifications": sum(1 for e in mine if e["kind"] == "clarification"),
                    "help": sum(1 for e in mine if e["kind"] == "help"),
                },
            }
        )
    return items


SPOKEN_NOTE = (
    "The owner answered aloud; their lines are a speech-to-text transcript. Don't score"
    " transcription slips, missing punctuation or filler words. Judge the substance, and"
    " how clearly they explained it out loud."
)


def _help_line(help_: dict) -> str:
    return (
        f"Hints used: {help_['hints']}. Clarifications asked: {help_['clarifications']}."
        f" Other help: {help_['help']}."
    )


def _message(
    session: sqlite3.Row, items: list[dict], dims: tuple[str, ...], flags: str = ""
) -> str:
    parts = [
        f"Interview: {TITLES[session['kind']]} ({session['level']} level, {session['mode']} mode).",
        "Dimensions to score for every question: " + ", ".join(dims) + ".",
        anchor_lines(dims),
    ]
    if flags:
        parts.append(flags)
    for number, item in enumerate(items, start=1):
        transcript = "\n".join(f"{who}: {text}" for who, text in item["transcript"])
        lines = [f'<question id="{item["question_id"]}" number="{number}">']
        lines.append(f"Question: {item['text']}")
        if item["rubric_notes"]:
            lines.append(f"What a strong answer covers: {item['rubric_notes']}")
        if item["reference_notes"]:
            lines.append(f"Reference notes (for judging only): {item['reference_notes']}")
        lines.append(_help_line(item["help"]))
        if item.get("spoken"):
            lines.append(SPOKEN_NOTE)
            spoken = delivery.for_question(session["kind"], number, item)
            if spoken and spoken["pace"] is not None:
                lines.append(
                    f"Delivery, counted: about {spoken['pace']} words a minute,"
                    f" {spoken['filler_rate']} filler words per hundred."
                )
        lines.append("Transcript:\n" + transcript[-MAX_TRANSCRIPT:])
        lines.append("</question>")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db = runtime.service.db
    with db.read() as conn:
        session = conn.execute(
            "SELECT * FROM interview_sessions WHERE id = ? AND owner_id = ?",
            (job.payload["session_id"], job.owner_id),
        ).fetchone()
        if session is None:
            return {"gone": True}
        items = _questions(conn, session, job.payload["question_ids"])
        dims = dimensions(conn, session)
        flags = practice_flags(conn, session)
    outcome = {
        "created_at": stamp(runtime.service.clock.now()),
        "session": {k: session[k] for k in ("id", "workspace_id", "kind", "topic")},
        "items": items,
        "scored": {},
        "state": "no_model",
        "problem": None,
    }
    answered = [item for item in items if item["answer"].strip()]
    if not answered:
        return outcome
    inputs = {
        "dimensions": list(dims),
        "questions": {
            item["question_id"]: {
                "answer": squash(item["answer"]),
                "question": squash(item["text"]),
            }
            for item in answered
        },
    }
    try:
        result = await call_policy(
            job,
            runtime,
            "interview_feedback",
            _message(session, answered, dims, flags),
            inputs=inputs,
        )
    except DomainError as refused:  # budget refused, or the answer was rejected
        problems = (refused.details or {}).get("problems", [])
        outcome["state"] = "rejected"
        outcome["problem"] = " ".join([refused.message, *problems])[:2_000]
        return outcome
    if result is not None:
        outcome["state"] = "ready"
        outcome["scored"] = {q["question_id"]: q for q in result.data["questions"]}
    return outcome


def _publish(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        ctx, session = job.ctx, result["session"]
        clock = FrozenClock(datetime.fromisoformat(result["created_at"]))
        now = result["created_at"]
        questions = json.loads(_session(conn, ctx, session["id"])["question_ids_json"])
        for item in result["items"]:
            scored = result["scored"].get(item["question_id"])
            if not item["answer"].strip():
                state, problem = "unanswered", None
            elif scored is not None:
                state, problem = "ready", None
            else:
                state, problem = result["state"], result["problem"]
            conn.execute(
                "INSERT INTO interview_reviews (id, owner_id, session_id, question_id, position,"
                " job_id, state, help_json, problem, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (session_id, question_id) DO UPDATE SET job_id = excluded.job_id,"
                " state = excluded.state, help_json = excluded.help_json,"
                " problem = excluded.problem, updated_at = excluded.updated_at",
                (
                    uuid.uuid4().hex, ctx.owner_id, session["id"], item["question_id"],
                    questions.index(item["question_id"]), job.id, state,
                    json.dumps(item["help"]), problem, now, now,
                ),
            )  # fmt: skip
            if scored is not None:
                _store(conn, ctx, clock, job, session, item, scored)

    return publish


def _store(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    job: Job,
    session: dict,
    item: dict,
    scored: dict,
) -> None:
    """A scored question: its attempt and feedback, its scores, and a recall proposal."""
    review_id = conn.execute(
        "SELECT id FROM interview_reviews WHERE session_id = ? AND question_id = ?",
        (session["id"], item["question_id"]),
    ).fetchone()["id"]
    now = stamp(clock.now())
    attempt_id = insert_attempt(
        conn,
        ctx,
        clock,
        session["workspace_id"],
        job.study_session_id,
        AttemptInput(
            None,
            f"{TITLES[session['kind']]} interview: {item['text']}"[:MAX_PROMPT],
            item["answer"][:MAX_ANSWER],
            min(item["help"]["hints"], MAX_HINTS),
            [],
        ),
        "rubric_reviewed",
    )
    order = {d: i for i, d in enumerate(RUBRIC[session["kind"]] + PRACTICE_EXTRA)}
    points = sorted(scored["scores"], key=lambda p: order[p["dimension"]])
    rubric = "; ".join(f"{p['dimension'].replace('_', ' ')} {p['score']}/4" for p in points)
    text = scored["summary"]
    if scored["gap"]:
        text += f"\nTo work on: {scored['gap']}"
    text += "\n" + _help_line(item["help"])
    feedback_id = insert_feedback(
        conn, ctx, clock, attempt_id, text[:MAX_FEEDBACK], rubric, "model"
    )
    for position, point in enumerate(points):
        conn.execute(
            "INSERT INTO interview_scores (id, owner_id, review_id, session_id, question_id,"
            " kind, topic, dimension, position, score, quote, quote_from, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex, ctx.owner_id, review_id, session["id"], item["question_id"],
                session["kind"], item["topic"], point["dimension"], position, point["score"],
                point["quote"], point["quote_from"], point["note"], now,
            ),
        )  # fmt: skip
    recall_id = None
    if scored["recall_question"].strip():
        recall_id = insert_proposals(
            conn,
            ctx,
            clock,
            session["workspace_id"],
            [
                {
                    "question": scored["recall_question"],
                    "answer_hint": scored["recall_answer_hint"],
                }
            ],
            {"kind": "interview_review", "id": review_id},
        )[0]
    conn.execute(
        "UPDATE interview_reviews SET summary = ?, gap = ?, attempt_id = ?, feedback_id = ?,"
        " recall_item_id = ? WHERE id = ?",
        (scored["summary"], scored["gap"], attempt_id, feedback_id, recall_id, review_id),
    )
    link(conn, ctx, ("interview_review", review_id), ("attempt", attempt_id), "about", clock)


# JSON


def _review_json(conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row) -> dict:
    scores = conn.execute(
        "SELECT * FROM interview_scores WHERE review_id = ? ORDER BY position", (row["id"],)
    ).fetchall()
    return {
        "id": row["id"],
        "question_id": row["question_id"],
        "question_text": row["question_text"] or "",
        "state": row["state"],
        "summary": row["summary"],
        "gap": row["gap"],
        "help": json.loads(row["help_json"]) or {"hints": 0, "clarifications": 0, "help": 0},
        "problem": row["problem"],
        "attempt_id": row["attempt_id"],
        "feedback_id": row["feedback_id"],
        "recall_item_id": row["recall_item_id"],
        "scores": [_score_json(conn, ctx, s) for s in scores],
        "updated_at": row["updated_at"],
    }


def _score_json(conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row) -> dict:
    disputed = conn.execute(
        "SELECT 1 FROM disputes WHERE owner_id = ? AND target_kind = 'interview_score'"
        " AND target_id = ? LIMIT 1",
        (ctx.owner_id, row["id"]),
    ).fetchone()
    return {
        "id": row["id"],
        "dimension": row["dimension"],
        "score": row["score"],
        "quote": row["quote"],
        "quote_from": row["quote_from"],
        "note": row["note"],
        "disputed": disputed is not None,
    }


def _review_exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM interview_reviews WHERE id = ? AND owner_id = ?",
            (ref["id"], ctx.owner_id),
        ).fetchone()
        is not None
    )


register(FEEDBACK_JOB, Handler(run=_run, publish=_publish))
refs.register("interview_review", _review_exists)
