"""The harder retrieval check (memory research R13).

The same 30 sections as the first set, hidden among about 2,000 distractor sections, asked
122 ways: paraphrased, in Hinglish, in two words or with a typo, as a follow-up to an earlier
question, and 26 questions the library doesn't cover at all. Questions go through the same
path a chat turn uses (agent/context.py): topic words for the word search, the standalone
question for the search by meaning.

It reports, per group and overall: right section first, in the top 5, mean reciprocal rank,
and for the "none" group how often every hit came back marked weak (the assistant then says
the material doesn't cover it). No model is called; with Ollama running, meaning search is on
as in the app. Run `python -m evals.retrieval --hard --compare ...` to compare settings.
"""

from __future__ import annotations

import tempfile
import tomllib
import uuid
from pathlib import Path

from evals.retrieval import distractors

HERE = Path(__file__).parent
K = 5


def check_hard(
    library: Path = HERE / "library",
    questions: Path = HERE / "hard.toml",
    *,
    with_distractors: bool = True,
) -> dict:
    from assistant.agent.context import prefetch_words, standalone
    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.retrieval import embeddings
    from assistant.sources.models import SourceInput

    asked = tomllib.loads(questions.read_text("utf-8"))["questions"]
    with tempfile.TemporaryDirectory() as data_dir:
        app = create_app(Settings(data_dir=Path(data_dir), allowed_hosts=["testserver"]))
        services = app.state.services
        ctx = services.identity.local_context()
        workspace = services.workspaces.create(ctx, "Retrieval check", "rc-ws")["id"]
        files = sorted(library.glob("*.md"))
        if with_distractors:
            files += distractors.write(Path(data_dir) / "distractors")
        names = {}
        for path in files:
            made = services.sources.ingest(
                ctx, workspace, SourceInput("markdown", path.name, path.read_bytes()),
                uuid.uuid4().hex,
            )  # fmt: skip
            names[made.source_id] = path.name
        embedder = embeddings.current()
        if embedder is not None:
            while embeddings.index_some(services.retrieval.db, services.retrieval.clock,
                                        embedder, limit=64):  # fmt: skip
                pass
        rows = []
        for item in asked:
            earlier = item.get("earlier", "")
            words = prefetch_words(item["q"], earlier)
            chunks = []
            if words:
                chunks = services.retrieval.context_chunks(
                    ctx, workspace, " ".join(words), limit=K,
                    meaning_query=standalone(item["q"], earlier),
                )  # fmt: skip
            found = [(names.get(c["source_id"]), c.get("heading") or "") for c in chunks]
            want = item.get("source")
            section = None
            if want:
                section = next(
                    (i for i, (name, heading) in enumerate(found)
                     if name == want and item["heading"] in heading),
                    None,
                )  # fmt: skip
            rows.append({
                "q": item["q"], "group": item["group"], "want": want, "section_rank": section,
                "all_weak": all(c.get("weak") for c in chunks),
                "got": [f"{n} · {h}" for n, h in found[:3]],
            })  # fmt: skip
    return summarise(rows)


def summarise(rows: list[dict]) -> dict:
    def stats(group_rows: list[dict]) -> dict:
        total = len(group_rows)
        if not total:
            return {}
        if group_rows[0]["group"] == "none":
            return {"questions": total,
                    "said_not_covered": round(sum(r["all_weak"] for r in group_rows) / total, 3)}
        ranks = [r["section_rank"] for r in group_rows]
        return {
            "questions": total,
            "top1": round(sum(1 for r in ranks if r == 0) / total, 3),
            f"top{K}": round(sum(1 for r in ranks if r is not None) / total, 3),
            "mrr": round(sum(1 / (r + 1) for r in ranks if r is not None) / total, 3),
        }

    groups = sorted({r["group"] for r in rows})
    answerable = [r for r in rows if r["group"] != "none"]
    return {
        "overall": stats(answerable),
        "groups": {g: stats([r for r in rows if r["group"] == g]) for g in groups},
        "misses": [r for r in answerable if r["section_rank"] != 0],
        "false_confidence": [r for r in rows if r["group"] == "none" and not r["all_weak"]],
    }
