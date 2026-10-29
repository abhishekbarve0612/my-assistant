"""The feedback log: every mode's own feedback records, read through one shape.

Nothing here is stored. Each mode already keeps its feedback, with quotes, in its own tables;
an adapter per source reads it back as entries:

    ref        {kind, id} of the original record, so a line opens to it
    at, day    when it happened (UTC stamp) and the owner's local date
    workspace_id, source, topic (and topic_key, for comparing)
    polarity   "mistake" or "strength"
    categories keys for spotting repeats; one record can carry a source key and a habit key,
               so the same habit in a DSA problem and a mock interview meets in one place
    item       the problem, question or note the record is about, so "two different
               problems" can be counted
    label      a short line on what it was (the problem or question)
    quote      the owner's own words, when the source quotes them
    note       what the source said about it

Deleted records drop out because they are read live; disputed ones are left out, as are
records the owner said a debrief got wrong. Nothing from the personal (Me) side is read:
personal workspaces and personal recall items are skipped, so routines, mood and personal
goals never reach a learning debrief.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.debrief import topics
from assistant.dsa.problems import current_brief
from assistant.dsa.sessions import GOOD_MOVE, LADDERS, STEP_KEYS, STRONG, latest_checks

WINDOW_DAYS = 90
LONG_GAP_DAYS = 30

# Habits that show up in more than one mode, by their per-source keys.
HABITS = {
    "habit:complexity_reason": "gave a cost without a reason that holds",
    "habit:edge_cases": "missed edge cases",
    "habit:clarifying": "started without clarifying the input",
    "habit:explaining": "explained unclearly",
    "habit:complexity": "stated the wrong time or space cost",
    "habit:constraints": "skipped or missed the constraints",
    "habit:testing": "called it done without a dry run",
}
DSA_FLAG_HABIT = {
    "unjustified_claim": "habit:complexity_reason",
    "reasoning_gap": "habit:complexity_reason",
    "missed_edge_case": "habit:edge_cases",
    "no_clarifying": "habit:clarifying",
    "unclear_explanation": "habit:explaining",
    "wrong_complexity": "habit:complexity",
    "missed_constraint": "habit:constraints",
    "no_dry_run": "habit:testing",
}
DSA_CHECK_HABIT = {"reasoning": "habit:complexity_reason", "explanation": "habit:explaining"}
DSA_SKIP_HABIT = {
    "examples": "habit:edge_cases",
    "complexity": "habit:complexity_reason",
    "explain": "habit:explaining",
    "constraints": "habit:constraints",
    "break_it": "habit:testing",
}
INTERVIEW_HABIT = {
    "reasoning": "habit:complexity_reason",
    "complexity": "habit:complexity",
    "edge_cases": "habit:edge_cases",
    "communication": "habit:explaining",
}
FLAG_TEXT = {
    "no_clarifying": "started without clarifying the input",
    "missed_constraint": "missed a constraint",
    "jumped_to_code": "started coding before saying the approach",
    "skipped_brute_force": "skipped the brute force",
    "wrong_complexity": "stated the wrong complexity",
    "missed_edge_case": "missed an edge case",
    "logic_error": "had a logic error",
    "no_dry_run": "called it done without a dry run",
    "unjustified_claim": "stated a cost or property with no reason",
    "reasoning_gap": "gave a reason that didn't hold",
    "unclear_explanation": "explained it unclearly",
}
CHECK_TEXT = {
    "solution": "had a wrong or shaky solution",
    "reasoning": "gave a reason that didn't hold",
    "explanation": "explained it unclearly",
}
SKIP_TEXT = {
    "read": "skipped restating the problem",
    "key_points": "skipped noting the key points",
    "constraints": "skipped the constraints step",
    "examples": "skipped examples and edge cases",
    "brute_force": "skipped the brute force",
    "better": "skipped looking for a better approach",
    "code": "skipped the plan",
    "break_it": "skipped the dry run",
    "complexity": "skipped the complexity reasoning",
    "explain": "skipped explaining it",
    "wrap_up": "skipped the wrap-up",
}


def collect(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    clock: Clock,
    since: date,
    until: date | None = None,
    zone: str | None = None,
) -> list[dict]:
    """Entries from local dates since..until (inclusive), oldest first."""
    zone = zone or _zone(conn, ctx)
    tz = ZoneInfo(zone)
    until = until or clock.local_date(zone)
    lo = stamp(datetime.combine(since, datetime.min.time(), tz))
    hi = stamp(datetime.combine(until + timedelta(days=1), datetime.min.time(), tz))
    reader = _Reader(conn, ctx, tz, lo, hi)
    entries: list[dict] = []
    for adapter in ADAPTERS:
        entries += adapter(reader)
    held_back = reader.held_back()
    entries = [e for e in entries if (e["ref"]["kind"], e["ref"]["id"]) not in held_back]
    entries.sort(key=lambda e: (e["at"], e["ref"]["kind"], e["ref"]["id"]))
    return entries


def describe(entries: list[dict]) -> dict:
    """Counts for the debrief's header line: sessions (distinct items) and records."""
    return {
        "records": len(entries),
        "items": len({e["item"] for e in entries}),
        "sources": sorted({e["source"] for e in entries}),
    }


class _Reader:
    def __init__(self, conn, ctx, tz: ZoneInfo, lo: str, hi: str) -> None:
        self.conn, self.ctx, self.tz, self.lo, self.hi = conn, ctx, tz, lo, hi
        self.owner = ctx.owner_id
        self._workspaces = {
            r["id"]: r["title"]
            for r in conn.execute(
                "SELECT id, title FROM workspaces WHERE owner_id = ? AND personal = 0",
                (self.owner,),
            )
        }
        self._disputed = {
            (r["target_kind"], r["target_id"])
            for r in conn.execute(
                "SELECT target_kind, target_id FROM disputes WHERE owner_id = ?", (self.owner,)
            )
        }
        self._misconception_links: dict[tuple[str, str], list[str]] | None = None

    def learning(self, workspace_id: str | None) -> bool:
        return workspace_id in self._workspaces

    def workspace_title(self, workspace_id: str) -> str:
        return self._workspaces.get(workspace_id, "")

    def disputed(self, kind: str, record_id: str) -> bool:
        return (kind, record_id) in self._disputed

    def day(self, at: str) -> str:
        return datetime.fromisoformat(at).astimezone(self.tz).date().isoformat()

    def misconceptions_for(self, column: str, record_id: str) -> list[str]:
        """Live misconceptions (ones he accepted) this record is evidence for."""
        if self._misconception_links is None:
            links: dict[tuple[str, str], list[str]] = {}
            for r in self.conn.execute(
                "SELECT e.feedback_id, e.mark_id, e.score_id, e.misconception_id"
                " FROM misconception_evidence e JOIN misconceptions m ON m.id = e.misconception_id"
                " WHERE e.owner_id = ? AND m.state IN ('open', 'repairing', 'resolved')",
                (self.owner,),
            ):
                for col in ("feedback_id", "mark_id", "score_id"):
                    if r[col]:
                        links.setdefault((col, r[col]), []).append(r["misconception_id"])
            self._misconception_links = links
        return [
            f"misconception:{m}" for m in self._misconception_links.get((column, record_id), [])
        ]

    def held_back(self) -> set[tuple[str, str]]:
        """Records behind a debrief line the owner said was not right."""
        held = set()
        for r in self.conn.execute(
            "SELECT refs_json FROM debrief_feedback WHERE owner_id = ? AND kind = 'not_right'",
            (self.owner,),
        ):
            for ref in json.loads(r["refs_json"]):
                held.add((ref["kind"], ref["id"]))
        return held

    def map_topic(self, text: str) -> str | None:
        """The active learning-map topic a record names most clearly (whole-app plan R3), so
        the same subject counts once across modes without a list of aliases."""
        if not hasattr(self, "_map_nodes"):
            from assistant.maps.service import match_score

            self._match = match_score
            self._map_nodes = [
                (row["title"], json.loads(row["match_json"]) + [row["title"]])
                for row in self.conn.execute(
                    "SELECT n.title, n.match_json FROM map_nodes n JOIN learning_maps m"
                    " ON m.id = n.map_id WHERE m.owner_id = ? AND m.state = 'active'",
                    (self.owner,),
                )
            ]
        best, score = None, 3  # a match must be longer than "dp" or "bfs" alone
        for title, words in self._map_nodes:
            s = self._match(words, text)
            if s > score:
                best, score = title, s
        return best

    def entry(self, **fields) -> dict:
        topic = fields.pop("topic")
        topic = self.map_topic(f"{topic} {fields.get('label') or ''}") or topic
        return {
            **fields,
            "day": self.day(fields["at"]),
            "topic": topic,
            "topic_key": topics.key(topic),
            "quote": (fields.get("quote") or "")[:500],
            "note": (fields.get("note") or "")[:500],
        }


# Adapters, one per source


def _interview_scores(r: _Reader) -> list[dict]:
    problem_of = {
        row["question_id"]: row["id"]
        for row in r.conn.execute(
            "SELECT id, question_id FROM dsa_problems WHERE owner_id = ?"
            " AND question_id IS NOT NULL",
            (r.owner,),
        )
    }
    out = []
    for row in r.conn.execute(
        "SELECT s.*, i.workspace_id, v.text AS question FROM interview_scores s"
        " JOIN interview_sessions i ON i.id = s.session_id"
        " LEFT JOIN interview_questions q ON q.id = s.question_id"
        " LEFT JOIN interview_question_versions v"
        " ON v.question_id = q.id AND v.version = q.current_version"
        " WHERE s.owner_id = ? AND s.created_at >= ? AND s.created_at < ?"
        " AND (s.score <= 2 OR s.score = 4)",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]) or r.disputed("interview_score", row["id"]):
            continue
        dimension = row["dimension"]
        categories = [f"interview:{dimension}"]
        if dimension in INTERVIEW_HABIT:
            categories.append(INTERVIEW_HABIT[dimension])
        if row["score"] <= 2:
            categories += r.misconceptions_for("score_id", row["id"])
        problem = problem_of.get(row["question_id"])
        out.append(
            r.entry(
                ref={"kind": "interview_score", "id": row["id"]},
                at=row["created_at"],
                workspace_id=row["workspace_id"],
                source="interview",
                session_id=row["session_id"],
                topic=topics.pick(row["topic"], topics.KIND_TOPICS.get(row["kind"])),
                polarity="mistake" if row["score"] <= 2 else "strength",
                categories=categories,
                item=f"p:{problem}" if problem else f"q:{row['question_id']}",
                label=f"{dimension.replace('_', ' ')} {row['score']}/4 on "
                + _short(row["question"] or "an interview question"),
                quote=row["quote"] if row["quote_from"] == "answer" else "",
                note=row["note"],
                score=row["score"],
                dimension=dimension,
            )
        )
    return out


def _review_marks(r: _Reader) -> list[dict]:
    out = []
    for row in r.conn.execute(
        "SELECT m.id, m.kind, m.quote, m.message, n.id AS review_id, n.workspace_id,"
        " n.note_id, n.created_at, l.title FROM review_marks m"
        " JOIN note_reviews n ON n.id = m.review_id"
        " LEFT JOIN library_nodes l ON l.id = n.note_id"
        " WHERE m.owner_id = ? AND n.created_at >= ? AND n.created_at < ?"
        " AND m.kind IN ('mistake', 'missed', 'good')",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]) or r.disputed("review_mark", row["id"]):
            continue
        good = row["kind"] == "good"
        out.append(
            r.entry(
                ref={"kind": "review_mark", "id": row["id"]},
                at=row["created_at"],
                workspace_id=row["workspace_id"],
                source="note_review",
                note_id=row["note_id"],
                review_id=row["review_id"],
                topic=topics.pick(r.workspace_title(row["workspace_id"])),
                polarity="strength" if good else "mistake",
                categories=[] if good else r.misconceptions_for("mark_id", row["id"]),
                item=f"n:{row['review_id']}",
                label=f"your note {_short(row['title'] or 'a note')}",
                quote=row["quote"],
                note=row["message"],
            )
        )
    return out


def _attempt_feedback(r: _Reader) -> list[dict]:
    """Plain feedback names no polarity of its own; it counts once it is evidence for a
    misconception he accepted."""
    out = []
    for row in r.conn.execute(
        "SELECT f.id, f.text, f.created_at, a.id AS attempt_id, a.prompt, a.answer,"
        " a.workspace_id FROM attempt_feedback f JOIN attempts a ON a.id = f.attempt_id"
        " WHERE f.owner_id = ? AND f.origin = 'model' AND f.created_at >= ? AND f.created_at < ?",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]) or r.disputed("attempt_feedback", row["id"]):
            continue
        linked = r.misconceptions_for("feedback_id", row["id"])
        if not linked:
            continue
        out.append(
            r.entry(
                ref={"kind": "attempt_feedback", "id": row["id"]},
                at=row["created_at"],
                workspace_id=row["workspace_id"],
                source="practice",
                topic=topics.pick(r.workspace_title(row["workspace_id"])),
                polarity="mistake",
                categories=linked,
                item=f"a:{row['attempt_id']}",
                label=_short(row["prompt"]),
                quote="",
                note=row["text"],
            )
        )
    return out


def _exercises(r: _Reader) -> list[dict]:
    out = []
    for row in r.conn.execute(
        "SELECT x.*, m.statement, m.topic AS m_topic FROM exercises x"
        " LEFT JOIN misconceptions m ON m.id = x.misconception_id"
        " WHERE x.owner_id = ? AND x.result IS NOT NULL AND x.updated_at >= ?"
        " AND x.updated_at < ?",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]) or row["result"] == "partly":
            continue
        right = row["result"] == "correct"
        if right and row["hints_used"]:
            continue  # right with a hint is fine, but it isn't something to praise
        about = row["statement"] or _short(row["prompt"])
        out.append(
            r.entry(
                ref={"kind": "exercise", "id": row["id"]},
                at=row["updated_at"],
                workspace_id=row["workspace_id"],
                source="exercise",
                topic=topics.pick(row["m_topic"], r.workspace_title(row["workspace_id"])),
                polarity="strength" if right else "mistake",
                categories=[f"misconception:{row['misconception_id']}"]
                if row["misconception_id"]
                else [],
                item=f"x:{row['id']}",
                label=f"the exercise on {_short(about)}",
                quote=row["answer"] or "",
                note=row["summary"] or "",
            )
        )
    return out


def _recall(r: _Reader) -> list[dict]:
    """Remembered after a long gap or after a lapse is a strength; forgotten twice running is
    a mistake. One ordinary miss is how recall works, so it counts for nothing."""
    out = []
    rows = r.conn.execute(
        "SELECT v.*, i.question, i.workspace_id, i.personal FROM recall_reviews v"
        " JOIN recall_items i ON i.id = v.item_id WHERE v.owner_id = ? AND v.created_at < ?"
        " ORDER BY v.item_id, v.created_at, v.id",
        (r.owner, r.hi),
    ).fetchall()
    previous: dict[str, sqlite3.Row] = {}
    for row in rows:
        before = previous.get(row["item_id"])
        previous[row["item_id"]] = row
        if row["created_at"] < r.lo or row["personal"] or not r.learning(row["workspace_id"]):
            continue
        if row["passed"]:
            long_gap = row["interval_before"] >= LONG_GAP_DAYS
            lapse = before is not None and not before["passed"]
            if not (long_gap or lapse):
                continue
            note = (
                f"remembered after {row['interval_before']} days"
                if long_gap
                else "remembered after missing it last time"
            )
            polarity, categories = "strength", [f"recall:{row['item_id']}"]
        elif before is not None and not before["passed"]:
            polarity, categories, note = "mistake", [f"recall:{row['item_id']}"], "missed twice"
        else:
            continue
        out.append(
            r.entry(
                ref={"kind": "recall_review", "id": str(row["id"])},
                at=row["created_at"],
                workspace_id=row["workspace_id"],
                source="recall",
                topic=topics.pick(r.workspace_title(row["workspace_id"])),
                polarity=polarity,
                categories=categories,
                item=f"r:{row['item_id']}",
                label=f"the recall question {_short(row['question'])}",
                quote="",
                note=note,
            )
        )
    return out


def _misconceptions_resolved(r: _Reader) -> list[dict]:
    out = []
    for row in r.conn.execute(
        "SELECT * FROM misconceptions WHERE owner_id = ? AND state = 'resolved'"
        " AND resolved_at >= ? AND resolved_at < ?",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]):
            continue
        out.append(
            r.entry(
                ref={"kind": "misconception", "id": row["id"]},
                at=row["resolved_at"],
                workspace_id=row["workspace_id"],
                source="misconception",
                topic=topics.pick(row["topic"], r.workspace_title(row["workspace_id"])),
                polarity="strength",
                categories=[f"misconception:{row['id']}"],
                item=f"m:{row['id']}",
                label=f"the mistake {_short(row['statement'])}",
                quote="",
                note="marked fixed after two right answers on different days",
            )
        )
    return out


def _workshops(r: _Reader) -> list[dict]:
    out = []
    for row in r.conn.execute(
        "SELECT w.id, w.title, w.workspace_id, w.finished_at, s.id AS step_id, s.title AS step,"
        " s.hints_used, s.reference_shown, s.done_at FROM workshop_steps s"
        " JOIN workshops w ON w.id = s.workshop_id WHERE s.owner_id = ? AND s.state = 'done'"
        " AND s.done_at >= ? AND s.done_at < ?",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]):
            continue
        if row["reference_shown"]:
            polarity, note = "mistake", "needed the worked reference"
        elif row["hints_used"] <= 1:
            polarity = "strength"
            note = "done with no hints" if not row["hints_used"] else "done with one nudge"
        else:
            continue
        out.append(
            r.entry(
                ref={"kind": "workshop", "id": row["id"]},
                at=row["done_at"],
                workspace_id=row["workspace_id"],
                source="workshop",
                topic=topics.pick(r.workspace_title(row["workspace_id"])),
                polarity=polarity,
                categories=[],
                item=f"w:{row['step_id']}",
                label=f"the step {_short(row['step'])} in {_short(row['title'])}",
                quote="",
                note=note,
            )
        )
    return out


def _labs(r: _Reader) -> list[dict]:
    from assistant.labs.catalog import LABS

    out = []
    for row in r.conn.execute(
        "SELECT * FROM lab_runs WHERE owner_id = ? AND prediction_json IS NOT NULL"
        " AND workspace_id IS NOT NULL AND created_at >= ? AND created_at < ?",
        (r.owner, r.lo, r.hi),
    ):
        if not r.learning(row["workspace_id"]):
            continue
        guess = json.loads(row["prediction_json"]) or {}
        verdict = guess.get("verdict")
        if verdict not in ("right", "off"):
            continue
        lab = LABS.get(row["lab_id"])
        title = lab.title if lab else row["lab_id"]
        out.append(
            r.entry(
                ref={"kind": "lab_run", "id": row["id"]},
                at=row["created_at"],
                workspace_id=row["workspace_id"],
                source="lab",
                topic=topics.pick(title),
                polarity="strength" if verdict == "right" else "mistake",
                categories=[f"lab:{row['lab_id']}"],
                item=f"l:{row['id']}",
                label=f"your prediction of {guess.get('label') or 'a result'} in the {title} lab",
                quote="",
                note=f"guessed {guess.get('value')}, the lab gave {guess.get('actual')}",
            )
        )
    return out


def _dsa(r: _Reader) -> list[dict]:
    out = []
    sessions = r.conn.execute(
        "SELECT s.*, p.title, p.number, p.tags_json FROM dsa_sessions s"
        " JOIN dsa_problems p ON p.id = s.problem_id WHERE s.owner_id = ? AND s.state = 'ended'"
        " AND s.ended_at >= ? AND s.ended_at < ?",
        (r.owner, r.lo, r.hi),
    ).fetchall()
    for s in sessions:
        if not r.learning(s["workspace_id"]):
            continue
        events = [
            {
                "id": e["id"],
                "kind": e["kind"],
                "step": e["step"],
                "category": e["category"],
                "detail": e["detail"],
                "data": json.loads(e["data_json"]),
                "at": e["at"],
            }  # fmt: skip
            for e in r.conn.execute(
                "SELECT * FROM dsa_events WHERE session_id = ? ORDER BY id", (s["id"],)
            )
        ]
        _, brief = current_brief(r.conn, s["problem_id"])
        tags = json.loads(s["tags_json"] or "[]")
        topic = topics.pick((brief or {}).get("pattern"), tags[0] if tags else None, "DSA")
        problem = f"{s['number']}. {s['title']}" if s["number"] else s["title"]
        base = {
            "workspace_id": s["workspace_id"],
            "source": "dsa",
            "session_id": s["id"],
            "topic": topic,
            "item": f"p:{s['problem_id']}",
        }

        def add(ref_kind, ref_id, at, polarity, categories, label, quote="", note="", base=base):
            out.append(
                r.entry(
                    ref={"kind": ref_kind, "id": str(ref_id)},
                    at=at,
                    polarity=polarity,
                    categories=categories,
                    label=label,
                    quote=quote,
                    note=note,
                    **base,
                )  # fmt: skip
            )

        for e in events:
            if e["kind"] == "flag" and e["category"] != GOOD_MOVE:
                flag = e["category"]
                habit = [DSA_FLAG_HABIT[flag]] if flag in DSA_FLAG_HABIT else []
                add("dsa_event", e["id"], e["at"], "mistake", [f"dsa:flag:{flag}", *habit],
                    f"{problem}: {FLAG_TEXT.get(flag, flag)}", e["data"].get("quote", ""),
                    e["detail"])  # fmt: skip
            elif e["kind"] == "flag":
                add("dsa_event", e["id"], e["at"], "strength", [], f"{problem}: a good move",
                    e["data"].get("quote", ""), e["detail"])  # fmt: skip
            elif e["kind"] == "skip" and e["step"]:
                step = STEP_KEYS[e["step"] - 1]
                habit = [DSA_SKIP_HABIT[step]] if step in DSA_SKIP_HABIT else []
                add("dsa_event", e["id"], e["at"], "mistake", [f"dsa:skip:{step}", *habit],
                    f"{problem}: {SKIP_TEXT.get(step, 'skipped a step')}")  # fmt: skip
        checks = latest_checks(events)
        last_check = {e["category"]: e for e in events if e["kind"] == "check"}
        for aspect, check in checks.items():
            e = last_check[aspect]
            habit = [DSA_CHECK_HABIT[aspect]] if aspect in DSA_CHECK_HABIT else []
            keys = [f"dsa:check:{aspect}", *habit]
            if check["verdict"] == "sound":
                said = f"{problem}: your {aspect} was sound"
                add("dsa_event", e["id"], e["at"], "strength", keys, said, check["quote"],
                    check["note"])  # fmt: skip
            else:
                add("dsa_event", e["id"], e["at"], "mistake", keys,
                    f"{problem}: {CHECK_TEXT[aspect]}", check["quote"], check["note"])  # fmt: skip
        strongest: dict[str, int] = {}
        for e in events:
            if e["kind"] == "hint":
                ladder, _, rung = e["category"].partition(":")
                if ladder in LADDERS and rung in LADDERS[ladder]:
                    strongest[ladder] = max(strongest.get(ladder, -1), LADDERS[ladder].index(rung))
        strong = {k: v for k, v in strongest.items() if v >= STRONG[k]}
        for ladder, level in strong.items():
            rung = LADDERS[ladder][level].replace("_", " ")
            what = "the approach" if ladder == "approach" else "finding the bug"
            add("dsa_session", s["id"], s["ended_at"], "mistake", [f"dsa:help:{ladder}"],
                f"{problem}: needed a {rung} for {what}")  # fmt: skip
        verdicts = [e for e in events if e["kind"] == "verdict"]
        flagged = any(e["kind"] == "flag" and e["category"] != GOOD_MOVE for e in events)
        wrong = any(c["verdict"] == "wrong" for c in checks.values())
        if (
            verdicts
            and verdicts[-1]["category"] == "accepted"
            and not strong
            and not flagged
            and not wrong
        ):
            hints = sum(1 for e in events if e["kind"] == "hint")
            how = "with no hints" if not hints else f"with {hints} small hint{'s' * (hints > 1)}"
            add("dsa_session", s["id"], s["ended_at"], "strength", [],
                f"{problem}: solved and accepted {how}")  # fmt: skip
        recap = (
            json.loads(s["recap_json"]) if s["recap_state"] == "ready" and s["recap_json"] else {}
        )
        for i, found in enumerate(recap.get("found_alone", [])[:3]):
            add("dsa_recap", f"{s['id']}:{i}", s["ended_at"], "strength", [],
                f"{problem}: found on your own", "", found)  # fmt: skip
    return out


ADAPTERS = (
    _interview_scores,
    _review_marks,
    _attempt_feedback,
    _exercises,
    _recall,
    _misconceptions_resolved,
    _workshops,
    _labs,
    _dsa,
)


def _short(text: str, limit: int = 80) -> str:
    text = " ".join(str(text).split())
    return f"“{text if len(text) <= limit else text[: limit - 1].rstrip() + '…'}”"


def _zone(conn: sqlite3.Connection, ctx: OwnerContext) -> str:
    row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)).fetchone()
    return row["timezone"] if row else "UTC"
