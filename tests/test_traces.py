"""Turn traces: every chat model call stores its exact request and reply; a stored call can be
replayed on another model without changing anything."""

import pytest

from assistant.agent import replay as replay_tool
from assistant.agent.contracts import (
    ModelMessage,
    ModelRequest,
    SystemBlock,
    ToolDefinition,
)
from assistant.agent.trace import TraceStore, request_from_json, request_to_json
from assistant.config import Settings
from model_fakes import DONE, GatedModel, finished, make_service, make_thread, text


def sample() -> ModelRequest:
    return ModelRequest(
        system=[
            SystemBlock("Be a tutor.", "stable", cache=True),
            SystemBlock("It is Monday.", "volatile"),
        ],
        messages=[
            ModelMessage.text("user", "What is a bean?"),
            ModelMessage(
                "assistant", [{"type": "tool_use", "id": "c1", "name": "look", "input": {"q": 1}}]
            ),
        ],
        max_output_tokens=300,
        effort="low",
        tools=[ToolDefinition("look", "Look.", {"type": "object"})],
        server_tools=["web_search"],
        server_tool_uses={"web_search": 1},
        output_schema={"type": "object"},
        attribution={"owner_id": "secret"},
    )


def test_a_request_survives_storage_unchanged_except_for_who_it_was_for():
    data = request_to_json(sample())
    assert "attribution" not in data
    back = request_from_json(data)
    assert back == ModelRequest(**{**sample().__dict__, "attribution": {}})


async def test_each_call_of_a_turn_stores_its_request_and_reply(db, clock, owner):
    service = make_service(db, clock, GatedModel([text("A bean is "), text("an object."), DONE]))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "What is a bean?", "r1")["turn_id"]
    await finished(service, turn_id)
    calls = TraceStore(db, clock).calls(turn_id)
    assert [c["round"] for c in calls] == [0]
    call = calls[0]
    assert call["reply"]["text"] == "A bean is an object."
    assert call["reply"]["stop_reason"] == "end_turn"
    assert call["reply"]["first_token_ms"] is not None and call["reply"]["total_ms"] >= 0
    assert call["request"].messages[-1].plain_text().startswith("What is a bean?")
    assert call["request"].system_text("stable")  # the real prompt is kept


async def test_old_traces_are_dropped_and_the_listing_names_the_question(db, clock, owner):
    service = make_service(db, clock, GatedModel([text("ok"), DONE], [text("again"), DONE]))
    thread = make_thread(db, clock, owner, "workspace-a")
    first = service.start(owner, thread, "First question", "r1")["turn_id"]
    await finished(service, first)
    assert [r["asked"] for r in replay_tool.recent(db)] == ["First question"]
    clock.advance(days=31)
    second = service.start(owner, thread, "Second question", "r2")["turn_id"]
    await finished(service, second)
    assert [r["turn_id"] for r in replay_tool.recent(db)] == [second]  # the old one is pruned


async def test_replay_sends_the_stored_request_to_the_chosen_model_and_changes_nothing(
    db, clock, owner, monkeypatch, tmp_path
):
    service = make_service(db, clock, GatedModel([text("stored answer"), DONE]))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "What is a bean?", "r1")["turn_id"]
    await finished(service, turn_id)
    store = TraceStore(db, clock)
    seen = []
    other = GatedModel([text("a different answer"), DONE])
    monkeypatch.setattr("assistant.agent.replay.Ports.get", lambda self, entry, tier: other)
    monkeypatch.setattr("assistant.agent.catalog.Catalog.unavailable", lambda self, entry: None)
    settings = Settings()

    with pytest.raises(replay_tool.ReplayError, match="paid"):
        await replay_tool.replay(settings, store, turn_id, model_name="openai:gpt-5.4-nano")

    note = tmp_path / "stable.md"
    note.write_text("A new prompt.")
    result = await replay_tool.replay(
        settings, store, turn_id, model_name="ollama:qwen3:8b", stable_file=note
    )
    seen.extend(other.requests)
    assert result["stored"]["text"] == "stored answer"
    assert result["replayed"]["text"] == "a different answer"
    assert seen[0].system_text("stable") == "A new prompt."
    assert seen[0].messages[-1].plain_text().startswith("What is a bean?")
    assert "a different answer" in replay_tool.format_result(result)
    assert len(store.calls(turn_id)) == 1  # nothing was recorded by the replay
    with pytest.raises(replay_tool.ReplayError, match="no stored calls"):
        await replay_tool.replay(settings, store, "missing", model_name="ollama:qwen3:8b")
