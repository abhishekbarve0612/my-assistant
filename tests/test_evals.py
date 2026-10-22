import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.v1 import run  # noqa: E402

CASES = run.load_cases()


def test_every_planned_case_exists():
    tags = {tag for case in CASES for tag in case.get("tags", [])}
    assert {
        "daily",
        "no-debt",
        "consent",
        "feedback",
        "repair",
        "recall",
        "continuity",
        "tutor",
        "style",
        "language",
        "care",
        "privacy",
        "wellbeing",
    } <= tags


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
async def test_demo_case(case):
    outcome = await run.run_case(case)
    assert outcome.ok, outcome.failed
    assert outcome.passed


def test_the_runner_reports_a_failing_case(tmp_path):
    (tmp_path / "bad.toml").write_text(
        'policy = "bookmark"\nsay = "x"\nscript = \'{"next_step": 3}\'\n'
        "expect = [ { valid = true } ]\n"
    )
    (case,) = run.load_cases(tmp_path)
    outcome = __import__("asyncio").run(run.run_case(case))
    assert not outcome.ok
