"""Project tasks the assistant writes itself, in the format of the 45 in the catalogue.

One `practice_draft` call gets the codebase map (maps.py), the module's files, the closest
catalogue task as an example and what he asked for, and returns a task card. The card is then
checked the way a catalogue card is: every path inside the module, real methods to blank, an
exact snippet to cut, three different hints and read-only checks per step, and the edits
applied to a copy of the original. Nothing is compiled: a stub or a model-written naive file is
fine, since reviews judge the design by reading. A card that fails goes back once with its
problems listed (the structured call's own repair round), then the draft is rejected. A ready
draft is kept and started like any other task.
"""

from __future__ import annotations

import json
import sqlite3

from assistant.agent.jobs import call_policy
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.practice import catalog as C
from assistant.practice import java, maps
from assistant.practice.prepare import apply_edits

DRAFT_JOB = "practice.draft"
MAX_MODULE_CHARS = 40_000  # the module's own files; the biggest module is about half that


def draft_problems(data: dict, inputs: dict) -> list[str]:
    """What a schema can't check about a drafted card, against the module it's for."""
    from assistant.agent.policies import _RUN_WORDS, squash

    scope, files, methods = inputs["scope"], set(inputs["files"]), inputs["methods"]

    def inside(path: str) -> bool:
        return any(path == p or path.startswith(p.rstrip("/") + "/") for p in scope)

    problems: list[str] = []
    steps = data["steps"]
    if not data["edits"] and data["kind"] != "extend":
        problems.append("a build or refactor task takes something out: add edits")
    if data["kind"] == "refactor" and not any(e["op"] == "replace" for e in data["edits"]):
        problems.append("a refactor starts from a naive version: replace a file with one")
    for i, edit in enumerate(data["edits"]):
        path, op = edit["path"], edit["op"]
        where = f"edits[{i}] ({path})"
        if path.startswith(("/", "~")) or ".." in path.split("/"):
            problems.append(f"{where} is not a path inside the project")
            continue
        if not inside(path):
            problems.append(f"{where} is outside the module's scope")
        if edit["step"] > len(steps):
            problems.append(f"{where} names step {edit['step']}, which doesn't exist")
        if op in ("blank", "remove", "cut") and path not in files:
            problems.append(f"{where}: no such file in the original")
            continue
        if op == "blank":
            name = edit.get("method")
            owner = edit.get("class")
            known = methods.get(path, [])
            wanted = f"{owner}.{name}" if owner else None
            if not name or not any(
                m == wanted if wanted else m.endswith(f".{name}") for m in known
            ):
                problems.append(f"{where}: no method {wanted or name} to blank there")
        elif op == "cut" and not edit.get("text"):
            problems.append(f"{where}: cut needs the exact text")
        elif op == "replace" and not edit.get("content"):
            problems.append(f"{where}: replace needs the file's content")
    for i, step in enumerate(steps):
        for path in step["files"]:
            if not inside(path):
                problems.append(f"steps[{i}] file {path} is outside the module's scope")
        hints = [squash(h) for h in step["hints"]]
        if len(set(hints)) != len(hints):
            problems.append(f"steps[{i}] hints are not three different hints")
        for j, check in enumerate(step["checks"]):
            if _RUN_WORDS.search(check):
                problems.append(f"steps[{i}].checks[{j}] needs the code run; judge by reading")
    if not problems and "fits" in inputs:
        problems += inputs["fits"](data)
    return problems


def card_of(task: C.Task) -> dict:
    """A task back in card form, as the example the model copies."""
    edits = []
    for e in task.edits:
        edit = {"op": e.op, "path": e.path, "step": e.step}
        for key, value in (("method", e.method), ("class", e.owner), ("todo", e.todo),
                           ("text", e.text)):  # fmt: skip
            if value:
                edit[key] = value
        if e.op == "replace":
            edit["content"] = "(the naive file's full text)"
        edits.append(edit)
    return {
        "title": task.title,
        "kind": task.kind,
        "brief": task.brief,
        "minutes": task.minutes,
        "teaches": list(task.teaches),
        "original_is_answer": True,
        "edits": edits,
        "steps": [
            {
                "title": s.title,
                "task": s.task,
                "files": list(s.files),
                "hints": list(s.hints),
                "checks": list(s.checks),
            }  # fmt: skip
            for s in task.steps
        ],
        "ask": list(task.ask),
    }


def inputs_for(project: C.Project, module: C.Module) -> dict:
    files = project.files()
    methods = {}
    for path in files:
        if module.in_scope(path) and path.endswith(".java"):
            methods[path] = [f"{m.owner}.{m.name}" for m in java.methods(project.read(path))]
    return {
        "scope": list(module.scope),
        "files": files,
        "methods": methods,
        "fits": lambda data: _fits(project, module, data),
    }


def _fits(project: C.Project, module: C.Module, data: dict) -> list[str]:
    """Whether the edits apply to a copy (a cut snippet that isn't there, say)."""
    try:
        build_card(project, module, "check", data)
    except (C.CatalogError, LookupError, FileNotFoundError, ValueError) as exc:
        return [f"the edits don't apply to the original: {exc}"]
    return []


def message_for(
    project: C.Project, module: C.Module, ask: str, example: C.Task, others: list[str]
) -> str:
    parts = [
        maps.render(project, module),
        "## The module's files (the original; edits apply to a copy)\n"
        + _module_text(project, module),
        "## An example task in this format, from the catalogue\n"
        + json.dumps(card_of(example), indent=1, ensure_ascii=False),
        "## Tasks this module already has\n" + "\n".join(f"- {t}" for t in others),
        f"## What he asked for\n{ask}",
    ]
    return "\n\n".join(parts)


def _module_text(project: C.Project, module: C.Module) -> str:
    out, used = [], 0
    for path in project.files():
        if not module.in_scope(path):
            continue
        text = project.read(path)
        if used + len(text) > MAX_MODULE_CHARS:
            out.append(f"=== {path} === (left out: the module is long)")
            continue
        used += len(text)
        out.append(f"=== {path} ===\n{text}")
    return "\n\n".join(out)


def closest_example(catalog: C.Catalog, module: C.Module, ask: str) -> C.Task:
    """The module's own task that shares most words with the ask, else any task of a kind
    the ask names, else the module's first."""
    from assistant.practice.service import _words

    words = _words(ask)
    pool = list(module.tasks) or catalog.tasks()

    def score(task: C.Task) -> int:
        return len(words & _words(" ".join([task.title, task.brief, *task.teaches, task.kind])))

    return max(pool, key=score)


def build_card(project: C.Project, module: C.Module, key: str, data: dict) -> C.Task:
    """The drafted card as a task, applied to a copy once to be sure it fits. Raises."""
    raw = {k: v for k, v in data.items() if k != "original_is_answer"}
    task = C.task_from_card(project, module.key, {**raw, "id": key})
    apply_edits(project, task)
    return task


# The job


async def _run_draft(job: Job, runtime: JobRuntime) -> dict:
    from assistant.practice.service import _CURRENT

    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM practice_drafts WHERE id = ? AND owner_id = ?",
            (job.payload["draft_id"], job.owner_id),
        ).fetchone()
    if row is None or row["state"] != "preparing":
        return {"gone": True}
    catalog = C.load(_CURRENT["root"])
    outcome = {"created_at": stamp(clock.now()), "state": "no_model", "problem": None}
    try:
        module = catalog.module(row["module_id"])
    except KeyError:
        outcome.update(state="rejected", problem="That module is no longer in the catalogue.")
        return outcome
    project = catalog.project(module.project_id)
    example = closest_example(catalog, module, row["ask"])
    message = message_for(project, module, row["ask"], example, [t.title for t in module.tasks])
    inputs = inputs_for(project, module)
    key = row["task_id"].rsplit(".", 1)[1]
    try:
        result = await call_policy(job, runtime, "practice_draft", message, inputs=inputs)
    except DomainError as refused:
        problems = (refused.details or {}).get("problems", []) or [refused.message]
        outcome.update(state="rejected", problem="; ".join(map(str, problems))[:2_000])
        return outcome
    if result is None:
        return outcome
    task = build_card(project, module, key, result.data)  # checked already, in "fits"
    outcome.update(
        state="ready",
        card=result.data,
        original_is_answer=bool(result.data.get("original_is_answer", True)),
        written_for=C.version(project, task),
    )
    return outcome


def _publish_draft(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        row = conn.execute(
            "SELECT state FROM practice_drafts WHERE id = ?", (job.payload["draft_id"],)
        ).fetchone()
        if row is None or row["state"] != "preparing":
            return
        conn.execute(
            "UPDATE practice_drafts SET state = ?, problem = ?, card_json = ?,"
            " original_is_answer = ?, written_for = ?, updated_at = ? WHERE id = ?",
            (
                result["state"], result["problem"],
                json.dumps(result["card"]) if "card" in result else None,
                int(result.get("original_is_answer", True)), result.get("written_for"),
                result["created_at"], job.payload["draft_id"],
            ),
        )  # fmt: skip

    return publish


register(DRAFT_JOB, Handler(run=_run_draft, publish=_publish_draft))
