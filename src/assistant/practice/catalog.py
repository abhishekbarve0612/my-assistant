"""The practice catalogue: projects written once, their module cards, and the tasks on each.

Layout, under the repo's practice/ folder:

    practice/<project>/project.json        title, summary, stack, how to build it
    practice/<project>/code/...            the original: complete, never changed by a task
    practice/<project>/modules/<id>.json   one card per module (scope, reading order, tasks)
    practice/<project>/variants/<task>/... replacement files a task swaps in (naive versions)

A task is a list of edits applied to a fresh copy of the original: blank a method's body
with a numbered TODO, remove a file he must write, cut a snippet, or replace a file with a
stored variant. Each task records the version of the original it was written for (a hash of
the files it touches), so `check` catches a task that no longer fits after the original
improves.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

KINDS = ("build", "refactor", "extend")
OPS = ("blank", "remove", "cut", "replace")
HINTS_PER_STEP = 3
MAX_STEPS = 8
MAX_CHECKS = 6  # a workshop review judges at most six checks
DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "practice"


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class Edit:
    op: str
    path: str
    step: int = 1
    method: str | None = None
    owner: str | None = None  # the class a method sits in, when the name is ambiguous
    nth: int = 1
    todo: str = ""
    text: str | None = None  # for cut: the exact snippet
    with_file: str | None = None  # for replace: a path under the project's variants/
    content: str | None = None  # for replace: the file's text, in a task the assistant wrote


@dataclass(frozen=True)
class Step:
    title: str
    task: str
    files: tuple[str, ...]
    hints: tuple[str, ...]
    checks: tuple[str, ...]


@dataclass(frozen=True)
class Task:
    id: str  # "<project>.<module>.<task>"
    key: str
    kind: str
    title: str
    brief: str
    minutes: int
    teaches: tuple[str, ...]
    edits: tuple[Edit, ...]
    steps: tuple[Step, ...]
    ask: tuple[str, ...]
    written_for: str
    project_id: str
    module_id: str


@dataclass(frozen=True)
class Module:
    id: str  # "<project>.<module>"
    key: str
    title: str
    summary: str
    scope: tuple[str, ...]  # path prefixes; reviews read only files under these
    reads_from: tuple[dict, ...]  # [{"path": ..., "why": ...}] read-only neighbours
    reading: tuple[str, ...]  # the order to read the module in
    shows: tuple[str, ...]
    left_out: tuple[str, ...]  # cases the module skips on purpose: next-step ideas
    tasks: tuple[Task, ...]
    project_id: str

    def in_scope(self, path: str) -> bool:
        return any(path == p or path.startswith(p.rstrip("/") + "/") for p in self.scope)


@dataclass(frozen=True)
class Project:
    id: str
    title: str
    summary: str
    stack: str
    build: str
    run: str
    root: Path
    modules: tuple[Module, ...] = field(default=())
    # map.json: what the code is about, its flows across modules, and the seams where
    # another design would fit (see maps.py).
    map: dict = field(default_factory=dict, hash=False, compare=False)

    @property
    def code(self) -> Path:
        return self.root / "code"

    def read(self, path: str) -> str:
        return (self.code / _safe(path)).read_text(encoding="utf-8")

    def has(self, path: str) -> bool:
        return (self.code / _safe(path)).is_file()

    def files(self) -> list[str]:
        return sorted(
            p.relative_to(self.code).as_posix()
            for p in self.code.rglob("*")
            if p.is_file() and not _ignored(p.relative_to(self.code).as_posix())
        )


@dataclass(frozen=True)
class Catalog:
    projects: tuple[Project, ...]

    def project(self, project_id: str) -> Project:
        for project in self.projects:
            if project.id == project_id:
                return project
        raise KeyError(project_id)

    def module(self, module_id: str) -> Module:
        for project in self.projects:
            for module in project.modules:
                if module.id == module_id:
                    return module
        raise KeyError(module_id)

    def task(self, task_id: str) -> Task:
        for task in self.tasks():
            if task.id == task_id:
                return task
        raise KeyError(task_id)

    def tasks(self) -> list[Task]:
        return [t for p in self.projects for m in p.modules for t in m.tasks]


IGNORED_PARTS = {"build", ".gradle", ".idea", "out", "target", "bin"}


def _ignored(rel: str) -> bool:
    return any(part in IGNORED_PARTS for part in rel.split("/")) or rel.endswith(".class")


def _safe(path: str) -> str:
    parts = Path(path).parts
    if not path or Path(path).is_absolute() or ".." in parts:
        raise CatalogError(f"not a project path: {path!r}")
    return path


@lru_cache(maxsize=4)
def load(root: Path = DEFAULT_ROOT) -> Catalog:
    """Read every project under root. Raises CatalogError on a malformed card."""
    projects = []
    for folder in sorted(p for p in Path(root).iterdir() if (p / "project.json").is_file()):
        projects.append(_project(folder))
    return Catalog(tuple(projects))


def _project(folder: Path) -> Project:
    meta = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    pid = meta["id"]
    shell = Project(
        id=pid,
        title=meta["title"],
        summary=meta["summary"],
        stack=meta["stack"],
        build=meta.get("build", ""),
        run=meta.get("run", ""),
        root=folder,
    )
    modules = []
    for key in meta["modules"]:
        card = json.loads((folder / "modules" / f"{key}.json").read_text(encoding="utf-8"))
        modules.append(_module(shell, key, card))
    mapped = folder / "map.json"
    extra = json.loads(mapped.read_text(encoding="utf-8")) if mapped.is_file() else {}
    return Project(**{**shell.__dict__, "modules": tuple(modules), "map": extra})


def _module(project: Project, key: str, card: dict) -> Module:
    mid = f"{project.id}.{key}"
    if card.get("id", key) != key:
        raise CatalogError(f"{mid}: card id {card.get('id')!r} doesn't match its file name")
    tasks = tuple(_task(project, key, t) for t in card.get("tasks", []))
    keys = [t.key for t in tasks]
    if len(set(keys)) != len(keys):
        raise CatalogError(f"{mid}: two tasks share an id")
    return Module(
        id=mid,
        key=key,
        title=card["title"],
        summary=card["summary"],
        scope=tuple(card["scope"]),
        reads_from=tuple(card.get("reads_from", [])),
        reading=tuple(card["reading"]),
        shows=tuple(card.get("shows", [])),
        left_out=tuple(card.get("left_out", [])),
        tasks=tasks,
        project_id=project.id,
    )


def _task(project: Project, module_key: str, raw: dict) -> Task:
    tid = f"{project.id}.{module_key}.{raw['id']}"
    if raw["kind"] not in KINDS:
        raise CatalogError(f"{tid}: kind must be one of {KINDS}")
    edits = []
    for e in raw["edits"]:
        if e["op"] not in OPS:
            raise CatalogError(f"{tid}: unknown edit {e['op']!r}")
        edits.append(
            Edit(
                op=e["op"],
                path=_safe(e["path"]),
                step=int(e.get("step", 1)),
                method=e.get("method"),
                owner=e.get("class"),
                nth=int(e.get("nth", 1)),
                todo=e.get("todo", ""),
                text=e.get("text"),
                with_file=e.get("with"),
                content=e.get("content"),
            )
        )
    steps = []
    for i, s in enumerate(raw["steps"], 1):
        hints, checks = tuple(s["hints"]), tuple(s["checks"])
        if len(hints) != HINTS_PER_STEP:
            raise CatalogError(f"{tid} step {i}: write exactly {HINTS_PER_STEP} hints")
        if not 1 <= len(checks) <= MAX_CHECKS:
            raise CatalogError(f"{tid} step {i}: write 1 to {MAX_CHECKS} review checks")
        steps.append(Step(s["title"], s["task"], tuple(s.get("files", [])), hints, checks))
    if not 1 <= len(steps) <= MAX_STEPS:
        raise CatalogError(f"{tid}: write 1 to {MAX_STEPS} steps")
    for edit in edits:
        if not 1 <= edit.step <= len(steps):
            raise CatalogError(f"{tid}: an edit names step {edit.step}, which doesn't exist")
    return Task(
        id=tid,
        key=raw["id"],
        kind=raw["kind"],
        title=raw["title"],
        brief=raw["brief"],
        minutes=int(raw.get("minutes", 45)),
        teaches=tuple(raw.get("teaches", [])),
        edits=tuple(edits),
        steps=tuple(steps),
        ask=tuple(raw.get("ask", [])),
        written_for=raw.get("written_for", ""),
        project_id=project.id,
        module_id=f"{project.id}.{module_key}",
    )


# The version a task was written for


def version(project: Project, task: Task) -> str:
    """A short hash of every original file the task touches or names, and of its variants."""
    paths = sorted({e.path for e in task.edits} | {f for s in task.steps for f in s.files})
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.encode())
        digest.update(b"\0")
        if project.has(path):
            digest.update(project.read(path).encode())
        digest.update(b"\0")
    for edit in task.edits:
        if edit.with_file:
            digest.update((project.root / "variants" / _safe(edit.with_file)).read_bytes())
        elif edit.content is not None:
            digest.update(edit.content.encode())
    return digest.hexdigest()[:12]


def check(catalog: Catalog) -> list[str]:
    """Every problem with the catalogue: stale tasks, edits that no longer apply, bad paths."""
    from assistant.practice.prepare import apply_edits

    problems = []
    for project in catalog.projects:
        for module in project.modules:
            for path in module.reading:
                if not project.has(path):
                    problems.append(f"{module.id}: reading list names missing {path}")
                elif not module.in_scope(path):
                    problems.append(f"{module.id}: {path} is in the reading list but not in scope")
            for item in module.reads_from:
                if not project.has(item["path"]):
                    problems.append(f"{module.id}: reads_from names missing {item['path']}")
            for task in module.tasks:
                current = version(project, task)
                if task.written_for != current:
                    problems.append(
                        f"{task.id}: written for {task.written_for or 'nothing'}, the original"
                        f" is now {current}; check the task still fits, then stamp it"
                    )
                for step in task.steps:
                    for path in step.files:
                        if not module.in_scope(path):
                            problems.append(f"{task.id}: step file {path} is outside the scope")
                try:
                    apply_edits(project, task)
                except (CatalogError, LookupError, FileNotFoundError, ValueError) as exc:
                    problems.append(f"{task.id}: {exc}")
    return problems


def stamp(root: Path = DEFAULT_ROOT) -> list[str]:
    """Write each task's current version into its card. Run after checking the tasks by hand."""
    load.cache_clear()
    catalog = load(root)
    changed = []
    for project in catalog.projects:
        for module in project.modules:
            card_path = project.root / "modules" / f"{module.key}.json"
            card = json.loads(card_path.read_text(encoding="utf-8"))
            for raw, task in zip(card.get("tasks", []), module.tasks, strict=True):
                current = version(project, task)
                if raw.get("written_for") != current:
                    raw["written_for"] = current
                    changed.append(task.id)
            text = json.dumps(card, indent=2, ensure_ascii=False) + "\n"
            if text != card_path.read_text(encoding="utf-8"):
                card_path.write_text(text, encoding="utf-8")
    load.cache_clear()
    return changed


def task_from_card(project: Project, module_key: str, raw: dict) -> Task:
    """A task from a card entry, such as one the assistant drafted. Raises CatalogError."""
    try:
        return _task(project, module_key, raw)
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, CatalogError):
            raise
        raise CatalogError(f"not a task card: {exc}") from exc
