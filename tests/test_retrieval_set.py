"""The retrieval test set (whole-app plan, phase 0) as a floor: a search change that makes the
right section come back less often fails here before it reaches him."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.retrieval.__main__ import HERE  # noqa: E402
from evals.v3.retrieval import check  # noqa: E402


def test_word_search_keeps_the_right_section_on_top():
    report = check(HERE / "library", HERE / "questions.toml", k=5)
    assert report["questions"] == 30
    assert report["section_top1"] >= 0.9, report["misses"]
    assert report["section_topk"] == 1.0, report["misses"]
