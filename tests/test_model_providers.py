"""Model providers: the catalog, the OpenAI-compatible tool adapter, the runtime primary
chat model with its fallback, per-stage models from settings, and the cost report."""

import asyncio
import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from assistant.agent.catalog import BUILTIN, Catalog, ModelEntry, OllamaProbe, parse_models
from assistant.agent.contracts import (
    ModelMessage,
    ModelRequest,
    SystemBlock,
    ToolDefinition,
    is_live,
    model_for,
)
from assistant.agent.providers import ChoosableModel, ModelChoices, Ports, build_models
from assistant.agent.providers.openai_tools import OpenAIToolsModel
from assistant.app import create_app
from assistant.config import Settings
from assistant.usage.costs import as_csv, cost_report
from assistant.usage.pricing import Priced, Unpriced, quote

HEADERS = {"X-Assistant-Request": "1"}
TOOL = ToolDefinition(
    "lookup",
    "Look something up.",
    {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
)


def probe(models: list[str] | None) -> OllamaProbe:
    """An Ollama that is down (None) or has these models pulled."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if models is None:
            raise httpx2.ConnectError("refused", request=request)
        return httpx2.Response(200, json={"models": [{"name": m} for m in models]})

    return OllamaProbe(
        "http://ollama", client=httpx2.Client(transport=httpx2.MockTransport(handler))
    )


def catalog(keys: dict | None = None, pulled: list[str] | None = None, raw: str | None = None):
    return Catalog(parse_models(raw), keys or {}, "http://ollama", probe(pulled))


def sse(*chunks: dict) -> str:
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def adapter(entry: ModelEntry, handler) -> OpenAIToolsModel:
    client = httpx2.AsyncClient(
        base_url="http://provider/v1/", transport=httpx2.MockTransport(handler)
    )
    return OpenAIToolsModel(entry, base_url="http://provider/v1", client=client)


def collect(model, request: ModelRequest) -> list:
    async def run():
        return [event async for event in model.stream(request)]

    return asyncio.run(run())


def chat(*messages: ModelMessage, **kwargs) -> ModelRequest:
    return ModelRequest(
        system=[
            SystemBlock("You are a tutor.", "stable", cache=True),
            SystemBlock("Owner: Abhishek.", "slow"),
            SystemBlock("Today is Friday.", "volatile"),
        ],
        messages=list(messages),
        max_output_tokens=300,
        **kwargs,
    )


NANO = next(e for e in BUILTIN if e.id == "gpt-5-nano")
QWEN = next(e for e in BUILTIN if e.id == "ollama-qwen3-8b")


# catalog


def test_the_models_list_is_adjusted_by_id_and_a_bad_entry_changes_nothing():
    raw = json.dumps(
        [
            {"id": "gpt-5-nano", "model": "gpt-5.4-nano"},
            {"id": "openrouter-gemma", "enabled": False},
            {
                "id": "gpt-6-sol",
                "label": "GPT-6 Sol",
                "tier": "premium",
                "provider": "openai",
                "model": "gpt-6-sol",
                "price": {"input": 1.0, "output": 8.0},
            },
            {"id": "broken", "label": "No provider"},
        ]
    )
    entries = {e.id: e for e in parse_models(raw)}
    assert entries["gpt-5-nano"].model == "gpt-5.4-nano"
    assert entries["gpt-5-nano"].price == NANO.price  # untouched fields stay
    assert "openrouter-gemma" not in entries and "broken" not in entries
    assert entries["gpt-6-sol"].price.output == 8.0
    assert [e.id for e in parse_models("not json")] == [e.id for e in BUILTIN]


def test_a_raw_spec_resolves_to_a_listed_model_or_a_new_one():
    cat = catalog()
    assert cat.resolve("ollama:qwen3:8b").id == "ollama-qwen3-8b"
    local = cat.resolve("ollama:llama3.1:8b")
    assert local.tier == "free" and local.model == "llama3.1:8b"
    assert cat.resolve("claude-haiku-5-5").id == "claude-haiku"
    assert cat.resolve("openai:gpt-9").tier == "premium"
    with pytest.raises(ValueError):
        cat.resolve("nope:model")


def test_a_model_is_usable_only_with_its_key_or_a_running_ollama_that_has_it():
    assert "ANTHROPIC_API_KEY" in catalog().unavailable(catalog().get("claude-haiku"))
    assert catalog({"anthropic": "k"}).unavailable(catalog().get("claude-haiku")) is None
    assert "isn't running" in catalog(pulled=None).unavailable(QWEN)
    assert "ollama pull qwen3:8b" in catalog(pulled=["qwen3:4b"]).unavailable(QWEN)
    assert catalog(pulled=["qwen3:8b"]).unavailable(QWEN) is None
    assert (
        catalog(pulled=["llama3.1:latest"]).unavailable(catalog().resolve("ollama:llama3.1"))
        is None
    )


def test_openai_models_are_priced_and_an_unknown_paid_model_is_not():
    catalog()  # sets the catalog's prices
    assert isinstance(quote("openai:gpt-5-nano", 1000, 500), Priced)
    assert isinstance(quote("openai:gpt-9", 1000, 500), Unpriced)
    described = catalog().describe(catalog().resolve("openai:gpt-9"))
    assert described["price"] is None and described["tier"] == "premium"
    assert catalog().describe(QWEN)["price"]["input_usd_per_mtok"] == "0"


# the adapter


def test_text_streams_and_a_free_model_reports_its_tokens_at_no_charge():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx2.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": "<think>hm</think>A mutex "}}]},
                {"choices": [{"delta": {"content": "is a lock."}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 40, "completion_tokens": 9}},
            ),
        )

    events = collect(adapter(QWEN, handler), chat(ModelMessage.text("user", "Mutex?")))
    text = "".join(e.payload["text"] for e in events if e.type == "text_delta")
    assert text == "A mutex is a lock."
    final = [e for e in events if e.type == "usage"][-1].payload["parts"][0]
    assert final["free"] and final["input_tokens"] == 40 and final["model"] == "ollama:qwen3:8b"
    assert events[-1].type == "completed" and events[-1].payload["stop_reason"] == "end_turn"
    body = seen["body"]
    assert body["model"] == "qwen3:8b" and body["max_tokens"] == 300
    assert body["messages"][0] == {
        "role": "system",
        "content": "You are a tutor.\n\nOwner: Abhishek.\n\n/no_think",  # local Qwen3 chat
    }
    assert body["messages"][-1]["content"].endswith("<context>\nToday is Friday.\n</context>")


def test_tool_calls_are_gathered_from_the_stream_and_round_trip_as_canonical_blocks():
    def handler(request):
        return httpx2.Response(
            200,
            text=sse(
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "c1",
                                        "function": {"name": "lookup", "arguments": '{"que'},
                                    }
                                ]
                            }
                        }
                    ]
                },  # noqa: E501
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {"index": 0, "function": {"arguments": 'ry": "mutex"}'}}
                                ]
                            },
                            "finish_reason": "tool_calls",
                        }
                    ]
                },  # noqa: E501
            ),
        )

    model = adapter(NANO, handler)
    events = collect(model, chat(ModelMessage.text("user", "Look up mutex"), tools=[TOOL]))
    (call,) = [e for e in events if e.type == "tool_call"]
    assert call.payload == {"id": "c1", "name": "lookup", "arguments": {"query": "mutex"}}
    done = events[-1].payload
    assert done["stop_reason"] == "tool_use"

    # The next round sends the call back and its result as a tool message.
    follow = chat(
        ModelMessage.text("user", "Look up mutex"),
        ModelMessage("assistant", done["content"]),
        ModelMessage("user", [{"type": "tool_result", "tool_use_id": "c1", "content": "A lock."}]),
        tools=[TOOL],
        effort="medium",
    )
    body = model.body(follow)
    assistant, tool, context = body["messages"][2:]
    assert assistant["tool_calls"][0]["function"] == {
        "name": "lookup",
        "arguments": '{"query": "mutex"}',
    }
    assert tool == {"role": "tool", "tool_call_id": "c1", "content": "A lock."}
    assert context["role"] == "user" and "Today is Friday." in context["content"]
    assert body["tools"][0]["function"]["name"] == "lookup"
    assert body["max_completion_tokens"] == 300 and body["reasoning_effort"] == "medium"


def test_a_structured_call_steps_down_when_the_json_schema_is_refused():
    modes = []

    def handler(request):
        body = json.loads(request.content)
        modes.append((body.get("response_format") or {}).get("type"))
        if modes[-1] == "json_schema":
            return httpx2.Response(400, json={"error": "response_format json_schema not supported"})
        return httpx2.Response(
            200,
            text=sse(
                {
                    "choices": [
                        {
                            "delta": {"content": '```json\n{"ok": true}\n```'},
                            "finish_reason": "stop",
                        }
                    ]
                }
            ),  # noqa: E501
        )

    model = adapter(QWEN, handler)
    request = chat(ModelMessage.text("user", "Check"), output_schema={"type": "object"})
    events = collect(model, request)
    assert "".join(e.payload["text"] for e in events if e.type == "text_delta") == '{"ok": true}'
    assert modes == ["json_schema", "json_object"]
    collect(model, request)
    assert modes[-1] == "json_object"  # remembered


def test_an_unreachable_server_fails_before_dispatch_and_a_tool_less_model_refuses_tools():
    def down(request):
        raise httpx2.ConnectError("refused", request=request)

    failed = collect(adapter(QWEN, down), chat(ModelMessage.text("user", "Hi")))[-1]
    assert failed.type == "failed" and failed.payload["not_dispatched"]
    assert failed.payload["code"] == "provider_unreachable"

    gemma = next(e for e in BUILTIN if e.id == "openrouter-gemma")
    model = adapter(gemma, down)
    assert not model.capabilities.native_tools and is_live(model)
    refused = collect(model, chat(ModelMessage.text("user", "Hi"), tools=[TOOL]))[-1]
    assert refused.payload["code"] == "tools_unsupported"


def test_a_paid_provider_model_needs_a_budget_and_a_free_one_does_not():
    assert adapter(NANO, None).capabilities.paid
    assert not adapter(QWEN, None).capabilities.paid


# stages and the runtime choice


def live(**kwargs) -> Settings:
    return Settings(provider_mode="live", anthropic_api_key="k", **kwargs)


def test_each_stage_comes_from_settings_and_a_policy_can_have_its_own_model():
    settings = live(
        primary_model="claude-sonnet",
        light_model="ollama:qwen3:4b",
        policy_models={"recall": "ollama-qwen3-8b"},
    )
    models = build_models(settings, catalog=catalog({"anthropic": "k"}, ["qwen3:8b", "qwen3:4b"]))
    assert models["conversation"].model == "claude-sonnet-5-5"
    assert models["background"].model == "claude-sonnet-5-5"  # no background model: primary
    assert models["light"].model == "ollama:qwen3:4b"
    assert model_for(models, "background", "recall").model == "ollama:qwen3:8b"
    assert model_for(models, "background", "bookmark").model == "claude-sonnet-5-5"


def test_grading_has_its_own_model_and_otherwise_uses_the_background_model():
    cat = catalog({"anthropic": "k"}, ["qwen3:8b"])
    without = build_models(
        live(primary_model="claude-sonnet", background_model="claude-haiku"), catalog=cat
    )
    assert model_for(without, "grading").model == "claude-haiku-5-5"
    own = build_models(
        live(
            primary_model="claude-sonnet",
            background_model="claude-haiku",
            grading_model="ollama:qwen3:8b",
        ),
        catalog=cat,
    )
    assert model_for(own, "grading").model == "ollama:qwen3:8b"
    assert model_for(own, "light").model == "claude-haiku-5-5"  # the other tiers are unchanged
    # A setup that names only two tiers still resolves it.
    assert model_for({"background": object()}, "grading") is not None


def test_with_no_primary_the_first_available_free_model_answers():
    models = build_models(live(), catalog=catalog({"anthropic": "k"}, ["qwen3:4b"]))
    assert models["conversation"].model == "ollama:qwen3:4b"


def test_the_owners_choice_wins_and_an_unreachable_primary_falls_back_once(db, clock, owner):
    cat = catalog({"anthropic": "k"}, None)  # Ollama is down
    choices = ModelChoices(db, clock)
    model = ChoosableModel(
        cat, Ports(cat), default="claude-sonnet", fallback="claude-haiku", choices=choices
    )
    assert model.pinned().model == "claude-sonnet-5-5"
    choices.set(owner, "ollama-qwen3-8b")
    pinned = model.pinned()
    assert pinned.model == "claude-haiku-5-5"
    assert "Qwen3 8B (local) isn't available" in pinned.fallback_note
    choices.set(owner, None)
    assert model.pinned().model == "claude-sonnet-5-5"


def test_blank_values_in_env_mean_unset(monkeypatch, tmp_path):
    for name in ("OPENAI_API_KEY", "ASSISTANT_PRIMARY_MODEL", "ASSISTANT_POLICY_MODELS"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("ASSISTANT_CONVERSATION_MODEL", "claude-haiku")
    settings = Settings(data_dir=tmp_path)
    assert settings.openai_api_key is None and settings.policy_models == {}
    assert settings.primary_model == "claude-haiku"  # the older name still works


# API


@pytest.fixture
def client(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    app.state.services.model_catalog = catalog({"anthropic": "k"}, ["qwen3:8b"])
    with TestClient(app) as client:
        yield client


def test_the_models_api_lists_free_models_first_and_says_why_one_is_unavailable(client):
    body = client.get("/api/v1/models").json()
    ids = [m["id"] for m in body["models"]]
    assert ids[0] == "ollama-qwen3-8b" and body["mode"] == "demo"
    by_id = {m["id"]: m for m in body["models"]}
    assert by_id["gpt-5-nano"]["available"] is False
    assert "OPENAI_API_KEY" in by_id["gpt-5-nano"]["unavailable_reason"]
    assert by_id["claude-haiku"]["price"]["output_usd_per_mtok"] == "0.5"


def test_the_primary_chat_model_is_picked_and_reset_through_the_api(client):
    assert client.get("/api/v1/settings/model").json()["primary"]["chosen"] is None
    picked = client.put("/api/v1/settings/model", json={"primary": "claude-haiku"}, headers=HEADERS)
    assert picked.status_code == 200
    assert picked.json()["primary"]["model"]["id"] == "claude-haiku"
    bad = client.put("/api/v1/settings/model", json={"primary": "gpt-5-nano"}, headers=HEADERS)
    assert bad.status_code == 409 and "OPENAI_API_KEY" in bad.json()["message"]
    unknown = client.put("/api/v1/settings/model", json={"primary": "x:y"}, headers=HEADERS)
    assert unknown.status_code == 422
    reset = client.put("/api/v1/settings/model", json={"primary": None}, headers=HEADERS)
    assert reset.json()["primary"]["chosen"] is None


# cost report


def test_costs_are_reported_per_day_model_and_tier_with_free_calls_at_zero(db, clock, owner):
    def call(model, tier, charged, tokens=100):
        with db.write() as conn:
            conn.execute(
                "INSERT INTO model_calls (id, owner_id, round, tier, role, model, system_bytes,"
                " tools_bytes, messages_bytes, tool_count, message_count, outcome,"
                " input_tokens, output_tokens, charged_microusd, started_at, duration_ms)"
                " VALUES (lower(hex(randomblob(8))), ?, 0, ?, 'tutor', ?, 0, 0, 0, 0, 0, 'ok',"
                " ?, 10, ?, ?, 5)",
                (owner.owner_id, tier, model, tokens, charged, clock.now().isoformat()),
            )

    call("claude-sonnet-5-5", "conversation", 1500)
    call("claude-sonnet-5-5", "conversation", 500)
    call("ollama:qwen3:8b", "light", 0, tokens=900)
    call("openai:gpt-9", "background", None)
    report = cost_report(db, clock, owner, days=7)
    assert report["total_usd"] == "0.002"
    lines = {(line["model"], line["tier"]): line for line in report["lines"]}
    assert lines[("claude-sonnet-5-5", "conversation")]["calls"] == 2
    assert lines[("ollama:qwen3:8b", "light")]["cost_usd"] == "0.00"
    assert lines[("ollama:qwen3:8b", "light")]["input_tokens"] == 900
    assert lines[("openai:gpt-9", "background")]["unpriced_calls"] == 1
    assert report["by_model"][0]["model"] == "claude-sonnet-5-5"
    assert as_csv(report).splitlines()[0].startswith("day,model,tier,calls")


# a whole turn


async def test_a_local_model_runs_a_tool_turn_through_the_agent_loop(db, clock, owner):
    from assistant.agent.loop import agent_runner
    from assistant.agent.tools import Tool, ToolRegistry
    from model_fakes import collect as collect_turn
    from model_fakes import finished, make_service, make_thread

    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        if len(bodies) == 1:
            first = {
                "index": 0,
                "id": "c1",
                "function": {"name": "search_sources", "arguments": '{"query": "mutex"}'},
            }  # noqa: E501
            return httpx2.Response(
                200,
                text=sse(
                    {"choices": [{"delta": {"tool_calls": [first]}, "finish_reason": "tool_calls"}]}
                ),
            )  # noqa: E501
        return httpx2.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": "It is a lock."}, "finish_reason": "stop"}]}
            ),
        )  # noqa: E501

    schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    found = []
    registry = ToolRegistry(
        # A core tool: a small local model is offered only those (Capabilities.compact).
        [
            Tool(
                "search_sources",
                "Look up.",
                schema,
                lambda call, args: found.append(args) or {"ok": 1},
            )
        ]
    )
    service = make_service(db, clock, adapter(QWEN, handler), runner=agent_runner(registry))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "what is a mutex", "r1")["turn_id"]
    await asyncio.wait_for(finished(service, turn_id), 10)
    events = await collect_turn(service, owner, turn_id)
    assert events[-1]["type"] == "completed"
    assert events[-1]["payload"]["text"] == "It is a lock."
    assert found == [{"query": "mutex"}]
    assert bodies[1]["messages"][-2]["role"] == "tool"  # the result went back


async def test_a_turn_says_when_the_fallback_model_answered(db, clock, owner):
    from assistant.agent.loop import agent_runner
    from assistant.agent.providers import FallbackModel
    from assistant.agent.tools import ToolRegistry
    from model_fakes import GatedModel, finished, make_service, make_thread
    from model_fakes import collect as collect_turn

    class Primary:
        def pinned(self):
            return FallbackModel(GatedModel(), "Answered by Claude Haiku: Ollama is down.")

    service = make_service(db, clock, Primary(), runner=agent_runner(ToolRegistry([])))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "hi", "r1")["turn_id"]
    await asyncio.wait_for(finished(service, turn_id), 10)
    events = await collect_turn(service, owner, turn_id)
    notes = [e for e in events if e["type"] == "tool_activity"]
    assert notes and "Ollama is down" in json.dumps(notes[0]["payload"])


def test_the_env_example_loads_and_its_models_resolve(monkeypatch):
    from pathlib import Path

    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "ASSISTANT_CONVERSATION_MODEL"):
        monkeypatch.delenv(name, raising=False)
    example = Path(__file__).parent.parent / ".env.example"
    settings = Settings(_env_file=example)
    assert settings.provider_mode == "demo" and settings.anthropic_api_key is None
    cat = catalog()
    for name in (settings.primary_model, settings.background_model, settings.light_model):
        assert cat.get(name) is not None


def test_local_qwen_skips_thinking_and_gets_room_for_a_structured_answer():
    """Qwen3 thinking used a bookmark's whole 500-token allowance on the owner's Mac."""
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": '{"ok": true}'}, "finish_reason": "stop"}]}
            ),
        )

    model = adapter(QWEN, handler)
    collect(model, chat(ModelMessage.text("user", "Bookmark"), output_schema={"type": "object"}))
    system = sent[-1]["messages"][0]
    assert system["role"] == "system" and system["content"].endswith("/no_think")
    assert sent[-1]["max_tokens"] == 1500

    collect(model, chat(ModelMessage.text("user", "Grade this"), effort="high"))
    assert "/no_think" not in sent[-1]["messages"][0]["content"]  # asked to think harder
    assert sent[-1]["max_tokens"] == 300  # plain chat keeps its own allowance

    collect(adapter(NANO, handler), chat(ModelMessage.text("user", "Hi")))
    assert "/no_think" not in sent[-1]["messages"][0]["content"]  # cloud models untouched
