"""Making a starter: copy the original, apply the task's edits, write TASK.md, commit.

The original is only ever read. Edits are applied to an in-memory copy of the files they
touch, so `check` can try every task without writing anything, and the hidden reference for
each step (what was taken out) falls out of the same pass.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from assistant.practice import java
from assistant.practice.catalog import (
    CatalogError,
    Module,
    Project,
    Task,
    _ignored,
    _safe,
    version,
)

TASK_FILE = "TASK.md"
MARKER = ".practice.json"


@dataclass(frozen=True)
class Starter:
    """What a task's edits produce: changed files (None = removed) and each step's reference."""

    files: dict[str, str | None]
    references: dict[int, str]  # step number -> the original code that step asks him to write
    removed: tuple[str, ...]


def apply_edits(project: Project, task: Task) -> Starter:
    files: dict[str, str | None] = {}
    taken: dict[int, list[str]] = {}

    def current(path: str) -> str:
        if path in files:
            if files[path] is None:
                raise CatalogError(f"{path} was already removed by an earlier edit")
            return files[path]  # type: ignore[return-value]
        if not project.has(path):
            raise FileNotFoundError(f"{path} is not in the original")
        return project.read(path)

    for edit in task.edits:
        tag = f"TODO step {edit.step}"
        if edit.op == "blank":
            if not edit.method:
                raise CatalogError(f"blank needs a method ({edit.path})")
            source = current(edit.path)
            method = java.find(source, edit.method, edit.owner, edit.nth)
            original = method.text(source)
            todo = [f"TODO(step {edit.step}): {line}" if i == 0 else line
                    for i, line in enumerate(_lines(edit.todo or "write this method"))]  # fmt: skip
            files[edit.path] = java.blank(source, method, todo, tag)
            taken.setdefault(edit.step, []).append(_fenced(edit.path, _dedent(original)))
        elif edit.op == "remove":
            original = current(edit.path)
            files[edit.path] = None
            taken.setdefault(edit.step, []).append(_fenced(edit.path, original))
        elif edit.op == "cut":
            source = current(edit.path)
            if not edit.text or source.count(edit.text) != 1:
                raise CatalogError(f"cut text must appear exactly once in {edit.path}")
            indent = _indent_before(source, source.index(edit.text))
            comment = "\n".join(
                f"{indent}// TODO(step {edit.step}): {line}" if i == 0 else f"{indent}// {line}"
                for i, line in enumerate(_lines(edit.todo or "write this part"))
            )
            files[edit.path] = source.replace(edit.text, comment.lstrip(), 1)
            taken.setdefault(edit.step, []).append(_fenced(edit.path, _dedent(edit.text)))
        elif edit.op == "replace":
            if edit.content is not None:
                text = edit.content
            elif edit.with_file:
                variant = project.root / "variants" / _safe(edit.with_file)
                if not variant.is_file():
                    raise FileNotFoundError(f"variant {edit.with_file} is missing")
                text = variant.read_text(encoding="utf-8")
            else:
                raise CatalogError(f"replace needs a `with` file or its content ({edit.path})")
            if project.has(edit.path) and edit.path not in files:
                taken.setdefault(edit.step, []).append(_fenced(edit.path, project.read(edit.path)))
            files[edit.path] = text
    references = {step: "\n\n".join(parts) for step, parts in taken.items()}
    removed = tuple(path for path, text in files.items() if text is None)
    return Starter(files, references, removed)


def prepare(project: Project, module: Module, task: Task, base: Path, today: date) -> Path:
    """Copy the original to a new folder under base, apply the task, and commit it."""
    starter = apply_edits(project, task)
    base.mkdir(parents=True, exist_ok=True)
    name = f"{today.isoformat()}-{project.id}-{module.key}-{task.key}"
    dest = base / name
    n = 2
    while dest.exists():
        dest = base / f"{name}-{n}"
        n += 1
    shutil.copytree(
        project.code,
        dest,
        ignore=lambda folder, names: [
            item
            for item in names
            if _ignored((Path(folder) / item).relative_to(project.code).as_posix())
        ],
    )
    for path, text in starter.files.items():
        target = dest / path
        if text is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    (dest / TASK_FILE).write_text(task_markdown(project, module, task, starter), encoding="utf-8")
    marker = {"task": task.id, "written_for": version(project, task), "title": task.title}
    (dest / MARKER).write_text(json.dumps(marker, indent=2) + "\n", encoding="utf-8")
    _commit(dest, f"Starter: {task.title}")
    return dest


def task_markdown(project: Project, module: Module, task: Task, starter: Starter) -> str:
    lines = [
        f"# {task.title}",
        "",
        f"{project.title} · {module.title} · about {task.minutes} minutes",
        "",
        task.brief,
        "",
        "## Where you're working",
        "",
        f"Only the **{module.title}** module. Everything else in {project.title} is there so the"
        " code makes sense; you don't need to read it or change it.",
        "",
    ]
    lines += [f"- `{p}`" for p in module.scope]
    if module.reads_from:
        lines += [
            "",
            "It uses these from other modules (read them if you like, don't change them):",
            "",
        ]
        lines += [f"- `{r['path']}`: {r.get('why', '')}".rstrip(": ") for r in module.reads_from]
    lines += ["", "## Read first, in this order", ""]
    lines += [f"{i}. `{p}`" for i, p in enumerate(module.reading, 1)]
    lines += ["", "## Steps", ""]
    for i, step in enumerate(task.steps, 1):
        lines.append(f"### Step {i}: {step.title}")
        lines += ["", step.task, ""]
        if step.files:
            lines += ["Files:", ""]
            for path in step.files:
                note = " (create it)" if path in starter.removed else ""
                lines.append(f"- `{path}`{note}")
            lines.append("")
        lines.append(f"Look for `TODO(step {i})` in the code.")
        lines.append("")
    if module.left_out:
        lines += ["## Left out on purpose", "",
                  "These aren't part of the task. They make good next steps:", ""]  # fmt: skip
        lines += [f"- {item}" for item in module.left_out]
        lines.append("")
    lines += [
        "## How it's judged",
        "",
        "By reading, like an interviewer would: does the design make sense, and does it connect"
        " to the classes around it? Nothing is run or tested, and it needn't compile. A stub is"
        ' fine where the detail isn\'t the point (`return "charged via Razorpay";`). There'
        " are many right answers.",
        "",
        "## When you're stuck",
        "",
        "Ask the assistant for a hint: a nudge first, then a pointer, then a worked step.",
        "",
    ]
    if project.build:
        lines += [
            f"To compile, if you want to: `{project.build}`"
            + (f" · to run: `{project.run}`" if project.run else ""),
            "",
        ]
    return "\n".join(lines)


def _commit(dest: Path, message: str) -> None:
    """A git repo with one starter commit, so `git diff` shows exactly what he wrote."""
    git = shutil.which("git")
    if git is None:
        return
    who = ["-c", "user.name=Practice", "-c", "user.email=practice@localhost"]
    try:
        subprocess.run([git, "init", "-q"], cwd=dest, check=True, timeout=30)
        subprocess.run([git, "add", "-A"], cwd=dest, check=True, timeout=30)
        subprocess.run([git, *who, "commit", "-q", "-m", message], cwd=dest, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass  # the folder is still usable without history


def _lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.strip().splitlines()] or [""]


def _fenced(path: str, code: str) -> str:
    lang = "java" if path.endswith(".java") else ""
    return f"{path}\n```{lang}\n{code.rstrip()}\n```"


def _indent_before(source: str, pos: int) -> str:
    line_start = source.rfind("\n", 0, pos) + 1
    head = source[line_start:pos]
    return head if not head.strip() else ""


def _dedent(code: str) -> str:
    import textwrap

    return textwrap.dedent(code)
