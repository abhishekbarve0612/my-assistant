"""The notes check set: make a note from each source in a folder and measure it.

`python -m assistant notes-check` runs it in a throwaway data folder, so nothing touches the
owner's library. Without `--live` the notes are made without a model (the extractive path);
with `--live` they are made by the configured models, within `--budget` dollars.

Per note it records what the engine did (points read, sections, the teacher's marks) and
checks what must always hold: every citation resolves, every cited quote is word for word in
its source, the marks stay within their limits, every section ends with a check, and the
other forms (printed page, sheet, Anki deck, listen script) can be made. Each note's page is
written next to the report for reading.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
import uuid
from collections import Counter
from pathlib import Path

from assistant.agent import jobs as agent_jobs
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.library.preview import standard_page
from assistant.notes import forms, render, spec
from assistant.sources.models import SourceInput

KINDS = {".md": "markdown", ".html": "html", ".htm": "html", ".pdf": "pdf", ".txt": "text"}
DEFAULT_SET = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "notes" / "set"


def measure(built: dict, chunks: dict[tuple[str, str], str]) -> dict:
    """What the note holds, and every rule it breaks."""
    note, points = built["spec"], built["points"]
    blocks = [b for s in note["sections"] for b in s["blocks"]]
    kinds = Counter(b["type"] for b in blocks)
    text = json.dumps(note, ensure_ascii=False)
    problems = []
    for pid in set(spec.CITE.findall(text)):
        point = points.get(pid)
        if point is None:
            problems.append(f"{pid} is cited but not kept")
            continue
        source = chunks.get((point["source_id"], point["location_id"]), "")
        if not spec.quote_found(point["quote"], source):
            problems.append(f"{pid} quote is not word for word in its source")
    quotes = {pid: p["quote"] for pid, p in points.items()}
    for s, section in enumerate(note["sections"]):
        problems += spec.blocks_problems(section["blocks"], set(points), quotes, f"s{s}.")
    for name, make in (("print", forms.print_page), ("sheet", forms.sheet),
                       ("anki", forms.anki), ("listen", forms.listen)):  # fmt: skip
        try:
            if not make(built):
                problems.append(f"{name} form is empty")
        except Exception as exc:  # noqa: BLE001 - a broken form is a finding, not a crash
            problems.append(f"{name} form failed: {exc}")
    return {
        "made_by": built["report"].get("made_by"),
        "title": note["title"],
        "sections": len(note["sections"]),
        "points": built["report"].get("points"),
        "cited": built["report"].get("cited"),
        "left_out": len(built["report"].get("left_out", [])),
        "highlights": len(spec.MARK.findall(text)),
        "blocks": dict(sorted(kinds.items())),
        "cards": len(forms.cards(note)),
        "problems": problems,
    }


async def _drain(services) -> None:
    while await run_once(services.jobs, HANDLERS, "notes-check"):
        pass


def run(folder: Path, out: Path, *, live: bool = False, budget_usd: float = 2.0) -> list[dict]:
    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.usage.service import BudgetService

    out.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in KINDS)
    results = []
    with tempfile.TemporaryDirectory() as data:
        app = create_app(Settings(data_dir=Path(data)))
        services = app.state.services
        if not live:
            agent_jobs.configure({}, Path(data))
        elif agent_jobs.live_model("conversation") is None:
            raise SystemExit("No live model is configured; set one up or run without --live.")
        ctx = services.identity.local_context()
        if live:
            micro = int(budget_usd * 1_000_000)
            BudgetService(app.state.db, app.state.clock).set_limits(
                ctx, session_microusd=micro, day_microusd=micro, request_id="notes-check"
            )
        workspace = services.workspaces.create(ctx, "Notes check", "notes-check")["id"]
        for path in files:
            row = {"file": path.name}
            try:
                source = services.sources.ingest(
                    ctx, workspace, SourceInput(KINDS[path.suffix.lower()], path.name,
                                                path.read_bytes()), uuid.uuid4().hex,
                )  # fmt: skip
                job = services.notes.make(ctx, workspace, [source.source_id], uuid.uuid4().hex)
                asyncio.run(_drain(services))
                done = services.jobs.get(ctx, job.id)
                if done.state != "succeeded":
                    row["problems"] = [f"job {done.state}: {done.error}"]
                    results.append(row)
                    continue
                built = services.notes.build(ctx, done.result["note_id"])
                with app.state.db.read() as conn:
                    chunks = {
                        (r["source_id"], r["location_id"]): r["text"]
                        for r in conn.execute(
                            "SELECT source_id, location_id, text FROM source_chunks"
                            " WHERE source_id = ?",
                            (source.source_id,),
                        )
                    }
                row.update(measure(built, chunks))
                page = render.render(built["spec"], built["points"], built["report"])
                (out / f"{path.stem}.html").write_text(standard_page(built["spec"]["title"], page))
            except Exception as exc:  # noqa: BLE001 - report every source, even a failing one
                row["problems"] = [f"{type(exc).__name__}: {exc}"]
            results.append(row)
    (out / "report.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n")
    (out / "report.md").write_text(table(results, live))
    return results


def table(results: list[dict], live: bool) -> str:
    lines = [
        f"# Notes check ({'live models' if live else 'no model: extractive'})",
        "",
        "| Source | Sections | Points | Cited | Marks | Figures | Stickies | Checks | Cards"
        " | Problems |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        b = r.get("blocks", {})
        lines.append(
            f"| {r['file']} | {r.get('sections', '-')} | {r.get('points', '-')}"
            f" | {r.get('cited', '-')} | {r.get('highlights', '-')} | {b.get('figure', 0)}"
            f" | {b.get('sticky', 0)} | {b.get('check', 0)} | {r.get('cards', '-')}"
            f" | {len(r.get('problems', [])) or 'none'} |"
        )
    found = [(r["file"], p) for r in results for p in r.get("problems", [])]
    if found:
        lines += ["", "## Problems", ""] + [f"- {f}: {p}" for f, p in found]
    return "\n".join(lines) + "\n"
