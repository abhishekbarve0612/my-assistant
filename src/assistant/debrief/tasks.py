"""Today's focus: one main task and up to two small ones, picked from the findings by rule.

Each task names what to do, why (the finding it answers), a finish line and a smaller version,
so it can go into the day plan like any other suggestion. Tasks are things the app can
already open: re-solve a DSA problem, retry an interview question, a repair exercise, a
recall answer from memory, a lab with a prediction, rereading material, or one practice
problem on a topic. Together they fit the minutes the owner set for the day; a zero-minute
day gets none, and a hard day gets one.

A weak topic that got the same kind of task three times without getting better gets a
different kind next (a worked example instead of another retry, for instance).
"""

from __future__ import annotations

import json
import sqlite3

from assistant.core.contracts import OwnerContext
from assistant.debrief.evidence import SKIP_TEXT

MAX_TASKS = 3
DEFAULT_MINUTES = 60
RESOLVE_MINUTES = {"Easy": 20, "Medium": 30, "Hard": 40}
# What to pay attention to when the task answers a repeated habit.
FOCUS = {
    "habit:complexity_reason": "for every cost you state, say the line that causes it",
    "habit:edge_cases": "list the edge cases before you write any code",
    "habit:clarifying": "ask two clarifying questions before any approach",
    "habit:explaining": "finish with a two-minute explanation out loud",
    "habit:complexity": "work out the time and space cost step by step",
    "habit:constraints": "read the constraints and say the budget before coding",
    "habit:testing": "dry run it on an example before calling it done",
    "dsa:flag:jumped_to_code": "say the approach and its cost before coding",
    "dsa:flag:skipped_brute_force": "start with the brute force and its cost",
    "dsa:flag:logic_error": "dry run each step of your plan before coding",
    "dsa:check:solution": "test it on the edge cases before you submit",
    "dsa:help:approach": "try for ten minutes before taking a hint",
    "dsa:help:break_it": "hunt for an input that breaks it yourself first",
}
# Kinds a weak topic rotates through, three tries each.
WEAK_ROTATION = ("practise", "reread", "worked")


def plan(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    analysis: dict,
    *,
    minutes: int | None,
    max_tasks: int,
    history: list[dict],
    goals: dict[str, str],
) -> list[dict]:
    """Tasks for the findings in order, inside `minutes` (None when unknown)."""
    if minutes == 0:
        return []
    budget = DEFAULT_MINUTES if minutes is None else minutes
    limit = 1 if analysis["hard_day"] else min(max_tasks, MAX_TASKS)
    tasks: list[dict] = []
    for finding in analysis["findings"]:
        if len(tasks) >= limit:
            break
        task = _for(conn, ctx, finding, history)
        if task is None or any(t["key"] == task["key"] for t in tasks):
            continue
        if task["minutes"] > budget:
            if not tasks and task["smaller_minutes"] and task["smaller_minutes"] <= budget:
                task = _smaller(task)  # the main task, cut down to fit a short day
            else:
                continue
        task["workspace_id"] = task["workspace_id"] or finding["workspace_id"]
        task["goal_id"] = goals.get(task["workspace_id"])
        budget -= task["minutes"]
        tasks.append(task)
    for i, task in enumerate(tasks):
        task["main"] = i == 0
    return tasks


def _for(conn, ctx: OwnerContext, finding: dict, history: list[dict]) -> dict | None:
    category = finding["category"]
    if finding["kind"] == "weak":
        return _weak(conn, ctx, finding, history)
    if category.startswith("misconception:"):
        return _repair(finding, category.split(":", 1)[1])
    if category == "recall:overdue":
        n = finding["count"]
        return _task(
            finding, "recall", f"Clear the {n} overdue recall question{'s' * (n > 1)}",
            minutes=min(max(2 * n, 4), 20),
            finish="Every overdue question answered and marked",
            smaller="The five oldest only", smaller_minutes=10,
        )  # fmt: skip
    if category.startswith("recall:"):
        question = _first_label(finding).removeprefix("the recall question ")
        return _task(
            finding, "recall_item", f"Write out the answer to {question} from memory",
            minutes=5, finish="Written out, then checked against the answer",
            smaller="Say it out loud instead", smaller_minutes=2,
            refs=[{"kind": "recall_item", "id": category.split(":", 1)[1]}],
        )  # fmt: skip
    if category.startswith("lab:"):
        lab = category.split(":", 1)[1]
        return _task(
            finding, "lab", f"Run the {finding['topic']} lab again: predict first, then run",
            minutes=10, finish="One prediction made before running, then compared",
            smaller="One run with one prediction", smaller_minutes=5,
            refs=[{"kind": "lab", "id": lab}],
        )  # fmt: skip
    problem = _problem(conn, ctx, finding)
    if problem is not None:
        return _resolve(finding, problem, category)
    question = _question(conn, ctx, finding)
    if question is not None:
        return _retry(finding, question, category)
    return None


def _repair(finding: dict, misconception_id: str) -> dict:
    return _task(
        finding, "repair", f"Repair exercise on {_quoted(finding['label'])}",
        minutes=15, finish="Answered without a hint",
        smaller="Write the right idea in two lines", smaller_minutes=5,
        refs=[{"kind": "misconception", "id": misconception_id}],
    )  # fmt: skip


def _resolve(finding: dict, problem: sqlite3.Row, category: str) -> dict:
    name = f"{problem['number']}. {problem['title']}" if problem["number"] else problem["title"]
    focus = _focus(category)
    return _task(
        finding, "resolve", f"Re-solve {name} from scratch, and {focus}",
        minutes=RESOLVE_MINUTES.get(problem["difficulty"] or "", 30),
        finish="Accepted on LeetCode (or traced by hand), with the focus point done",
        smaller=f"Only the part that went wrong: {focus}", smaller_minutes=10,
        refs=[{"kind": "dsa_problem", "id": problem["id"]}],
        workspace_id=None,
    )  # fmt: skip


def _retry(finding: dict, question: sqlite3.Row, category: str) -> dict:
    dimension = (
        category.split(":", 1)[1].replace("_", " ") if category.startswith("interview:") else None
    )
    focus = f"this time, work on {dimension}" if dimension else _focus(category)
    return _task(
        finding, "retry", f"Retry the interview question {_quoted(question['text'])}: {focus}",
        minutes=15, finish="Answered in practice mode and reviewed",
        smaller="Write the outline of your answer only", smaller_minutes=5,
        refs=[{"kind": "interview_question", "id": question["id"]}],
    )  # fmt: skip


def _weak(conn, ctx: OwnerContext, finding: dict, history: list[dict]) -> dict:
    tries = sum(1 for d in history for t in d["tasks"] if t.get("finding_key") == finding["key"])
    kind = WEAK_ROTATION[(tries // 3) % len(WEAK_ROTATION)]
    topic = finding["topic"]
    dsa = "dsa" in finding["sources"]
    if kind == "practise":
        if dsa:
            return _task(
                finding, "practise", f"One {topic} problem in tutor mode",
                minutes=30, finish="Solved, or stuck at a named step with the tutor",
                smaller=f"Read one {topic} problem and say the brute force", smaller_minutes=10,
            )  # fmt: skip
        return _task(
            finding, "practise", f"Practise {topic}: three short questions in a study chat",
            minutes=20, finish="Three answers given and checked",
            smaller="One question", smaller_minutes=7,
        )  # fmt: skip
    if kind == "reread":
        return _task(
            finding, "reread", f"Reread your material on {topic}, then explain it back",
            minutes=15, finish="Explained back in your own words",
            smaller="Reread only, five minutes", smaller_minutes=5,
        )  # fmt: skip
    return _task(
        finding, "worked", f"Study one worked example on {topic} and explain each step",
        minutes=20, finish="Every step of the example explained in your own words",
        smaller="Explain the first two steps", smaller_minutes=8,
    )  # fmt: skip


def _task(
    finding: dict, kind: str, title: str, *, minutes: int, finish: str, smaller: str,
    smaller_minutes: int, refs: list[dict] | None = None, workspace_id: str | None = None,
) -> dict:  # fmt: skip
    return {
        "key": f"{kind}:{finding['key']}",
        "finding_key": finding["key"],
        "kind": kind,
        "title": title[:200],
        "reason": reason(finding),
        "minutes": minutes,
        "finish_condition": finish,
        "smaller_version": smaller,
        "smaller_minutes": smaller_minutes,
        "refs": refs or [],
        "workspace_id": workspace_id or finding["workspace_id"],
        "state": "proposed",
        "action_id": None,
    }


def _smaller(task: dict) -> dict:
    return {
        **task,
        "title": f"{task['smaller_version']} ({task['title']})"[:200],
        "minutes": task["smaller_minutes"],
        "smaller_version": None,
        "smaller_minutes": None,
    }


def reason(finding: dict) -> str:
    kind = finding["kind"]
    if kind == "repeat":
        return (
            f"Repeated: {finding['label']}, {finding['count']} times on {finding['items']}"
            " different items in three weeks."
        )
    if kind == "weak":
        return f"{finding['topic']} looks weak: {finding['label']}."
    return f"Slipping: {finding['label']}."


def _focus(category: str) -> str:
    if category in FOCUS:
        return FOCUS[category]
    if category.startswith("dsa:skip:"):
        step = category.split(":")[2]
        return f"don't skip it this time ({SKIP_TEXT.get(step, step)})".replace("(skipped ", "(")
    if category.startswith("interview:"):
        return f"focus on {category.split(':', 1)[1].replace('_', ' ')}"
    return "watch for what went wrong last time"


def _problem(conn, ctx: OwnerContext, finding: dict) -> sqlite3.Row | None:
    """The problem behind the most of the finding's records."""
    ids = [i.split(":", 1)[1] for i in finding.get("item_ids", []) if i.startswith("p:")]
    for problem_id in ids:
        row = conn.execute(
            "SELECT id, number, title, difficulty FROM dsa_problems WHERE id = ? AND owner_id = ?",
            (problem_id, ctx.owner_id),
        ).fetchone()
        if row is not None:
            return row
    return None


def _question(conn, ctx: OwnerContext, finding: dict) -> sqlite3.Row | None:
    ids = [i.split(":", 1)[1] for i in finding.get("item_ids", []) if i.startswith("q:")]
    for question_id in ids:
        row = conn.execute(
            "SELECT q.id, v.text FROM interview_questions q JOIN interview_question_versions v"
            " ON v.question_id = q.id AND v.version = q.current_version"
            " WHERE q.id = ? AND q.owner_id = ? AND q.state != 'retired'",
            (question_id, ctx.owner_id),
        ).fetchone()
        if row is not None:
            return row
    return None


def _first_label(finding: dict) -> str:
    return finding.get("first_label") or finding["label"]


def _quoted(text: str, limit: int = 70) -> str:
    text = " ".join(str(text).split()).strip('“”"')
    text = text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
    return f"“{text}”"


def history(conn: sqlite3.Connection, ctx: OwnerContext, before: str, n: int = 6) -> list[dict]:
    """The owner's last scheduled debriefs before local date `before`, newest first."""
    rows = conn.execute(
        "SELECT * FROM debriefs WHERE owner_id = ? AND origin = 'schedule' AND local_date < ?"
        " AND state IN ('ready', 'dismissed') ORDER BY local_date DESC, revision DESC LIMIT ?",
        (ctx.owner_id, before, n),
    ).fetchall()
    return [
        {
            "local_date": r["local_date"],
            "created_at": r["created_at"],
            "noticed": [x["key"] for x in json.loads(r["noticed_json"])],
            "tasks": json.loads(r["tasks_json"]),
        }
        for r in rows
    ]
