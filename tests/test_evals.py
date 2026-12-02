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
        # V3
        "misconceptions",
        "exercises",
        "thinking-partner",
        "workshop",
        "voice",
        # Study modes (real-transcript checks)
        "transcript",
        "modes",
        "rules",
        "coach",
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


def test_live_runs_refuse_without_a_positive_budget(capsys):
    assert run.main(["--live"]) == 2
    assert run.main(["--live", "--budget-usd", "0"]) == 2
    assert run.main(["--live", "--budget-usd", "lots"]) == 2
    assert run.main([]) == 2
    assert "Nothing ran" in capsys.readouterr().out


def test_live_runs_refuse_unconfigured_models(capsys, monkeypatch):
    monkeypatch.delenv("ASSISTANT_CONVERSATION_MODEL", raising=False)
    assert run.main(["--live", "--budget-usd", "0.50"]) == 2
    assert "not ready" in capsys.readouterr().out


class _Paid:
    """A paid model that answers every call alike and reports usage."""

    def __init__(self, reply: str) -> None:
        from assistant.agent.contracts import Capabilities
        from model_fakes import PAID_MODEL

        self.model = PAID_MODEL
        self.capabilities = Capabilities(native_tools=True, usage=True, paid=True)
        self.reply = reply

    async def stream(self, request):
        from model_fakes import DONE, text, usage

        yield text(self.reply)
        yield usage(2_000, 200)
        yield DONE


def _live_with(monkeypatch, reply: str) -> None:
    import assistant.app

    model = _Paid(reply)
    monkeypatch.setattr(assistant.app, "build_models", lambda s, *_: {
        "conversation": model, "background": model,
    })  # fmt: skip


async def test_a_live_run_charges_each_case_within_the_cap(monkeypatch):
    _live_with(monkeypatch, "A buffered channel holds values; an unbuffered one hands over.")
    case = next(c for c in CASES if c["name"] == "tutor-answers-directly")
    live = run.Live(budget_microusd=1_000_000)
    (outcome,) = await run.run_all([case], live)
    assert outcome.ok, outcome.failed
    assert 0 < outcome.charged_microusd == live.spent_microusd
    assert outcome.review and outcome.review[0]["output"].startswith("A buffered")


async def test_a_live_run_stops_when_the_budget_is_spent(monkeypatch):
    _live_with(monkeypatch, "Short answer.")
    case = next(c for c in CASES if c["name"] == "tutor-answers-directly")
    live = run.Live(budget_microusd=1)  # less than any call's upper bound
    first, second = await run.run_all([case, case | {"name": "again"}], live)
    assert "budget" in first.not_run
    assert second.not_run
    assert live.spent_microusd == 0


async def test_live_runs_skip_cases_that_script_a_bad_output():
    case = next(c for c in CASES if c["name"] == "daily-plan-too-long-is-rejected")
    outcome = await run.run_case(case, run.Live(budget_microusd=1_000_000))
    assert outcome.not_run


async def test_a_live_policy_case_checks_the_model_output(monkeypatch):
    case = next(c for c in CASES if c["name"] == "daily-plan-fits-thirty-minutes")
    _live_with(monkeypatch, case["script"])
    live = run.Live(budget_microusd=1_000_000)
    (outcome,) = await run.run_all([case], live)
    assert outcome.ok, outcome.failed
    assert outcome.charged_microusd and outcome.review


def test_calibration_answers_must_score_in_grade_order():
    calibration = [c for c in CASES if "calibration" in c]
    assert {c["calibration"] for c in calibration} == {"dsa", "java-spring", "lld", "hld"}
    assert len(calibration) == 12
    outcomes = [__import__("asyncio").run(run.run_case(c)) for c in calibration]
    assert all(o.ok for o in run.calibration(calibration, outcomes))

    # Swap a group's good and weak scores and the order check fails.
    dsa = [o for c, o in zip(calibration, outcomes, strict=True) if c["calibration"] == "dsa"]
    grades = {c["grade"]: o for c, o in zip(calibration, outcomes, strict=True)
              if c["calibration"] == "dsa"}  # fmt: skip
    grades["good"].mean_score, grades["weak"].mean_score = (
        grades["weak"].mean_score,
        grades["good"].mean_score,
    )
    (checked,) = [o for o in run.calibration(calibration, outcomes) if o.name == "calibration-dsa"]
    assert not checked.ok and len(dsa) == 3
