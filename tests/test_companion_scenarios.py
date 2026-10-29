"""Frozen synthetic companion evaluation inputs, separate from human quality judgments."""

import json
from pathlib import Path

from assistant.config import Settings

SCENARIOS = Path(__file__).parents[1] / "evals/companion/scenarios.json"


def test_scenario_set_covers_six_areas_and_separates_human_judgments():
    data = json.loads(SCENARIOS.read_text())
    assert data["version"] == 1
    scenarios = data["scenarios"]
    assert len(scenarios) == len({s["id"] for s in scenarios}) == 12
    assert {s["area"] for s in scenarios} == {
        "stuck", "assistance", "notes", "visual", "memory", "coaching"
    }
    for scenario in scenarios:
        assert scenario["setup"] and scenario["turns"]
        assert scenario["mechanical_checks"] and scenario["human_questions"]
        assert sum(s["area"] == scenario["area"] for s in scenarios) == 2


def test_tests_ignore_personal_dotenv_configuration(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("ASSISTANT_PHONE_HOST=personal-only.example\n")
    assert Settings().phone_host is None
