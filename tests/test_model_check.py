"""The model check: a model that loses the start of a long prompt, fumbles JSON or ignores a
tool is reported as such, and the result is saved for a router to use."""

import json
import re

from assistant.agent.contracts import Capabilities, ModelEvent
from assistant.agent.model_check import (
    CODE,
    check_model,
    filler,
    load_profiles,
    run,
    save_profile,
    summary,
)
from assistant.config import Settings


class Scripted:
    """A model with a window of `window` tokens (3 characters each), JSON and tools on or off."""

    def __init__(self, window=100_000, json_ok=True, tools_ok=True, native_tools=True):
        self.window = window
        self.json_ok = json_ok
        self.tools_ok = tools_ok
        self.model = "fake"
        self.capabilities = Capabilities(native_tools=native_tools, usage=True, live=True)

    async def stream(self, request):
        text = " ".join(m.plain_text() for m in request.messages)
        # A small window keeps only the end of the prompt, as Ollama did.
        kept = text[-self.window * 3 :]
        if request.output_schema is not None:
            body = '{"answer": "blue", "count": 4}' if self.json_ok else "Sure! It is blue."
            yield ModelEvent("text_delta", {"text": body})
        elif request.tools:
            if self.tools_ok:
                yield ModelEvent(
                    "tool_call", {"id": "1", "name": "lookup", "arguments": {"query": "mutex"}}
                )
            else:
                yield ModelEvent("text_delta", {"text": "A mutex is a lock."})
        elif "secret code" in request.messages[-1].plain_text() and "start" in text[-200:]:
            found = re.search(r"secret code is ([\w-]+)", kept)
            yield ModelEvent("text_delta", {"text": found.group(1) if found else "I don't know"})
        else:
            yield ModelEvent("text_delta", {"text": "A hash map stores keys. " * 5})
        yield ModelEvent("completed", {"stop_reason": "end_turn"})


def test_the_filler_is_distinct_and_the_right_size():
    text = filler(3000)
    assert 3000 <= len(text) < 3100 and len(set(text.split(". "))) > 30


async def test_a_healthy_model_passes_every_check_up_to_the_largest_size():
    profile = await check_model(Scripted(), sizes=(1500, 4000))
    assert profile["context"]["usable_tokens"] == 4000
    assert profile["json"]["ok"] and profile["tools"]["ok"]
    assert profile["speed"]["words_per_second"] > 0
    assert "uses 4,000 tokens of context" in summary("fake", profile)


async def test_a_model_with_a_small_window_fails_the_context_check_at_the_size_it_cannot_hold():
    profile = await check_model(Scripted(window=2000), sizes=(1500, 4000, 8000))
    assert profile["context"]["usable_tokens"] == 1500
    assert [t["passed"] for t in profile["context"]["tried"]] == [
        True,
        False,
    ]  # stops at the first miss
    text = summary("fake", profile)
    assert "uses 1,500 tokens" in text and "failed at 4,000" in text


async def test_bad_json_and_a_skipped_tool_call_are_named():
    profile = await check_model(Scripted(json_ok=False, tools_ok=False), sizes=(1500,))
    assert profile["json"] == {"ok": False, "note": "not valid JSON"}
    assert profile["tools"]["note"] == "answered without calling the tool"
    assert "NO (answered without calling the tool)" in summary("fake", profile)
    plain = await check_model(Scripted(native_tools=False), sizes=(1500,))
    assert plain["tools"]["note"] == "the model does not take tools"


def test_profiles_are_saved_per_model_and_merged(tmp_path):
    save_profile(tmp_path, "a", {"x": 1})
    save_profile(tmp_path, "b", {"x": 2})
    save_profile(tmp_path, "a", {"x": 3})
    assert load_profiles(tmp_path) == {"a": {"x": 3}, "b": {"x": 2}}
    assert load_profiles(tmp_path / "missing") == {}


async def test_run_skips_paid_models_without_permission_and_unavailable_ones(tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr("assistant.agent.catalog.Catalog.unavailable", lambda self, entry: None)
    settings = Settings(
        data_dir=tmp_path, primary_model="openai:gpt-5.4-nano", light_model="ollama:qwen3:8b"
    )
    monkeypatch.setattr(
        "assistant.agent.providers.Ports.get", lambda self, entry, tier: Scripted(window=2000)
    )
    profiles = await run(settings, say=said.append, max_context=1500)
    assert any("paid model" in line for line in said)
    assert list(profiles) == ["ollama:qwen3:8b"]
    assert json.loads((tmp_path / "model-profiles.json").read_text())["ollama:qwen3:8b"]
    assert CODE not in "".join(said)
