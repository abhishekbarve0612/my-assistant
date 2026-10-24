"""The codebase map the assistant reads: what each module does, its files, who it uses and who
uses it, the flows across modules, and the seams where another design would fit.

Files, their one-line roles and the uses/used-by links are read from the code itself (the
first sentence of each class comment, and `import` lines), so they can't go stale; the flows
and seams are written by hand in `practice/<project>/map.json`.
"""

from __future__ import annotations

import re
from pathlib import Path

from assistant.practice.catalog import Module, Project

_DOC = re.compile(
    r"/\*\*(.*?)\*/\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:public\s+)?(?:final\s+|abstract\s+)*"
    r"(?:class|interface|enum|record)\s",
    re.S,
)
_IMPORT = re.compile(r"^import\s+([\w.]+);", re.M)


def module_of(project: Project, path: str) -> Module | None:
    for module in project.modules:
        if module.in_scope(path):
            return module
    return None


def role(text: str) -> str:
    """The first sentence of the class comment, or "" when there is none."""
    found = _DOC.search(text)
    if not found:
        return ""
    doc = " ".join(line.strip().lstrip("*").strip() for line in found.group(1).splitlines())
    doc = re.sub(r"\{@\w+\s+([^}]*)\}", r"\1", re.sub(r"<[^>]+>", "", doc)).strip()
    first = re.split(r"(?<=\.)\s", doc, maxsplit=1)[0]
    return first[:160]


_LINKS: dict[tuple[str, str], dict] = {}


def _links(project: Project) -> dict[str, dict[str, set[str]]]:
    """{module id: {"uses": {module ids}, "used_by": {module ids or "Main"}}}. The originals
    don't change while the app runs, so this is worked out once per project."""
    key = (str(project.root), project.id)
    if key not in _LINKS:
        _LINKS[key] = _work_out_links(project)
    return _LINKS[key]


def _work_out_links(project: Project) -> dict[str, dict[str, set[str]]]:
    package = _package(project)
    out = {m.id: {"uses": set(), "used_by": set()} for m in project.modules}
    for path in project.files():
        if not path.endswith(".java"):
            continue
        source = module_of(project, path)
        caller = source.id if source else Path(path).stem
        for name in _IMPORT.findall(project.read(path)):
            if not package or not name.startswith(package + "."):
                continue
            target = _module_for_package(project, name)
            if target is None or (source is not None and target.id == source.id):
                continue
            if source is not None:
                out[source.id]["uses"].add(target.id)
            out[target.id]["used_by"].add(caller)
    return out


def _package(project: Project) -> str:
    for path in project.files():
        if path.endswith(".java"):
            found = re.search(r"^package\s+([\w.]+);", project.read(path), re.M)
            if found:
                return ".".join(found.group(1).split(".")[:2])
    return ""


def _module_for_package(project: Project, name: str) -> Module | None:
    parts = name.split(".")
    for module in project.modules:
        if any(_package_of(prefix) and ".".join(parts[:-1]).startswith(_package_of(prefix))
               for prefix in module.scope):  # fmt: skip
            return module
    return None


def _package_of(prefix: str) -> str:
    """src/main/java/dev/bazaar/payments/ -> dev.bazaar.payments"""
    if "/java/" not in prefix or not prefix.endswith("/"):
        return ""
    return prefix.split("/java/", 1)[1].strip("/").replace("/", ".")


def plumbing(project: Project, module: Module) -> str:
    """One paragraph for a tutor chat: what the module uses, who uses it, the flows it's in."""
    links = _links(project)[module.id]
    short = {m.id: m.key for m in project.modules}
    uses = ", ".join(sorted(short[u] for u in links["uses"])) or "nothing else in the project"
    by = ", ".join(sorted(short.get(u, u) for u in links["used_by"])) or "nothing yet"
    names = {Path(p).stem for p in project.files() if module.in_scope(p) and p.endswith(".java")}
    flows = [
        f"{f['name']} ({f['steps']})"
        for f in project.map.get("flows", [])
        if names & set(re.findall(r"\w+", f["steps"]))
    ]
    text = f"Plumbing: {module.key} uses {uses} and is used by {by}."
    if flows:
        text += " Flows through it: " + "; ".join(flows[:3]) + "."
    return text


def render(project: Project, focus: Module | None = None) -> str:
    """The map as text. The focused module lists every file with its role; the others get a
    line each, so a task can lean on what's around it."""
    links = _links(project)
    short = {m.id: m.key for m in project.modules}
    lines = [f"# {project.title} ({project.stack})", project.map.get("about", project.summary), ""]
    lines.append("## Modules")
    for module in project.modules:
        uses = ", ".join(sorted(short[u] for u in links[module.id]["uses"])) or "nothing else"
        by = ", ".join(sorted(short.get(u, u) for u in links[module.id]["used_by"])) or "nobody"
        lines.append(
            f"- {module.key}: {module.summary} Shows: {', '.join(module.shows)}."
            f" Uses {uses}; used by {by}."
        )
    lines.append("")
    lines.append("## Flows")
    lines += [f"- {f['name']}: {f['steps']}" for f in project.map.get("flows", [])]
    if focus is not None:
        lines += ["", f"## {focus.title} ({', '.join(focus.scope)})"]
        for path in project.files():
            if focus.in_scope(path):
                lines.append(f"- {path}: {role(project.read(path)) or '(no comment)'}")
        if focus.reads_from:
            lines.append("Reads from elsewhere: " + "; ".join(
                f"{r['path']} ({r.get('why', '')})" for r in focus.reads_from
            ))  # fmt: skip
        if focus.left_out:
            lines.append("Left out on purpose: " + "; ".join(focus.left_out))
    seams = [s for s in project.map.get("seams", []) if focus is None or s["module"] == focus.key]
    if seams:
        lines += ["", "## Seams (where another design fits)"]
        lines += [
            f"- {s['module']}: now {s['now']}. Could be: {'; '.join(s['could_be'])}." for s in seams
        ]
    return "\n".join(lines)
