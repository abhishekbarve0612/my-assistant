"""Retrieval check (V3 task G1): does the right note come back for a learner's question?

`python -m evals.v3.retrieval` loads a small library of notes into a throwaway data folder,
asks each question in questions.toml, and reports how often the expected section is the first
hit and in the top three. It calls no model and costs nothing.

The numbers decide whether V4 needs embeddings: they are proposed only if this shows a real
gap, mostly on questions phrased differently from the notes. Point `--library` and
`--questions` at his own notes and questions to measure his library instead.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import tomllib
import uuid
from pathlib import Path

HERE = Path(__file__).parent


def check(
    library: Path = HERE / "library", questions: Path = HERE / "questions.toml", k: int = 3
) -> dict:
    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.sources.models import SourceInput

    asked = tomllib.loads(questions.read_text("utf-8"))["questions"]
    with tempfile.TemporaryDirectory() as data_dir:
        app = create_app(Settings(data_dir=Path(data_dir), allowed_hosts=["testserver"]))
        services = app.state.services
        ctx = services.identity.local_context()
        workspace = services.workspaces.create(ctx, "Retrieval check", "rc-ws")["id"]
        names = {}
        for path in sorted(library.glob("*.md")):
            made = services.sources.ingest(
                ctx, workspace, SourceInput("markdown", path.name, path.read_bytes()),
                uuid.uuid4().hex,
            )  # fmt: skip
            names[made.source_id] = path.name
        rows = []
        for item in asked:
            hits = services.retrieval.search(ctx, workspace, item["q"], k)
            found = [(names.get(h.source_id), h.heading) for h in hits]
            want = item["source"]
            rank = next((i for i, (name, _) in enumerate(found) if name == want), None)
            section = next(
                (i for i, (name, heading) in enumerate(found)
                 if name == want and item.get("heading", "") in (heading or "")),
                None,
            )  # fmt: skip
            rows.append({"q": item["q"], "want": want, "rank": rank, "section_rank": section,
                         "got": [f"{n} · {h}" for n, h in found]})  # fmt: skip
    total = len(rows)

    def share(test) -> float:
        return round(sum(1 for r in rows if test(r)) / total, 3) if total else 0.0

    return {
        "questions": total,
        "note_top1": share(lambda r: r["rank"] == 0),
        "section_top1": share(lambda r: r["section_rank"] == 0),
        "section_top3": share(lambda r: r["section_rank"] is not None and r["section_rank"] < 3),
        "section_topk": share(lambda r: r["section_rank"] is not None),
        "mrr": round(
            sum(1 / (r["section_rank"] + 1) for r in rows if r["section_rank"] is not None) / total,
            3,
        )
        if total
        else 0.0,  # fmt: skip
        "misses": [r for r in rows if r["section_rank"] != 0],
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--library", type=Path, default=HERE / "library")
    parser.add_argument("--questions", type=Path, default=HERE / "questions.toml")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = check(args.library, args.questions)
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print(f"Questions: {report['questions']}")
    print(f"Right note first:       {report['note_top1']:.0%}")
    print(f"Right section first:    {report['section_top1']:.0%}")
    print(f"Right section in top 3: {report['section_top3']:.0%}")
    for miss in report["misses"]:
        print(f"  not first: {miss['q']!r} (wanted {miss['want']}; got {miss['got']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
