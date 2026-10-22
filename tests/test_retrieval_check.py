"""The V3 retrieval check (task G1) runs offline and keeps the right section on top."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.v3 import retrieval  # noqa: E402


def test_the_right_section_comes_back_first_for_most_questions():
    report = retrieval.check()
    assert report["questions"] >= 15
    # Before the bm25 ordering fix this was 3 of 16; now it is 15 of 16.
    assert report["section_top1"] >= 0.85
    assert report["section_top3"] == 1.0


def test_a_stronger_match_ranks_above_a_weaker_one_in_the_same_tier(tmp_path):
    (tmp_path / "a.md").write_text(
        "# A\n\n## Weak\nA map can be sorted; one kind of map is a tree.\n"
    )
    (tmp_path / "b.md").write_text(
        "# B\n\n## Strong\nA sorted map: the map keeps keys sorted, and a sorted map is a tree.\n"
    )
    question = '{ q = "sorted map", source = "b.md", heading = "Strong" }'
    (tmp_path / "q.toml").write_text(f"questions = [ {question} ]\n")
    report = retrieval.check(tmp_path, tmp_path / "q.toml")
    assert report["section_top1"] == 1.0, report["rows"]
