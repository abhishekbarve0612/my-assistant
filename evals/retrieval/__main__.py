"""The retrieval test set (whole-app plan, phase 0): 30 questions over 30 sections.

`python -m evals.retrieval` loads the library into a throwaway data folder and reports how
often the expected section comes back first, in the top 5 (recall@5), and the mean
reciprocal rank. It calls no model and costs nothing. Embeddings are used when Ollama has
the model, as in the app; set ASSISTANT_EMBEDDINGS_MODEL=off to measure word search alone.
Run it before and after a retrieval change and keep the change only if the numbers hold.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evals.v3.retrieval import check

HERE = Path(__file__).parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--library", type=Path, default=HERE / "library")
    parser.add_argument("--questions", type=Path, default=HERE / "questions.toml")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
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


if __name__ == "__main__":
    sys.exit(main())
