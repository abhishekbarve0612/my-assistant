"""Narration instructions belong to visible chat, never JSON-only domain policies."""

import pytest

from assistant.agent.policies import policy
from assistant.agent.prompts import prompt


@pytest.mark.parametrize("name", ["tutor", "coach", "study", "dsa_tutor", "interviewer"])
def test_conversation_policy_includes_the_code_narration_contract(name):
    request = policy(name).request([])
    assert any(prompt("code_narration") in block.text for block in request.system)
    assert request.output_schema is None


@pytest.mark.parametrize("name", ["feedback", "recall", "study_guide"])
def test_structured_policy_keeps_narration_out_of_its_json_contract(name):
    request = policy(name).request([])
    assert all(prompt("code_narration") not in block.text for block in request.system)
    assert request.output_schema is not None
