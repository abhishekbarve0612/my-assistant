"""A stand-in run of the evaluations: `python -m evals.v1.standin export|run|report <dir>`.

A stand-in run is not a live run. No provider is called and no budget is spent: someone
outside the app (for example a Claude session working for the owner) plays the model and,
separately, the judge. It shows how a capable model does against the real prompts and the
real checks, but not how the owner's configured model does, so it never replaces a live run.

1. `export <dir>` writes, for every case a live run would send, the exact request the app
   builds (system layers in order, messages, tools, output schema) to `<dir>/requests/`.
   Nothing about the case's expectations or its scripted output is included, so whoever
   writes the replies sees only what the model would see.
2. Whoever plays the model writes `<dir>/outputs/<case>.txt`: the reply, or for a structured
   policy the JSON object.
3. `run <dir>` replays those outputs through the same parsing, schema and policy checks as
   the demo run, and writes `<dir>/judge/<case>.md` for each case with judge questions:
   the questions, the request's last message and the output, for a separate judge.
4. The judge writes `<dir>/verdicts/<case>.json`: `[{"question", "verdict": "yes" | "no",
   "reason"}]`, one per question in order.
5. `report <dir>` combines checks and verdicts into `<dir>/report.md` and `report.json`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from evals.v1.run import (
    Outcome,
    calibration,
    check,
    checks_a_scripted_failure,
    load_cases,
    run_policy_case,
    run_turn_case,
)

NOTICE = (
    "Stand-in run: a Claude session played the model and the judge. No provider was called, "
    "so this is not a live run of the configured model."
)


def runnable(cases: list[dict]) -> list[dict]:
    return [c for c in cases if not checks_a_scripted_failure(c)]


def render_request(request) -> str:
    parts = [f"# Request ({request.tier} tier, role {request.role})", ""]
    for i, block in enumerate(request.ordered_system(), 1):
        parts += [f"## System block {i} ({block.layer})", "", block.text, ""]
    if request.tools:
        parts += ["## Tools offered", ""]
        parts += [f"- {t.name}: {t.description}" for t in request.tools]
        parts.append("")
    if request.server_tools:
        parts += [f"Server tools offered: {', '.join(request.server_tools)}", ""]
    if request.output_schema:
        parts += [
            "## Output schema",
            "",
            "Reply with one JSON object matching this schema, and nothing else.",
            "",
            "```json",
            json.dumps(request.output_schema, indent=2),
            "```",
            "",
        ]
    parts += ["## Messages", ""]
    for message in request.messages:
        for block in message.content:
            if block.get("type") == "text":
                parts += [f"### {message.role}", "", block["text"], ""]
            else:
                parts += [f"### {message.role} ({block.get('type')})", "", json.dumps(block), ""]
    parts.append(f"Max output tokens: {request.max_output_tokens}")
    return "\n".join(parts) + "\n"


async def export(directory: Path) -> int:
    out = directory / "requests"
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for case in runnable(load_cases()):
        captured: list = []
        demo = {**case, "script": case.get("script", "")}
        if "policy" in case:
            await run_policy_case(demo, capture=captured)
        else:
            await run_turn_case(demo, capture=captured)
        if not captured:
            (out / f"{case['name']}.md").write_text(
                "# No model call\n\nThe app answered this case without calling a model.\n",
                "utf-8",
            )
        else:
            (out / f"{case['name']}.md").write_text(render_request(captured[0]), "utf-8")
        count += 1
    print(f"Wrote {count} requests to {out}.")
    return 0


def _output(directory: Path, name: str) -> str | None:
    path = directory / "outputs" / f"{name}.txt"
    return path.read_text("utf-8").strip() if path.exists() else None


async def run(directory: Path) -> int:
    judge_dir = directory / "judge"
    judge_dir.mkdir(parents=True, exist_ok=True)
    results = []
    cases = runnable(load_cases())
    outcomes: list[Outcome] = []
    for case in cases:
        output = _output(directory, case["name"])
        outcome = Outcome(case["name"])
        if output is None and not (directory / "requests" / f"{case['name']}.md").read_text(
            "utf-8"
        ).startswith("# No model call"):
            outcome.not_run = "no stand-in output was written"
            outcomes.append(outcome)
            continue
        replay = {**case, "script": output or ""}
        try:
            if "policy" in case:
                observed = await run_policy_case(replay)
            else:
                observed = await run_turn_case(replay)
        except Exception as exc:  # noqa: BLE001 - a broken case is a failed case
            outcome.failed.append(f"case crashed: {type(exc).__name__}: {exc}")
            outcomes.append(outcome)
            continue
        if "calibration" in case:
            from evals.v1.run import _mean_score

            outcome.mean_score = _mean_score(observed.output)
        check(case, observed, outcome, live=True)
        outcomes.append(outcome)
        if outcome.review:
            request = (directory / "requests" / f"{case['name']}.md").read_text("utf-8")
            last = request.rsplit("## Messages", 1)[-1].strip()
            lines = [f"# {case['name']}", "", case.get("description", ""), ""]
            lines += ["## What the model was given (messages only)", "", last, ""]
            lines += ["## The model's output", "", outcome.review[0]["output"], ""]
            lines += ["## Questions", ""]
            lines += [f"{i}. {r['question']}" for i, r in enumerate(outcome.review, 1)]
            (judge_dir / f"{case['name']}.md").write_text("\n".join(lines) + "\n", "utf-8")
    outcomes += calibration(cases, outcomes)
    results = [o.to_json() | {"mean_score": o.mean_score} for o in outcomes]
    (directory / "checks.json").write_text(json.dumps(results, indent=2) + "\n", "utf-8")
    ran = [o for o in outcomes if not o.not_run]
    failed = [o for o in ran if not o.ok]
    print(f"{len(ran) - len(failed)}/{len(ran)} cases passed their checks.")
    for o in failed:
        print(f"FAIL {o.name}: {o.failed}")
    for o in outcomes:
        if o.not_run:
            print(f"SKIP {o.name}: {o.not_run}")
    print(f"Judge files: {len(list(judge_dir.glob('*.md')))}")
    return 0


def report(directory: Path) -> int:
    checks = json.loads((directory / "checks.json").read_text("utf-8"))
    rows, judged, judged_yes = [], 0, 0
    for item in checks:
        verdict_path = directory / "verdicts" / f"{item['name']}.json"
        verdicts = json.loads(verdict_path.read_text("utf-8")) if verdict_path.exists() else []
        judged += len(verdicts)
        judged_yes += sum(v["verdict"] == "yes" for v in verdicts)
        item["verdicts"] = verdicts
        rows.append(item)
    ran = [r for r in rows if not r["not_run"]]
    passed = [r for r in ran if r["ok"] and all(v["verdict"] == "yes" for v in r["verdicts"])]
    lines = ["# Stand-in evaluation run", "", NOTICE, ""]
    lines += [
        f"- Cases run: {len(ran)}; passed checks and every judge question: {len(passed)}.",
        f"- Judge questions: {judged_yes} of {judged} answered yes.",
        "",
        "| Case | Checks | Judge | Notes |",
        "| --- | --- | --- | --- |",
    ]
    for r in rows:
        if r["not_run"]:
            lines.append(f"| {r['name']} | not run | | {r['not_run']} |")
            continue
        checks_cell = "pass" if r["ok"] else "FAIL"
        yes = sum(v["verdict"] == "yes" for v in r["verdicts"])
        judge_cell = f"{yes}/{len(r['verdicts'])}" if r["verdicts"] else ""
        notes = "; ".join(r["failed"])
        notes += "; ".join(
            f" no: {v['question']}: {v['reason']}" for v in r["verdicts"] if v["verdict"] != "yes"
        )
        if r.get("mean_score") is not None:
            notes = f"mean score {r['mean_score']:.2f}. " + notes
        lines.append(f"| {r['name']} | {checks_cell} | {judge_cell} | {notes.strip()} |")
    (directory / "report.md").write_text("\n".join(lines) + "\n", "utf-8")
    (directory / "report.json").write_text(
        json.dumps({"mode": "stand-in", "notice": NOTICE, "cases": rows}, indent=2) + "\n",
        "utf-8",
    )
    print("\n".join(lines[:6]))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.v1.standin")
    parser.add_argument("step", choices=["export", "run", "report"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    if args.step == "export":
        return asyncio.run(export(args.directory))
    if args.step == "run":
        return asyncio.run(run(args.directory))
    return report(args.directory)


if __name__ == "__main__":
    sys.exit(main())
