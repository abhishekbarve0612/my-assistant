"""DSA practice sessions: a tutor that walks the owner through one problem step by step, or an
interviewer that judges as they go.

A tutor session has its own thread (role dsa_tutor) and eleven steps, kept server side so the
tutor can't jump ahead or lose its place. An interview session is an ordinary interview
(interview/sessions.py) with the problem as its one question, so its clock, hints, scores and
readiness all carry over; the DSA session links to it and adds the problem, the private
answer key, and the flags.

Everything that happens is an event: a step done, skipped or reopened, a hint and its rung, a
flag, a judgement of the solution, reasoning or explanation (quoting the owner's own words,
checked here), a failing case the assistant suggested and what the owner found when they
tried it, notes, code and LeetCode's verdict. The recap, the problem log, re-solve dates and
habit patterns are all read back from these events.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.agent.policies import squash
from assistant.continuity import refs
from assistant.continuity.scope import require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.dsa.budget import render
from assistant.dsa.problems import ProblemService, current_brief, problem_json
from assistant.jobs.service import JobService
from assistant.learning import fsrs

RECAP_JOB = "dsa.recap"
MODES = ("tutor", "interview")
STYLES = ("live", "real")
GUIDANCE = ("ask_first", "direct")
LANGUAGES = ("java", "python3", "cpp", "javascript", "typescript")
STEPS = (
    ("read", "Read"),
    ("key_points", "Key points"),
    ("constraints", "Constraints and ranges"),
    ("examples", "Examples and edge cases"),
    ("brute_force", "Brute force"),
    ("better", "Better approach"),
    ("code", "Plan, then code"),
    ("break_it", "Dry run and break it"),
    ("complexity", "Complexity, with reasons"),
    ("explain", "Explain it like an interview"),
    ("wrap_up", "Wrap up"),
)
STEP_KEYS = tuple(key for key, _ in STEPS)
PEN_PAPER_TITLES = {"code": "Plan, then write it out", "break_it": "Trace it and break it"}
FLAGS = (
    "no_clarifying",
    "missed_constraint",
    "jumped_to_code",
    "skipped_brute_force",
    "wrong_complexity",
    "missed_edge_case",
    "logic_error",
    "no_dry_run",
    "unjustified_claim",
    "reasoning_gap",
    "unclear_explanation",
)
GOOD_MOVE = "good_move"
LADDERS = {
    "approach": ("question", "nudge", "pointer", "worked_step"),
    "break_it": ("case_exists", "case_kind", "case_input", "case_where", "case_fix"),
}
STATEMENT_ACTIONS = ("scope_check", "clarification")
# A rung at or above these means the owner needed real help, so the problem is due again.
STRONG = {"approach": 2, "break_it": 3}
ASPECTS = ("solution", "reasoning", "explanation")
VERDICTS = ("sound", "shaky", "wrong")
MARK = {"sound": "good", "shaky": "shaky", "wrong": "wrong"}
OWNER_VERDICTS = ("accepted", "wrong_answer", "time_limit", "runtime_error", "not_submitted")
CASE_RESULTS = ("failed", "passed", "not_tried")
REVISIT_DAYS = (3, 10, 30)  # the first gap after needing help; the rest come from FSRS
DONE_AFTER_DAYS = 60
MAX_REVISIT_DAYS = 120
LEVEL = {"Easy": "basic", "Medium": "intermediate", "Hard": "advanced"}
TIMEBOX = {"Easy": 25, "Medium": 40, "Hard": 55}
MAX_NOTE = 4_000
MAX_CODE = 12_000
HABIT_SESSIONS = 20


class DsaSessions:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        problems: ProblemService,
        jobs: JobService,
        interviews=None,
        sources=None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.problems = problems
        self.jobs = jobs
        self.interviews = interviews
        self.sources = sources

    # Starting

    def start(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        problem_id: str,
        *,
        mode: str = "tutor",
        style: str = "live",
        guidance: str = "ask_first",
        pen_paper: bool = False,
        language: str = "java",
        timebox_minutes: int | None = None,
        request_id: str,
    ) -> dict:
        if mode not in MODES:
            raise DomainError("invalid", f"Unknown mode: {mode}.")
        if style not in STYLES:
            raise DomainError("invalid", f"Unknown interview style: {style}.")
        if guidance not in GUIDANCE:
            raise DomainError("invalid", f"Unknown guidance: {guidance}.")
        if language not in LANGUAGES:
            raise DomainError("invalid", f"Choose a language from {', '.join(LANGUAGES)}.")
        problem = self.problems.get(ctx, problem_id)
        with self.db.read() as conn:
            require_workspace(conn, ctx, workspace_id)
        interview = None
        if mode == "interview":
            if self.interviews is None:
                raise DomainError("invalid", "Interviews aren't available in this app.")
            question_id = self._question(ctx, problem)
            interview = self.interviews.start(
                ctx,
                workspace_id,
                kind="dsa",
                level=LEVEL.get(problem["difficulty"] or "", "basic"),
                mode="interviewer",
                hint_policy="on_request",
                timebox_minutes=timebox_minutes or TIMEBOX.get(problem["difficulty"] or "", 40),
                question_ids=[question_id],
                request_id=f"{request_id}:interview",
            )
        source_id = self._source(ctx, workspace_id, problem, request_id)
        payload = {
            "workspace_id": workspace_id, "problem_id": problem_id, "mode": mode,
            "style": style, "guidance": guidance, "pen_paper": pen_paper, "language": language,
        }  # fmt: skip

        def mutation(conn: sqlite3.Connection) -> dict:
            now = stamp(self.clock.now())
            if interview is not None:
                thread_id = interview["thread_id"]
            else:
                thread_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
                    " VALUES (?, ?, ?, ?, 'dsa_tutor', ?)",
                    (thread_id, ctx.owner_id, workspace_id, f"Tutor: {problem['label']}", now),
                )
            session_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO dsa_sessions (id, owner_id, workspace_id, thread_id, problem_id,"
                " mode, style, guidance, pen_paper, language, step, state,"
                " interview_session_id, source_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'active', ?, ?, ?)",
                (
                    session_id, ctx.owner_id, workspace_id, thread_id, problem_id, mode,
                    style if mode == "interview" else None, guidance, int(pen_paper), language,
                    interview["id"] if interview else None, source_id, now,
                ),
            )  # fmt: skip
            conn.execute("UPDATE dsa_problems SET updated_at = ? WHERE id = ?", (now, problem_id))
            return {"session_id": session_id}

        with self.db.write() as conn:
            made = apply_once(
                conn, ctx, request_id, "dsa.session.start", payload, mutation, self.clock
            )
        return self.get(ctx, made["session_id"])

    def _question(self, ctx: OwnerContext, problem: dict) -> str:
        """The problem as an approved DSA question in the bank, made once and reused."""
        from assistant.interview.bank import _insert_question

        with self.db.write() as conn:
            row = conn.execute(
                "SELECT p.question_id FROM dsa_problems p JOIN interview_questions q"
                " ON q.id = p.question_id AND q.state = 'approved' WHERE p.id = ?",
                (problem["id"],),
            ).fetchone()
            if row is not None:
                return row["question_id"]
            text = f"LeetCode {problem['label']}"
            if problem.get("difficulty"):
                text += f" ({problem['difficulty']})"
            text += ". The full statement is in the DSA practice notes."
            topic = (problem.get("tags") or ["LeetCode"])[0][:120]
            question_id = _insert_question(
                conn,
                ctx,
                text[:600],
                origin="manual",
                state="approved",
                now=stamp(self.clock.now()),
                kind="dsa",
                topic=topic,
                level=LEVEL.get(problem.get("difficulty") or "", "basic"),
            )
            conn.execute(
                "UPDATE dsa_problems SET question_id = ? WHERE id = ?", (question_id, problem["id"])
            )
            return question_id

    def _source(self, ctx, workspace_id: str, problem: dict, request_id: str) -> str | None:
        """Keep the statement as a source in the workspace, so it can be cited later."""
        if self.sources is None or problem["origin"] == "memory":
            return None
        from assistant.sources.models import SourceInput

        text = problem_markdown(problem)
        try:
            result = self.sources.ingest(
                ctx,
                workspace_id,
                SourceInput(
                    kind="markdown",
                    name=f"LeetCode {problem['label']}"[:200],
                    data=text.encode(),
                    origin={"type": "dsa", "kind": "url", "url": problem.get("url") or ""},
                ),
                f"{request_id}:source",
            )
        except DomainError:
            return None
        return result.source_id

    # Reading

    def get(self, ctx: OwnerContext, session_id: str) -> dict:
        with self.db.read() as conn:
            row = _owned(conn, ctx, session_id)
            data = session_json(conn, row)
        if row["interview_session_id"] and self.interviews is not None:
            try:
                data["interview"] = self.interviews.get(ctx, row["interview_session_id"])
            except DomainError:
                data["interview"] = None
            with self.db.read() as conn:
                data["interview_marks"] = interview_marks(conn, row["interview_session_id"])
        return data

    def for_thread(self, ctx: OwnerContext, thread_id: str | None) -> sqlite3.Row | None:
        if not thread_id:
            return None
        with self.db.read() as conn:
            return conn.execute(
                "SELECT * FROM dsa_sessions WHERE owner_id = ? AND thread_id = ?",
                (ctx.owner_id, thread_id),
            ).fetchone()

    def _thread_session(self, ctx: OwnerContext, thread_id: str | None) -> sqlite3.Row:
        row = self.for_thread(ctx, thread_id)
        if row is None:
            raise DomainError("invalid", "This isn't a DSA practice thread.")
        if row["state"] != "active":
            raise DomainError("session_ended", "This practice session has ended.")
        return row

    def log(self, ctx: OwnerContext, limit: int = 50) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM dsa_sessions WHERE owner_id = ? ORDER BY created_at DESC LIMIT ?",
                (ctx.owner_id, max(1, min(limit, 200))),
            ).fetchall()
            return [log_json(conn, row) for row in rows]

    # What the tutor or interviewer records (chat tools, by thread)

    def mark_step(
        self, ctx: OwnerContext, thread_id: str, step: str, status: str, missed: list[str],
        note: str = "",
    ) -> dict:  # fmt: skip
        row = self._thread_session(ctx, thread_id)
        if row["mode"] != "tutor":
            raise DomainError("invalid", "Steps are for tutor sessions.")
        if step not in STEP_KEYS:
            raise DomainError("invalid", f"Unknown step: {step}.")
        number = STEP_KEYS.index(step) + 1
        with self.db.write() as conn:
            row = _owned(conn, ctx, row["id"])
            if row["state"] != "active":
                raise DomainError("session_ended", "This practice session has ended.")
            if status == "back":
                if number > row["step"]:
                    raise DomainError("invalid", "Go back only to an earlier step.")
                self._event(conn, ctx, row, "back", step=number, detail=note)
                conn.execute("UPDATE dsa_sessions SET step = ? WHERE id = ?", (number, row["id"]))
                return {"step": number, "title": STEPS[number - 1][1]}
            if number != row["step"]:
                current = STEPS[row["step"] - 1]
                raise DomainError(
                    "invalid",
                    f"The current step is {row['step']} ({current[1]}). Mark it done or"
                    " skipped first, or go back.",
                )
            known = _key_point_ids(conn, row["problem_id"])
            unknown = [m for m in missed if m not in known]
            if unknown and known:
                raise DomainError(
                    "invalid", f"Unknown key point ids {unknown}; the key points are {known}."
                )
            kind = "step" if status == "done" else "skip"
            self._event(
                conn, ctx, row, kind, step=number, detail=note,
                data={"missed": [m for m in missed if m in known]},
            )  # fmt: skip
            following = min(number + 1, len(STEPS))
            conn.execute("UPDATE dsa_sessions SET step = ? WHERE id = ?", (following, row["id"]))
        done = number == len(STEPS)
        return {
            "recorded": status,
            "next_step": None if done else following,
            "next_title": None if done else _step_title(row, following),
            "note": "All steps are done. Offer to end the session for the recap." if done else "",
        }

    def record_hint(
        self, ctx: OwnerContext, thread_id: str, ladder: str, rung: str, note: str, *,
        statement_action: str | None = None,
    ):  # fmt: skip
        row = self._thread_session(ctx, thread_id)
        if ladder not in LADDERS or rung not in LADDERS[ladder]:
            raise DomainError(
                "invalid", f"Rungs for {ladder}: {', '.join(LADDERS.get(ladder, ()))}."
            )
        data = None
        if statement_action is not None:
            if (
                statement_action not in STATEMENT_ACTIONS
                or (ladder, rung) != ("approach", "question")
                or row["mode"] != "tutor"
                or not note.strip()
            ):
                raise DomainError(
                    "invalid", "Record statement help as a tutor question with a note."
                )
            data = {"statement_action": statement_action}
        with self.db.write() as conn:
            self._event(conn, ctx, row, "hint", category=f"{ladder}:{rung}", detail=note, data=data)
        if statement_action:
            return {"recorded": f"statement {statement_action.replace('_', ' ')}"}
        return {"recorded": f"{ladder} {rung}".replace("_", " ")}

    def suggest_case(
        self, ctx: OwnerContext, thread_id: str, *, case_input: str, code_output: str,
        correct_output: str, why: str,
    ) -> dict:  # fmt: skip
        row = self._thread_session(ctx, thread_id)
        with self.db.write() as conn:
            review = _latest_review(_events(conn, row["id"]))
            if review and review.get("ai_reveal", 0) < 4:
                raise DomainError(
                    "conflict", "Use the guided review reveal controls for test cases."
                )
            count = conn.execute(
                "SELECT COUNT(*) FROM dsa_events WHERE session_id = ? AND kind = 'case'",
                (row["id"],),
            ).fetchone()[0]
            case_id = f"c{count + 1}"
            self._event(
                conn, ctx, row, "case", category=case_id, detail=why,
                data={"input": case_input, "code_output": code_output,
                      "correct_output": correct_output},
            )  # fmt: skip
        where = "by hand" if row["pen_paper"] else "in LeetCode's custom testcase box"
        return {
            "case_id": case_id,
            "note": f"Ask them to try this {where} and tell you what happened. You may be wrong.",
        }

    def case_result(
        self, ctx: OwnerContext, session_or_thread: sqlite3.Row, case_id: str, result: str,
        actual: str = "",
    ) -> dict:  # fmt: skip
        row = session_or_thread
        if result not in CASE_RESULTS:
            raise DomainError("invalid", f"A result is {', '.join(CASE_RESULTS)}.")
        with self.db.write() as conn:
            found = conn.execute(
                "SELECT 1 FROM dsa_events WHERE session_id = ? AND kind = 'case' AND category = ?",
                (row["id"], case_id),
            ).fetchone()
            if found is None:
                raise DomainError("not_found", f"There is no suggested case {case_id}.")
            self._event(
                conn, ctx, row, "case_result", category=case_id, detail=result,
                data={"actual": actual[:500]},
            )  # fmt: skip
        return {"case_id": case_id, "result": result}

    def record_check(
        self, ctx: OwnerContext, thread_id: str, aspect: str, verdict: str, quote: str, note: str
    ) -> dict:
        row = self._thread_session(ctx, thread_id)
        if aspect not in ASPECTS or verdict not in VERDICTS:
            raise DomainError(
                "invalid", "Judge solution, reasoning or explanation as sound, shaky or wrong."
            )
        with self.db.write() as conn:
            if squash(quote) not in squash(owner_text(conn, row["thread_id"])) or not squash(quote):
                raise DomainError(
                    "invalid", "The quote must be the owner's own words from this conversation."
                )
            self._event(
                conn, ctx, row, "check", category=aspect, detail=note,
                data={"verdict": verdict, "quote": quote[:500]},
            )  # fmt: skip
        return {"recorded": f"{aspect} {verdict}"}

    def raise_flag(
        self, ctx: OwnerContext, thread_id: str, category: str, note: str, quote: str = ""
    ) -> dict:
        row = self._thread_session(ctx, thread_id)
        if row["mode"] != "interview":
            raise DomainError("invalid", "Flags are for interview sessions; the tutor teaches.")
        if category not in (*FLAGS, GOOD_MOVE):
            raise DomainError("invalid", f"Flag one of: {', '.join((*FLAGS, GOOD_MOVE))}.")
        with self.db.write() as conn:
            if quote and squash(quote) not in squash(owner_text(conn, row["thread_id"])):
                raise DomainError("invalid", "The quote must be the owner's own words.")
            self._event(
                conn, ctx, row, "flag", category=category, detail=note,
                data={"quote": quote[:500], "shown": row["style"] == "live"},
            )  # fmt: skip
        if row["style"] == "real":
            return {
                "recorded": category,
                "note": "Kept for the feedback. Say nothing about it now.",
            }
        return {"recorded": category}

    # What the owner records (routes)

    def _owner_write(self, ctx, session_id, kind, payload, request_id, record):
        def mutation(conn):
            row = _owned(conn, ctx, session_id)
            if row["state"] != "active":
                raise DomainError("session_ended", "This practice session has ended.")
            record(conn, row, {"request_id": request_id} if request_id else {})
            return {"session_id": session_id}

        with self.db.write() as conn:
            if request_id is None:
                mutation(conn)
            else:
                apply_once(
                    conn,
                    ctx,
                    request_id,
                    f"dsa.owner.{kind}",
                    {"session_id": session_id, **payload},
                    mutation,
                    self.clock,
                )
        return self.get(ctx, session_id)

    def add_note(
        self, ctx: OwnerContext, session_id: str, text: str, *, request_id: str | None = None
    ) -> dict:
        text = str(text).strip()
        if not 1 <= len(text) <= MAX_NOTE:
            raise DomainError("invalid", f"A note is 1 to {MAX_NOTE:,} characters.")
        return self._owner_write(
            ctx,
            session_id,
            "note",
            {"text": text},
            request_id,
            lambda conn, row, data: self._event(conn, ctx, row, "note", detail=text, data=data),
        )

    def add_code(
        self,
        ctx: OwnerContext,
        session_id: str,
        *,
        code: str = "",
        verdict: str | None = None,
        failing_input: str = "",
        request_id: str | None = None,
    ) -> dict:
        code = str(code).strip()
        if len(code) > MAX_CODE:
            raise DomainError("too_large", f"Code is at most {MAX_CODE:,} characters.")
        if verdict is not None and verdict not in OWNER_VERDICTS:
            raise DomainError("invalid", f"A verdict is one of {', '.join(OWNER_VERDICTS)}.")
        if not code and verdict is None:
            raise DomainError("invalid", "Paste code or choose a verdict.")

        def record(conn, row, data):
            if code:
                self._event(conn, ctx, row, "code", detail=code, data=data)
            if verdict is not None:
                self._event(
                    conn,
                    ctx,
                    row,
                    "verdict",
                    category=verdict,
                    data={**data, "failing_input": failing_input[:500]},
                )

        return self._owner_write(
            ctx,
            session_id,
            "code",
            {"code": code, "verdict": verdict, "failing_input": failing_input[:500]},
            request_id,
            record,
        )

    def report_case(
        self,
        ctx: OwnerContext,
        session_id: str,
        case_id: str,
        result: str,
        actual: str = "",
        *,
        request_id: str | None = None,
    ) -> dict:
        if result not in CASE_RESULTS:
            raise DomainError("invalid", f"A result is {', '.join(CASE_RESULTS)}.")

        def record(conn, row, data):
            found = conn.execute(
                "SELECT 1 FROM dsa_events WHERE session_id = ? AND kind = 'case' AND category = ?",
                (session_id, case_id),
            ).fetchone()
            if found is None:
                raise DomainError("not_found", f"There is no suggested case {case_id}.")
            self._event(
                conn,
                ctx,
                row,
                "case_result",
                category=case_id,
                detail=result,
                data={**data, "actual": actual[:500]},
            )

        return self._owner_write(
            ctx,
            session_id,
            "case",
            {"case_id": case_id, "result": result, "actual": actual[:500]},
            request_id,
            record,
        )

    def move(
        self,
        ctx: OwnerContext,
        session_id: str,
        action: str,
        step: int | None = None,
        *,
        expected_step: int | None = None,
        expected_event_id: int | None = None,
        request_id: str | None = None,
    ):
        """Owner skips compare the displayed state atomically; receipts prevent a second skip."""
        if action == "skip":
            self._owner_skip(ctx, session_id, expected_step, expected_event_id, request_id)
        else:
            row = self._live(ctx, session_id)
            if row["mode"] != "tutor":
                raise DomainError("invalid", "Steps are for tutor sessions.")
            if action == "back" and step is not None and 1 <= step <= len(STEPS):
                self.mark_step(ctx, row["thread_id"], STEP_KEYS[step - 1], "back", [], "")
            else:
                raise DomainError("invalid", "Skip the current step, or go back to an earlier one.")
        return self.get(ctx, session_id)

    def _owner_skip(self, ctx, session_id, expected_step, expected_event_id, request_id):
        if expected_step is None or expected_event_id is None or not request_id:
            raise DomainError("conflict", "Refresh practice before skipping this step.")
        receipt = {
            "request_id": request_id,
            "expected_step": expected_step,
            "expected_event_id": expected_event_id,
        }

        def mutation(conn):
            row = _owned(conn, ctx, session_id)
            if row["state"] != "active":
                raise DomainError("session_ended", "This practice session has ended.")
            if row["mode"] != "tutor":
                raise DomainError("invalid", "Steps are for tutor sessions.")
            last = conn.execute(
                "SELECT COALESCE(MAX(id), 0) FROM dsa_events WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            if row["step"] != expected_step or last != expected_event_id:
                raise DomainError(
                    "conflict", "Practice changed on another device. Refresh before skipping."
                )
            if conn.execute(
                "SELECT 1 FROM turns WHERE thread_id = ? AND state = 'running'", (row["thread_id"],)
            ).fetchone():
                raise DomainError(
                    "conflict", "A reply is still running. Wait or stop it before skipping."
                )
            if _skip_closed(row, _events(conn, session_id)):
                raise DomainError(
                    "conflict", "This step is already recorded. Review progress or finish practice."
                )
            self._event(
                conn,
                ctx,
                row,
                "skip",
                step=row["step"],
                detail="Skipped from the step rail.",
                data={**receipt, "missed": []},
            )
            conn.execute(
                "UPDATE dsa_sessions SET step = ? WHERE id = ?",
                (min(row["step"] + 1, len(STEPS)), session_id),
            )
            return {"session_id": session_id}

        with self.db.write() as conn:
            apply_once(
                conn,
                ctx,
                request_id,
                "dsa.owner.skip",
                {"session_id": session_id, **receipt},
                mutation,
                self.clock,
            )

    def end(self, ctx: OwnerContext, session_id: str, request_id: str) -> dict:
        row = self._live(ctx, session_id)
        if row["interview_session_id"] and self.interviews is not None:
            try:
                self.interviews.end(ctx, row["interview_session_id"], f"{request_id}:interview")
            except DomainError:
                pass  # already over (time ran out); feedback is queued either way
        with self.db.write() as conn:
            now = self.clock.now()
            self._event(conn, ctx, row, "end")
            conn.execute(
                "UPDATE dsa_sessions SET state = 'ended', ended_at = ?, recap_state = 'pending'"
                " WHERE id = ?",
                (stamp(now), row["id"]),
            )
            zone = conn.execute(
                "SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)
            ).fetchone()[0]
            schedule_revisit(conn, ctx, row, self.clock.local_date(zone))
        self.jobs.enqueue(
            ctx,
            row["workspace_id"],
            RECAP_JOB,
            {"session_id": row["id"]},
            f"dsa-recap:{row['id']}:0",
        )
        return self.get(ctx, session_id)

    def retry_recap(self, ctx: OwnerContext, session_id: str) -> dict:
        with self.db.write() as conn:
            row = _owned(conn, ctx, session_id)
            if row["state"] != "ended":
                raise DomainError("conflict", "End the session first.")
            tries = stamp(self.clock.now())
            conn.execute(
                "UPDATE dsa_sessions SET recap_state = 'pending' WHERE id = ?", (row["id"],)
            )
        self.jobs.enqueue(
            ctx, row["workspace_id"], RECAP_JOB, {"session_id": row["id"]},
            f"dsa-recap:{row['id']}:{tries}",
        )  # fmt: skip
        return self.get(ctx, session_id)

    def _live(self, ctx: OwnerContext, session_id: str) -> sqlite3.Row:
        with self.db.read() as conn:
            row = _owned(conn, ctx, session_id)
        if row["state"] != "active":
            raise DomainError("session_ended", "This practice session has ended.")
        return row

    def _event(
        self, conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row, kind: str, *,
        step: int | None = None, category: str | None = None, detail: str = "",
        data: dict | None = None,
    ) -> None:  # fmt: skip
        last = conn.execute(
            "SELECT COALESCE(MAX(ordinal), 0) FROM messages WHERE thread_id = ?",
            (row["thread_id"],),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO dsa_events (owner_id, session_id, kind, step, category, detail,"
            " data_json, after_ordinal, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ctx.owner_id, row["id"], kind, step if step is not None else row["step"],
                category, detail[:MAX_CODE], json.dumps(data or {}), last,
                stamp(self.clock.now()),
            ),
        )  # fmt: skip

    # Turns

    def before_turn(self, ctx: OwnerContext, thread: dict) -> None:
        if thread["role"] != "dsa_tutor":
            return
        row = self.for_thread(ctx, thread["id"])
        if row is None:
            raise DomainError("invalid", "Start a DSA practice session from Practise a problem.")
        if row["state"] != "active":
            raise DomainError(
                "session_ended", "This practice session has ended. The recap is on its way.",
                details={"session_id": row["id"]},
            )  # fmt: skip

    def context_block(self, ctx: OwnerContext, thread_id: str) -> str:
        row = self.for_thread(ctx, thread_id)
        if row is None:
            return ""
        with self.db.read() as conn:
            problem = problem_json(conn, conn.execute(
                "SELECT * FROM dsa_problems WHERE id = ?", (row["problem_id"],)
            ).fetchone())  # fmt: skip
            _, brief = current_brief(conn, row["problem_id"])
            events = _events(conn, row["id"])
            habits = habit_patterns(conn, ctx, exclude=row["id"])
        return render_block(row, problem, brief, events, habits)


# Rendering for the model


def render_block(row, problem: dict, brief: dict | None, events: list[dict], habits) -> str:
    mode = "tutor" if row["mode"] == "tutor" else f"interview, {row['style']} style"
    where = "pen and paper (no LeetCode, traces by hand)" if row["pen_paper"] else "on LeetCode"
    lines = [
        f"DSA practice: {problem['label']}"
        + (f" ({problem['difficulty']})" if problem.get("difficulty") else "")
        + f". Mode: {mode}. Guidance: {row['guidance'].replace('_', ' ')}."
        + f" Solving {where}. Language: {row['language']}.",
    ]
    if row["state"] != "active":
        lines.append("The session has ended. Don't continue the steps.")
    if problem["origin"] == "memory":
        lines.append(
            "This problem came from memory, not a fetch. It may differ from the owner's screen:"
            " ask them to read out the exact statement details and constraints."
        )
    lines.append(f"<problem>\n{problem_markdown(problem)}\n</problem>")
    lines.append(
        "Complexity budget (computed exactly from the constraints; trust it): "
        + render(problem["budget"])
    )
    if row["mode"] == "tutor":
        lines.append(_steps_line(row, events))
    notes = [e for e in events if e["kind"] == "note"]
    if notes:
        lines.append(
            "The owner's notes so far:\n" + "\n".join(f"- {n['detail']}" for n in notes[-5:])
        )
    code = [e for e in events if e["kind"] == "code"]
    if code:
        lines.append(f"The owner's latest code:\n```\n{code[-1]['detail'][:6000]}\n```")
    if review := _latest_review(events):
        level = review.get("ai_reveal", 0)
        guesses = review.get("ai_guesses", [])
        last = (
            f" Latest submitted guess: {guesses[-1]['answer']!r}."
            f" Reveal level at that guess: {guesses[-1]['level']}."
            if guesses
            else ""
        )
        if guesses and guesses[-1].get("assessment"):
            last += f" Assessment of their case: {guesses[-1]['assessment']}."
        lines.append(
            f"Guided code review is active. Current reveal level: {level} of 4."
            " Before full reveal, discuss only the owner's own case and use the reveal controls"
            " for additional help. Keep separate failing inputs, code clues, and fixes hidden."
            + last
        )
    verdicts = [e for e in events if e["kind"] == "verdict"]
    if verdicts:
        v = verdicts[-1]
        failing = v["data"].get("failing_input")
        lines.append(
            f"LeetCode verdict they reported: {v['category'].replace('_', ' ')}"
            + (f", failing on {failing}" if failing else "")
            + "."
        )
    hints = [e["category"].replace(":", " ").replace("_", " ") for e in events if _is_hint(e)]
    if hints:
        lines.append("Hints given so far: " + ", ".join(hints) + ".")
    statement_help = [
        e for e in events if e["kind"] == "hint" and e["data"].get("statement_action")
    ]
    if statement_help:
        lines.append(
            "Statement help already given:\n"
            + "\n".join(
                f"- {e['data']['statement_action'].replace('_', ' ')}: {e['detail']}"
                for e in statement_help[-4:]
            )
        )
    cases = _cases(events)
    if cases:
        lines.append(
            "Suggested cases: "
            + "; ".join(f"{c['id']} {c['input']} ({c['result'] or 'not tried yet'})" for c in cases)
        )
    flags = [e for e in events if e["kind"] == "flag"]
    if flags:
        lines.append(
            "Flags so far: " + "; ".join(f"{f['category']}: {f['detail']}" for f in flags[-8:])
        )
    checks = latest_checks(events)
    if checks:
        lines.append(
            "Judged so far: " + "; ".join(f"{a} {c['verdict']}" for a, c in checks.items())
        )
    if habits:
        lines.append(
            "Habits seen in earlier sessions (help them with these, without lecturing): "
            + "; ".join(h["text"] for h in habits[:4])
        )
    if brief:
        private = "private: never reveal it or say it exists; the owner sees it after the session"
        lines.append(f"Answer key ({private}):\n{render_brief(brief)}")
    else:
        lines.append(
            "There is no answer key yet. Work it out yourself as you go, carefully, and use the"
            " budget above."
        )
    return "\n\n".join(lines)


def _steps_line(row, events: list[dict]) -> str:
    states = step_states(row, events)
    done = [str(s["number"]) for s in states if s["state"] == "done"]
    skipped = [str(s["number"]) for s in states if s["state"] == "skipped"]
    missed = sorted(
        {m for e in events if e["kind"] in ("step", "skip") for m in e["data"].get("missed", [])}
    )
    text = (
        f"Current step: {row['step']} of {len(STEPS)}, {_step_title(row, row['step'])}."
        f" Done: {', '.join(done) or 'none'}. Skipped: {', '.join(skipped) or 'none'}."
    )
    if missed:
        text += f" Key points missed so far: {', '.join(missed)}."
    return text


def render_brief(brief: dict) -> str:
    parts = [f"Restated: {brief['restatement']}"]
    parts.append(
        "Key points:\n" + "\n".join(f"- {k['id']}: {k['text']}" for k in brief["key_points"])
    )
    if brief["constraints"]:
        parts.append(
            "Constraints:\n"
            + "\n".join(f"- {c['quote']}: {c['meaning']}" for c in brief["constraints"])
        )
    parts.append(
        "Edge cases:\n" + "\n".join(f"- {e['input']}: {e['why']}" for e in brief["edge_cases"])
    )
    bf = brief["brute_force"]
    parts.append(f"Brute force: {bf['idea']} Time {bf['time']}, space {bf['space']}.")
    parts.append(
        "Better approaches:\n"
        + "\n".join(
            f"- {a['name']}: {a['idea']} Time {a['time']}, space {a['space']}."
            f" Insight: {a['insight']}"
            for a in brief["approaches"]
        )
    )
    parts.append(f"Why the best approach costs what it does: {brief['complexity_reasoning']}")
    parts.append(f"Pattern: {brief['pattern']}")
    if brief["pitfalls"]:
        parts.append("Pitfalls:\n" + "\n".join(f"- {p}" for p in brief["pitfalls"]))
    return "\n".join(parts)


def problem_markdown(problem: dict) -> str:
    parts = [f"# {problem['label']}"]
    if problem.get("difficulty"):
        parts.append(f"Difficulty: {problem['difficulty']}")
    parts.append(problem["statement"])
    for i, ex in enumerate(problem.get("examples") or [], start=1):
        lines = [f"Example {i}:", f"Input: {ex['input']}", f"Output: {ex['output']}"]
        if ex.get("explanation"):
            lines.append(f"Explanation: {ex['explanation']}")
        parts.append("\n".join(lines))
    if problem.get("constraints"):
        parts.append("Constraints:\n" + "\n".join(f"- {c}" for c in problem["constraints"]))
    return "\n\n".join(parts)


# Events read back


def _owned(conn: sqlite3.Connection, ctx: OwnerContext, session_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM dsa_sessions WHERE id = ? AND owner_id = ?", (session_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That practice session was not found.")
    return row


def _events(conn: sqlite3.Connection, session_id: str) -> list[dict]:
    return [
        {
            "id": r["id"],
            "kind": r["kind"],
            "step": r["step"],
            "category": r["category"],
            "detail": r["detail"],
            "data": json.loads(r["data_json"]),
            "after_ordinal": r["after_ordinal"],
            "at": r["at"],
        }
        for r in conn.execute(
            "SELECT * FROM dsa_events WHERE session_id = ? ORDER BY id", (session_id,)
        )
    ]


def _latest_review(events: list[dict]) -> dict | None:
    return next((e["data"] for e in reversed(events) if "ai_review" in e["data"]), None)


def _key_point_ids(conn: sqlite3.Connection, problem_id: str) -> list[str]:
    _, brief = current_brief(conn, problem_id)
    return [k["id"] for k in brief["key_points"]] if brief else []


def _step_title(row, number: int) -> str:
    key, title = STEPS[number - 1]
    return PEN_PAPER_TITLES.get(key, title) if row["pen_paper"] else title


def _skip_closed(row, events: list[dict]) -> bool:
    marked = next(
        (e for e in reversed(events) if e["step"] == row["step"] and e["kind"] in ("step", "skip")),
        None,
    )
    return marked is not None and not any(
        e["kind"] == "back" and e["step"] <= row["step"] and e["id"] > marked["id"] for e in events
    )


def step_states(row, events: list[dict]) -> list[dict]:
    states = []
    for number, (key, _) in enumerate(STEPS, start=1):
        last = next(
            (e for e in reversed(events) if e["step"] == number and e["kind"] in ("step", "skip")),
            None,
        )
        reopened = any(
            e["kind"] == "back" and e["step"] <= number
            and (last is None or e["id"] > last["id"])
            for e in events
        )  # fmt: skip
        if number == row["step"] and row["state"] == "active":
            state = "current"
        elif last is None or reopened:
            state = "open"
        else:
            state = "done" if last["kind"] == "step" else "skipped"
        states.append(
            {"number": number, "key": key, "title": _step_title(row, number), "state": state}
        )
    return states


def _cases(events: list[dict]) -> list[dict]:
    cases = []
    for e in events:
        if e["kind"] == "case":
            cases.append({"id": e["category"], "why": e["detail"], **e["data"], "result": None})
        elif e["kind"] == "case_result":
            for c in cases:
                if c["id"] == e["category"]:
                    c["result"] = e["detail"]
                    c["actual"] = e["data"].get("actual", "")
    return cases


def latest_checks(events: list[dict]) -> dict:
    checks = {}
    for e in events:
        if e["kind"] == "check":
            checks[e["category"]] = {
                "verdict": e["data"]["verdict"], "quote": e["data"]["quote"], "note": e["detail"]
            }  # fmt: skip
    return checks


def _is_hint(event: dict) -> bool:
    return event["kind"] == "hint" and not event.get("data", {}).get("statement_action")


def help_used(events: list[dict]) -> dict:
    """The strongest rung on each ladder, and whether that counts as needing real help."""
    strongest = {}
    hints = [e for e in events if _is_hint(e)]
    for e in hints:
        ladder, _, rung = e["category"].partition(":")
        level = LADDERS[ladder].index(rung)
        strongest[ladder] = max(strongest.get(ladder, -1), level)
    flags = [e for e in events if e["kind"] == "flag" and e["category"] != GOOD_MOVE]
    wrong = any(c["verdict"] == "wrong" for c in latest_checks(events).values())
    needed = (
        any(level >= STRONG[ladder] for ladder, level in strongest.items()) or bool(flags) or wrong
    )
    return {
        "strongest": {ladder: LADDERS[ladder][level] for ladder, level in strongest.items()},
        "hints": len(hints),
        "flags": len(flags),
        "needed_help": needed,
    }


def owner_text(conn: sqlite3.Connection, thread_id: str) -> str:
    """Everything the owner said or gave in a practice thread: messages, dictated notes and
    pasted code. Judgements and recap marks must quote from this."""
    said = [
        r["text"]
        for r in conn.execute(
            "SELECT text FROM messages WHERE thread_id = ? AND role = 'user' ORDER BY ordinal",
            (thread_id,),
        )
    ]
    said += [
        r["detail"]
        for r in conn.execute(
            "SELECT e.detail FROM dsa_events e JOIN dsa_sessions s ON s.id = e.session_id"
            " WHERE s.thread_id = ? AND e.kind IN ('note', 'code') ORDER BY e.id",
            (thread_id,),
        )
    ]
    return "\n".join(said)


def facts(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    """What happened, read from the events: no model involved."""
    events = _events(conn, row["id"])
    checks = latest_checks(events)
    flags: dict[str, list[str]] = {}
    for e in events:
        if e["kind"] == "flag":
            flags.setdefault(e["category"], []).append(e["detail"])
    verdicts = [e for e in events if e["kind"] == "verdict"]
    minutes = None
    if row["ended_at"]:
        spent = datetime.fromisoformat(row["ended_at"]) - datetime.fromisoformat(row["created_at"])
        minutes = round(spent.total_seconds() / 60)
    return {
        "steps": step_states(row, events) if row["mode"] == "tutor" else [],
        "help": help_used(events),
        "hints": [e["category"] for e in events if _is_hint(e)],
        "flags": flags,
        "cases": _cases(events),
        "checks": checks,
        "marks": {
            aspect: {
                "verdict": MARK[checks[aspect]["verdict"]] if aspect in checks else "not_reached",
                "quote": checks.get(aspect, {}).get("quote", ""),
                "note": checks.get(aspect, {}).get("note", ""),
            }
            for aspect in ASPECTS
        },
        "missed_key_points": sorted(
            {
                m
                for e in events
                if e["kind"] in ("step", "skip")
                for m in e["data"].get("missed", [])
            }
        ),
        "verdict": verdicts[-1]["category"] if verdicts else None,
        "minutes": minutes,
    }


def session_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    problem = problem_json(
        conn,
        conn.execute("SELECT * FROM dsa_problems WHERE id = ?", (row["problem_id"],)).fetchone(),
    )
    events = _events(conn, row["id"])
    state, brief = current_brief(conn, row["problem_id"])
    shown = row["state"] == "ended"
    visible = [
        {**e, "data": {k: v for k, v in e["data"].items() if k not in {"ai_review", "ai_guesses"}}}
        for e in events
        if not (e["kind"] == "flag" and not e["data"].get("shown") and not shown)
    ]  # fmt: skip
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "thread_id": row["thread_id"],
        "problem": problem,
        "mode": row["mode"],
        "style": row["style"],
        "guidance": row["guidance"],
        "pen_paper": bool(row["pen_paper"]),
        "language": row["language"],
        "state": row["state"],
        "step": row["step"] if row["mode"] == "tutor" else None,
        "controls": {
            "coordinated_tutoring": row["mode"] == "interview" and row["state"] == "active",
            "owner_receipts": True,
            "guarded_skip": row["mode"] == "tutor",
            "skip_available": row["mode"] == "tutor"
            and row["state"] == "active"
            and not _skip_closed(row, events),
        },
        "steps": step_states(row, events) if row["mode"] == "tutor" else [],
        "events": visible,
        "cases": _cases(events),
        "flags": [
            {
                "category": e["category"],
                "note": e["detail"],
                "at": e["at"],
                "after_ordinal": e["after_ordinal"],
            }
            for e in visible
            if e["kind"] == "flag"
        ],  # fmt: skip
        "brief_state": state,
        # The answer key stays hidden until the session ends.
        "brief": brief if shown else None,
        "interview_session_id": row["interview_session_id"],
        "recap_state": row["recap_state"],
        "recap": json.loads(row["recap_json"]) if row["recap_json"] else None,
        "created_at": row["created_at"],
        "ended_at": row["ended_at"],
    }


def log_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    problem = conn.execute(
        "SELECT id, number, title, difficulty, tags_json FROM dsa_problems WHERE id = ?",
        (row["problem_id"],),
    ).fetchone()
    found = facts(conn, row)
    reached = max(
        (s["number"] for s in found["steps"] if s["state"] in ("done", "skipped")), default=0
    )
    return {
        "session_id": row["id"],
        "thread_id": row["thread_id"],
        "problem_id": problem["id"],
        "label": f"{problem['number']}. {problem['title']}"
        if problem["number"]
        else problem["title"],
        "difficulty": problem["difficulty"],
        "tags": json.loads(problem["tags_json"]),
        "mode": row["mode"],
        "style": row["style"],
        "pen_paper": bool(row["pen_paper"]),
        "state": row["state"],
        "steps_reached": reached if row["mode"] == "tutor" else None,
        "hints": found["help"]["hints"],
        "strongest_hint": found["help"]["strongest"],
        "flags": sum(len(v) for k, v in found["flags"].items() if k != GOOD_MOVE),
        "verdict": found["verdict"],
        "marks": {a: m["verdict"] for a, m in found["marks"].items()},
        "minutes": found["minutes"],
        "created_at": row["created_at"],
    }


# The interview's scores (1 to 4) grouped into the three marks.
MARK_DIMENSIONS = {
    "solution": ("approach", "correctness", "edge_cases"),
    "reasoning": ("complexity", "reasoning"),
    "explanation": ("communication",),
}


def interview_marks(conn: sqlite3.Connection, interview_session_id: str) -> dict | None:
    rows = conn.execute(
        "SELECT dimension, score, quote, note FROM interview_scores WHERE session_id = ?"
        " ORDER BY position",
        (interview_session_id,),
    ).fetchall()
    if not rows:
        return None
    marks = {}
    for aspect, dims in MARK_DIMENSIONS.items():
        mine = [r for r in rows if r["dimension"] in dims]
        if not mine:
            continue
        mean = sum(r["score"] for r in mine) / len(mine)
        marks[aspect] = {
            "score": round(mean, 1),
            "verdict": "good" if mean >= 3 else ("shaky" if mean >= 2 else "wrong"),
            "scores": [dict(r) for r in mine],
        }
    return marks


# Habits across sessions

HABIT_TEXT = {
    "skip:constraints": "skipped the constraints step",
    "skip:key_points": "skipped noting the key points",
    "skip:brute_force": "skipped the brute force",
    "skip:examples": "skipped examples and edge cases",
    "skip:break_it": "skipped the dry run",
    "skip:complexity": "skipped the complexity reasoning",
    "skip:explain": "skipped explaining it",
    "check:reasoning": "gave a reason that didn't hold",
    "check:explanation": "explained it unclearly",
    "check:solution": "had a wrong or shaky solution",
    "missed": "missed key points while noting the problem",
}


def habit_patterns(
    conn: sqlite3.Connection, ctx: OwnerContext, exclude: str | None = None
) -> list[dict]:
    """Things that happened in at least two of the last sessions, counted once per session."""
    sessions = [
        r["id"]
        for r in conn.execute(
            "SELECT id FROM dsa_sessions WHERE owner_id = ? AND state = 'ended'"
            " ORDER BY created_at DESC LIMIT ?",
            (ctx.owner_id, HABIT_SESSIONS),
        )
        if r["id"] != exclude
    ]
    seen: dict[str, set[str]] = {}
    for session_id in sessions:
        events = _events(conn, session_id)
        keys = set()
        for e in events:
            if e["kind"] == "skip":
                keys.add(f"skip:{STEP_KEYS[e['step'] - 1]}")
            if e["kind"] in ("step", "skip") and e["data"].get("missed"):
                keys.add("missed")
            if e["kind"] == "flag" and e["category"] != GOOD_MOVE:
                keys.add(f"flag:{e['category']}")
        for aspect, check in latest_checks(events).items():
            if check["verdict"] in ("shaky", "wrong"):
                keys.add(f"check:{aspect}")
        for key in keys:
            seen.setdefault(key, set()).add(session_id)
    patterns = []
    for key, ids in sorted(seen.items(), key=lambda kv: -len(kv[1])):
        if len(ids) < 2:
            continue
        label = HABIT_TEXT.get(key) or ("flagged for " + key.split(":", 1)[1].replace("_", " "))
        patterns.append(
            {
                "key": key,
                "count": len(ids),
                "of": len(sessions),
                "text": f"{label} in {len(ids)} of the last {len(sessions)} sessions",
            }
        )
    return patterns


# Re-solving later


def schedule_revisit(conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row, today: date):
    """Needed real help (a pointer or more, a flag, a wrong judgement): due again in 3 days.
    Solved while a re-solve was waiting: the next gap comes from the FSRS memory model over
    every finished session of the problem (needed help is a lapse, any hint is hard, clean is
    good), and once that gap reaches DONE_AFTER_DAYS the problem counts as solid."""
    needed = help_used(_events(conn, row["id"]))["needed_help"]
    now = stamp(datetime.combine(today, datetime.min.time()))
    current = conn.execute(
        "SELECT * FROM dsa_revisits WHERE owner_id = ? AND problem_id = ?",
        (ctx.owner_id, row["problem_id"]),
    ).fetchone()
    if needed:
        due = (today + timedelta(days=REVISIT_DAYS[0])).isoformat()
        conn.execute(
            "INSERT INTO dsa_revisits (id, owner_id, problem_id, workspace_id, stage, due_on,"
            " state, last_session_id, created_at, updated_at, interval_days)"
            " VALUES (?, ?, ?, ?, 0, ?, 'active', ?, ?, ?, ?)"
            " ON CONFLICT (owner_id, problem_id) DO UPDATE SET stage = 0, due_on = excluded.due_on,"
            " state = 'active', last_session_id = excluded.last_session_id,"
            " workspace_id = excluded.workspace_id, updated_at = excluded.updated_at,"
            " interval_days = excluded.interval_days",
            (uuid.uuid4().hex, ctx.owner_id, row["problem_id"], row["workspace_id"], due,
             row["id"], now, now, REVISIT_DAYS[0]),
        )  # fmt: skip
    elif current is not None and current["state"] == "active":
        memory = fsrs.replay(_solve_history(conn, ctx, row, today))
        # Never sooner than the first gap: re-solving within days recalls the code, not the idea.
        gap = max(REVISIT_DAYS[0], fsrs.interval(memory, MAX_REVISIT_DAYS))
        if gap >= DONE_AFTER_DAYS:
            conn.execute(
                "UPDATE dsa_revisits SET state = 'done', last_session_id = ?, updated_at = ?"
                " WHERE id = ?",
                (row["id"], now, current["id"]),
            )
        else:
            conn.execute(
                "UPDATE dsa_revisits SET stage = stage + 1, due_on = ?, interval_days = ?,"
                " last_session_id = ?, updated_at = ? WHERE id = ?",
                ((today + timedelta(days=gap)).isoformat(), gap, row["id"], now, current["id"]),
            )


def _solve_history(
    conn: sqlite3.Connection, ctx: OwnerContext, row: sqlite3.Row, today: date
) -> list[tuple[date, int]]:
    """Every finished session of this problem as (local day, FSRS grade), oldest first; the
    session just ended counts as today."""
    zone = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()[0]
    sessions = conn.execute(
        "SELECT id, ended_at FROM dsa_sessions WHERE owner_id = ? AND problem_id = ?"
        " AND (state = 'ended' OR id = ?) ORDER BY COALESCE(ended_at, created_at), id",
        (ctx.owner_id, row["problem_id"], row["id"]),
    ).fetchall()
    history = []
    for s in sessions:
        used = help_used(_events(conn, s["id"]))
        g = fsrs.AGAIN if used["needed_help"] else fsrs.HARD if used["hints"] else fsrs.GOOD
        day = (
            today
            if s["id"] == row["id"] or not s["ended_at"]
            else datetime.fromisoformat(s["ended_at"]).astimezone(ZoneInfo(zone)).date()
        )
        history.append((day, g))
    return history


def revisits_due(conn: sqlite3.Connection, ctx: OwnerContext, today: date, limit: int = 1) -> list:
    rows = conn.execute(
        "SELECT r.*, p.number, p.title, p.difficulty FROM dsa_revisits r"
        " JOIN dsa_problems p ON p.id = r.problem_id WHERE r.owner_id = ? AND r.state = 'active'"
        " AND r.due_on <= ? ORDER BY r.due_on, r.created_at LIMIT ?",
        (ctx.owner_id, today.isoformat(), limit),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "problem_id": r["problem_id"],
            "workspace_id": r["workspace_id"],
            "label": f"{r['number']}. {r['title']}" if r["number"] else r["title"],
            "difficulty": r["difficulty"],
            "due_on": r["due_on"],
            "interval_days": r["interval_days"] or REVISIT_DAYS[min(r["stage"], 2)],
            "text": "Solve it again from scratch, without looking at your last attempt.",
        }
        for r in rows
    ]


def _session_exists(conn: sqlite3.Connection, ctx: OwnerContext, ref: dict) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM dsa_sessions WHERE id = ? AND owner_id = ?", (ref["id"], ctx.owner_id)
        ).fetchone()
        is not None
    )


refs.register("dsa_session", _session_exists)
