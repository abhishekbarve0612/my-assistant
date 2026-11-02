"""The retrieval test set (whole-app plan, phase 0): 30 questions over 30 sections.

`python -m evals.retrieval` loads the library into a throwaway data folder and reports how
often the expected section comes back first, in the top 5 (recall@5), and the mean
reciprocal rank. It calls no model and costs nothing. Embeddings are used when Ollama has
the model, as in the app; set ASSISTANT_EMBEDDINGS_MODEL=off to measure word search alone.
Run it before and after a retrieval change and keep the change only if the numbers hold.

`--hard` runs the harder set (evals/retrieval/hard.py, memory research R13): 122 questions
among about 2,000 distractor sections. `--compare NAME:VAR=VALUE[,VAR=VALUE] ...` runs the
hard set once per setting, each in its own process, and prints them side by side, e.g.

    python -m evals.retrieval --compare \
        "nomic:ASSISTANT_EMBEDDINGS_MODEL=nomic-embed-text" \
        "qwen:ASSISTANT_EMBEDDINGS_MODEL=qwen3-embedding:0.6b" \
        "qwen+rerank:ASSISTANT_EMBEDDINGS_MODEL=qwen3-embedding:0.6b,ASSISTANT_RERANKER_URL=http://127.0.0.1:8012"

Keep a new model or the reranker only if it wins here (memory research D6).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from evals.v3.retrieval import check

HERE = Path(__file__).parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--library", type=Path, default=HERE / "library")
    parser.add_argument("--questions", type=Path, default=HERE / "questions.toml")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--hard", action="store_true", help="the harder set with distractors")
    parser.add_argument("--compare", nargs="+", metavar="NAME:VAR=VALUE", default=None)
    args = parser.parse_args(argv)
    if args.compare:
        return compare(args.compare)
    if args.hard:
        from evals.retrieval.hard import check_hard

        report = check_hard(args.library)
        if args.json:
            print(json.dumps(report, indent=2))
            return 0
        print_hard(report)
        return 0
    report = check(args.library, args.questions, k=5)
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print(f"Questions: {report['questions']}")
    print(f"Right section first:     {report['section_top1']:.0%}")
    print(f"Right section in top 5:  {report['section_topk']:.0%}")
    print(f"Mean reciprocal rank:    {report['mrr']:.2f}")
    for miss in report["misses"]:
        print(f"  not first: {miss['q']!r} (wanted {miss['want']}; got {miss['got'][:3]})")
    return 0


def print_hard(report: dict) -> None:
    for name, stats in [("overall", report["overall"]), *report["groups"].items()]:
        print(f"{name:>11}: " + ", ".join(f"{k} {v}" for k, v in stats.items()))
    for miss in report["misses"][:20]:
        print(f"  not first: {miss['q']!r} (got {miss['got']})")
    for wrong in report["false_confidence"]:
        print(f"  not covered, but a strong match: {wrong['q']!r} (got {wrong['got']})")


def compare(settings: list[str]) -> int:
    reports = {}
    for setting in settings:
        name, _, pairs = setting.partition(":")
        env = dict(os.environ)
        for pair in filter(None, pairs.split(",")):
            key, _, value = pair.partition("=")
            env[key.strip()] = value.strip()
        done = subprocess.run(
            [sys.executable, "-m", "evals.retrieval", "--hard", "--json"],
            env=env, capture_output=True, text=True, check=False,
        )  # fmt: skip
        if done.returncode != 0:
            print(f"{name}: failed\n{done.stderr[-2000:]}")
            return 1
        reports[name] = json.loads(done.stdout)
    rows = ["overall", *next(iter(reports.values()))["groups"]]
    print("group".ljust(12) + "".join(n[:22].ljust(24) for n in reports))
    for row in rows:
        cells = []
        for report in reports.values():
            stats = report["overall"] if row == "overall" else report["groups"].get(row, {})
            if "said_not_covered" in stats:
                cells.append(f"not covered {stats['said_not_covered']:.0%}")
            else:
                cells.append(f"top1 {stats.get('top1', 0):.0%} mrr {stats.get('mrr', 0):.2f}")
        print(row.ljust(12) + "".join(c.ljust(24) for c in cells))
    return 0


if __name__ == "__main__":
    sys.exit(main())
