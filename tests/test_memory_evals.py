"""The memory scenarios (evals/memory, memory research R1) all pass in demo mode."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.memory.__main__ import SCENARIOS, World, run  # noqa: E402


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.__name__)
def test_memory_scenario(scenario):
    assert run(scenario) == []


def test_a_scenario_check_can_fail():
    def wrong(w: World) -> None:
        w.session(w.study, [("user", "I prefer short Java examples over long ones.")])
        w.lacks(w.study, "Prefers short Java examples")

    assert run(wrong) == ["'Prefers short Java examples' wrongly reached a learning turn"]


def test_the_hard_retrieval_set_runs_on_word_search():
    from evals.retrieval.hard import check_hard

    report = check_hard()
    assert report["overall"]["questions"] == 96
    assert report["groups"]["none"]["said_not_covered"] >= 0.9
    assert report["overall"]["top1"] >= 0.65  # word search alone; meaning search should beat it
