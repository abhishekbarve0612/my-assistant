"""Optional Oxyy routing uses its own credentials, prices and the existing model API."""

import json

import httpx2
import pytest
from fastapi.testclient import TestClient

from assistant.agent.catalog import Catalog, ModelEntry, Price, parse_models
from assistant.agent.contracts import ModelMessage, ModelRequest, ToolDefinition, model_for
from assistant.agent.costs import charge_from_usage, upper_bound_microusd
from assistant.agent.providers import ModelChoices, Ports, UnconfiguredModel, build_models
from assistant.agent.providers.openai_tools import OpenAIToolsModel
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.usage.pricing import Priced, Unpriced, quote

HEADERS = {"X-Assistant-Request": "1"}
# Illustrative test rates, deliberately different from the direct provider's rates.
OXYY_MODELS = json.dumps(
    [
        {
            "id": "oxyy-chat",
            "label": "Chat via Oxyy",
            "tier": "premium",
            "provider": "oxyy",
            "model": "gpt-5-nano",
            "price": {"input": 2, "output": 8, "cached_input": 0.5},
        }
    ]
)

FREE_OXYY_ENTRY = {
    "id": "oxyy-free",
    "label": "GLM-4.7-Flash via Oxyy",
    "tier": "free",
    "provider": "oxyy",
    "model": "glm-4.7-flash",
    "price": {"input": 0, "output": 0},
}


def configured(**kwargs):
    return Settings(
        _env_file=None,
        models=OXYY_MODELS,
        oxyy_api_key="oxyy-test-key",
        openai_api_key="direct-test-key",
        **kwargs,
    )


def mock_gateway(monkeypatch, handler):
    """Keep real client construction/routing/auth; replace only the HTTP transport."""
    real_client = httpx2.AsyncClient

    def client(**kwargs):
        return real_client(**kwargs, transport=httpx2.MockTransport(handler))

    monkeypatch.setattr(httpx2, "AsyncClient", client)


def sse(*chunks):
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


@pytest.mark.parametrize("env", ["OXYY_API_KEY", "ASSISTANT_OXYY_API_KEY"])
def test_oxyy_key_aliases_and_blank_keys_are_read_without_changing_the_primary(monkeypatch, env):
    for name in ("OXYY_API_KEY", "ASSISTANT_OXYY_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(env, "gateway-key")
    settings = Settings(_env_file=None, primary_model="gpt-5-nano")
    assert Catalog.from_settings(settings).keys["oxyy"] == "gateway-key"
    assert settings.primary_model == "gpt-5-nano"
    assert "gateway-key" not in repr(settings)
    monkeypatch.setenv(env, "  ")
    assert Catalog.from_settings(Settings(_env_file=None)).keys["oxyy"] is None


async def test_oxyy_and_custom_gateway_send_the_same_model_to_separate_endpoints(
    tmp_path, monkeypatch
):
    oxyy_entry = json.loads(OXYY_MODELS)[0]
    gateway_entry = {
        **oxyy_entry,
        "id": "custom-chat",
        "provider": "gateway",
        "price": {"input": 1, "output": 3},
    }
    env = tmp_path / ".env"
    env.write_text(
        "ASSISTANT_OXYY_URL=https://oxyy.example/v1\nOXYY_API_KEY=oxyy-key\n"
        "ASSISTANT_GATEWAY_URL=https://gateway.example/api/v1\n"
        "ASSISTANT_GATEWAY_API_KEY=gateway-key\n"
    )
    settings = Settings(_env_file=env, models=json.dumps([oxyy_entry, gateway_entry]))
    catalog = Catalog.from_settings(settings)
    calls = []

    def handler(request):
        calls.append((str(request.url), request.headers["Authorization"]))
        assert json.loads(request.content)["model"] == "gpt-5-nano"
        return httpx2.Response(
            200, text=sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]})
        )

    mock_gateway(monkeypatch, handler)
    ports = Ports(catalog)
    for provider in ("oxyy", "gateway"):
        entry = catalog.resolve(f"{provider}:gpt-5-nano")
        port = ports.get(entry, "conversation")
        try:
            request = ModelRequest(system=[], messages=[], max_output_tokens=300)
            events = [event async for event in port.stream(request)]
            assert events[-1].type == "completed"
            assert port.model == f"{provider}:gpt-5-nano"
        finally:
            await port.aclose()
    assert calls == [
        ("https://oxyy.example/v1/chat/completions", "Bearer oxyy-key"),
        ("https://gateway.example/api/v1/chat/completions", "Bearer gateway-key"),
    ]
    assert quote("oxyy:gpt-5-nano", 100, 10).bound() == 280
    assert quote("gateway:gpt-5-nano", 100, 10).bound() == 130


@pytest.mark.parametrize(
    ("gateway_url", "gateway_key", "missing"),
    [
        ("https://gateway.example/v1", " ", "ASSISTANT_GATEWAY_API_KEY"),
        (" ", "gateway-key", "ASSISTANT_GATEWAY_URL"),
    ],
)
async def test_custom_gateway_requires_its_own_url_and_key(gateway_url, gateway_key, missing):
    settings = configured(gateway_url=gateway_url, gateway_api_key=gateway_key)
    catalog = Catalog.from_settings(settings)
    entry = catalog.resolve("gateway:gpt-5-nano")
    port = Ports(catalog).get(entry, "background")
    request = ModelRequest(system=[], messages=[], max_output_tokens=300)
    (event,) = [event async for event in port.stream(request)]
    assert event.type == "failed" and event.payload["not_dispatched"]
    assert missing in event.payload["message"]


def test_oxyy_models_keep_separate_prices_and_require_their_own_key():
    settings = configured()
    cat = Catalog.from_settings(settings)
    entry = cat.resolve("oxyy:gpt-5-nano")
    assert entry.id == "oxyy-chat"
    assert cat.describe(entry)["provider_name"] == "Oxyy"
    assert cat.describe(entry)["price"]["output_usd_per_mtok"] == "8.0"
    assert isinstance(quote("oxyy:gpt-5-nano", 100, 10), Priced)
    assert quote("oxyy:gpt-5-nano", 100, 10).bound() == 280
    assert quote("openai:gpt-5-nano", 100, 10).bound() == 9
    assert isinstance(quote("oxyy:unpriced-model", 100, 10), Unpriced)
    with pytest.raises(DomainError, match="no known price"):
        upper_bound_microusd(
            "oxyy:unpriced-model", ModelRequest(system=[], messages=[], max_output_tokens=300)
        )

    without_gateway_key = Catalog.from_settings(settings.model_copy(update={"oxyy_api_key": None}))
    assert "OXYY_API_KEY" in without_gateway_key.unavailable(entry)
    direct = cat.resolve("gpt-5-nano")
    assert without_gateway_key.unavailable(direct) is None
    without_direct_key = Catalog.from_settings(settings.model_copy(update={"openai_api_key": None}))
    assert "OPENAI_API_KEY" in without_direct_key.unavailable(direct)
    assert without_direct_key.unavailable(entry) is None


@pytest.mark.parametrize("id_", ["gpt-5-nano", "gemini-flash-lite"])
def test_switching_an_existing_entry_to_oxyy_clears_inherited_billing(id_):
    cat = Catalog(parse_models(json.dumps([{"id": id_, "provider": "oxyy"}])), {"oxyy": "k"})
    entry = cat.get(id_)
    assert entry.provider == "oxyy" and entry.tier == "premium"
    assert entry.price is None
    assert isinstance(quote(entry.usage_name, 100, 10), Unpriced)
    assert Ports(cat).get(entry, "conversation").capabilities.paid


def test_an_oxyy_override_uses_explicit_gateway_prices_instead_of_inherited_prices():
    raw = json.dumps(
        [
            {
                "id": "gpt-5-nano",
                "provider": "oxyy",
                "price": {"input": 2, "output": 8},
            }
        ]
    )
    cat = Catalog(parse_models(raw), {"oxyy": "k"})
    assert quote(cat.get("gpt-5-nano").usage_name, 100, 10).bound() == 280


def test_oxyy_entries_do_not_become_free_just_from_a_tier_override():
    raw = json.dumps(
        [
            {"id": "gemini-flash-lite", "provider": "oxyy", "tier": "free"},
            {
                "id": "free-gateway",
                "label": "Free?",
                "provider": "oxyy",
                "model": "some-model",
                "tier": "free",
            },
        ]
    )
    cat = Catalog(parse_models(raw), {"oxyy": "k"})
    assert cat.get("free-gateway") is None
    assert cat.get("gemini-flash-lite").provider == "gemini"


@pytest.mark.parametrize("cached", [None, 0])
def test_explicit_zero_priced_oxyy_models_can_be_free(cached):
    fields = {**FREE_OXYY_ENTRY, "price": {"input": 0, "output": 0, "cached_input": cached}}
    cat = Catalog(parse_models(json.dumps([fields])), {"oxyy": "free-test-key"})
    entry = cat.get("oxyy-free")
    assert entry is not None and entry.free
    assert cat.describe(entry)["price"] == {
        "input_usd_per_mtok": "0",
        "output_usd_per_mtok": "0",
    }
    assert not Ports(cat).get(entry, "conversation").capabilities.paid
    assert "OXYY_API_KEY" in Catalog(cat.entries, {}).unavailable(entry)


@pytest.mark.parametrize(
    "price",
    [
        None,
        {"input": 1, "output": 0},
        {"input": 0, "output": 1},
        {"input": 0, "output": 0, "cached_input": 1},
    ],
)
def test_free_oxyy_models_cannot_have_missing_or_nonzero_prices(price):
    fields = {**FREE_OXYY_ENTRY, "price": price}
    cat = Catalog(parse_models(json.dumps([fields])), {"oxyy": "free-test-key"})
    assert cat.get("oxyy-free") is None


@pytest.mark.parametrize("tier, price", [("free", Price(0, 0)), ("premium", Price(2, 8))])
def test_replacing_an_oxyy_model_clears_its_old_billing_settings(tier, price):
    old = ModelEntry("oxyy-choice", "Old choice", tier, "oxyy", "old-model", price=price)
    raw = json.dumps([{"id": "oxyy-choice", "model": "gpt-5.5"}])
    cat = Catalog(parse_models(raw, base=(old,)), {"oxyy": "test-key"})
    changed = cat.get("oxyy-choice")
    assert changed.model == "gpt-5.5"
    assert not changed.free and changed.price is None
    assert isinstance(quote(changed.usage_name, 100, 10), Unpriced)


async def test_a_free_oxyy_turn_needs_no_budget_and_records_zero_cost(
    monkeypatch, db, clock, owner
):
    from model_fakes import collect, finished, make_service, make_thread

    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        assert str(request.url) == "https://api.oxyy.ai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer free-test-key"
        return httpx2.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": "Hello."}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0},
                },
            ),
        )

    mock_gateway(monkeypatch, handler)
    settings = Settings(
        _env_file=None, models=json.dumps([FREE_OXYY_ENTRY]), oxyy_api_key="free-test-key"
    )
    cat = Catalog.from_settings(settings)
    port = Ports(cat).get(cat.resolve("oxyy:glm-4.7-flash"), "conversation")
    service = make_service(db, clock, port)
    thread = make_thread(db, clock, owner, "workspace-a")
    try:
        turn_id = service.start(owner, thread, "hello", "free-gateway-turn")["turn_id"]
        await finished(service, turn_id)
        events = await collect(service, owner, turn_id)
        assert events[-1]["type"] == "completed"
        assert events[-1]["payload"]["cost"]["microusd"] == 0
        assert len(requests) == 1 and requests[0]["model"] == "glm-4.7-flash"
        with db.read() as conn:
            assert conn.execute("SELECT count(*) FROM budget_reservations").fetchone()[0] == 0
            call = conn.execute("SELECT usage_json, charged_microusd FROM turn_calls").fetchone()
        assert call["charged_microusd"] == 0
        part = json.loads(call["usage_json"])["parts"][0]
        assert part["free"] and part["input_tokens"] == 100 and part["output_tokens"] == 10
    finally:
        await port.aclose()


def test_oxyy_is_explicit_for_each_stage_and_demo_never_builds_it():
    settings = configured(
        provider_mode="live",
        primary_model="oxyy-chat",
        background_model="gpt-5-nano",
        light_model="oxyy-chat",
        policy_models={"recall": "gpt-5-nano"},
    )
    models = build_models(settings)
    assert models["conversation"].model == "oxyy:gpt-5-nano"
    assert models["background"].model == "openai:gpt-5-nano"
    assert models["light"].model == "oxyy:gpt-5-nano"
    assert model_for(models, "light", "recall").model == "openai:gpt-5-nano"
    assert models["conversation"].capabilities.paid
    assert not models["conversation"].capabilities.server_tools
    assert not models["conversation"].capabilities.batch
    demo = build_models(settings.model_copy(update={"provider_mode": "demo"}))
    assert not demo["conversation"].capabilities.live


@pytest.mark.parametrize("provider", ["oxyy", "gateway", "codeify"])
async def test_study_coach_uses_the_configured_gateway_with_an_older_direct_chat_pick(
    provider, db, clock, owner, monkeypatch,
):
    base_url = "https://coach-gateway.example/custom/v1"
    config_prefix = "gateway" if provider == "codeify" else provider
    provider_settings = {f"{config_prefix}_api_key": "gateway-test"}
    if provider == "codeify":
        monkeypatch.setenv("ASSISTANT_BASE_URL", base_url)
    else:
        provider_settings[f"{config_prefix}_url"] = base_url
    models_json = json.dumps([
        {"id": "coach-chat", "label": "Coach", "tier": "premium", "provider": provider,
         "model": "coach-model", "price": {"input": 2, "output": 8}},
        {"id": "coach-reader", "label": "Reader", "tier": "premium", "provider": provider,
         "model": "reader-model", "price": {"input": 1, "output": 2}},
    ])
    settings = Settings(
        _env_file=None, provider_mode="live", models=models_json, primary_model="coach-chat",
        background_model="gpt-5-nano", light_model="coach-reader", openai_api_key="direct-test",
        policy_models={"study_teacher": "gpt-5-nano", "study_reply_read": "gpt-5-nano"},
        **provider_settings,
    )
    ModelChoices(db, clock).set(owner, "gpt-5-nano")
    calls = []

    def handler(request):
        calls.append((
            str(request.url), request.headers.get("Authorization"),
            json.loads(request.content)["model"],
        ))
        return httpx2.Response(
            200, text=sse({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]})
        )

    mock_gateway(monkeypatch, handler)
    models = build_models(settings, db, clock=clock)
    request = ModelRequest(system=[], messages=[], max_output_tokens=300)
    ports = set()
    try:
        for tier, policy_name in (
            ("conversation", "study_coach_chat"),
            ("conversation", "study_teacher"),
            ("light", "study_reply_read"),
            ("light", "study_evening_grounding"),
            ("light", "study_milestone_extract"),
        ):
            port = model_for(models, tier, policy_name)
            assert isinstance(port, OpenAIToolsModel)
            ports.add(port)
            events = [event async for event in port.stream(request)]
            assert events[-1].type == "completed"
        assert model_for(models, "conversation").model == "openai:gpt-5-nano"
    finally:
        for port in ports:
            await port.aclose()
    assert calls == [
        (f"{base_url}/chat/completions", "Bearer gateway-test", name)
        for name in ["coach-model", "coach-model", "reader-model", "reader-model", "reader-model"]
    ]


async def test_rejected_gateway_selection_does_not_send_study_context_to_openai(
    db, clock, owner, caplog,
):
    settings = Settings(
        _env_file=None, provider_mode="live", primary_model="gateway-coach",
        gateway_url="https://gateway.example/v1", gateway_api_key="gateway-test",
        openai_api_key="direct-test",
        models=json.dumps([{
            "id": "gateway-coach", "label": "Coach", "provider": "gateway", "tier": "premium",
        }]),
    )
    ModelChoices(db, clock).set(owner, "gpt-5-nano")
    models = build_models(settings, db, clock=clock)
    port = model_for(models, "conversation", "study_teacher")

    assert isinstance(port, UnconfiguredModel)
    events = [event async for event in port.stream(
        ModelRequest(system=[], messages=[], max_output_tokens=300),
    )]
    assert events[0].payload["not_dispatched"] is True
    assert "gateway-coach" in events[0].payload["message"]
    assert "model must be a non-empty string" in events[0].payload["message"]
    assert "model must be a non-empty string" in caplog.text


def test_study_coach_follows_a_gateway_chat_pick_after_startup(db, clock, owner):
    settings = configured(provider_mode="live", primary_model="gpt-5-nano")
    models = build_models(settings, db, clock=clock)
    assert model_for(models, "conversation", "study_teacher").model == "openai:gpt-5-nano"

    ModelChoices(db, clock).set(owner, "oxyy-chat")

    assert model_for(models, "conversation", "study_teacher").model == "oxyy:gpt-5-nano"
    assert model_for(models, "light", "study_reply_read").model == "oxyy:gpt-5-nano"
    assert model_for(models, "light").model == "openai:gpt-5-nano"


async def test_study_coach_reports_unavailable_gateway_without_switching_to_direct_openai():
    settings = configured(
        provider_mode="live", primary_model="oxyy-chat", fallback_model="gpt-5-nano",
    ).model_copy(update={"oxyy_api_key": None})
    models = build_models(settings)
    port = model_for(models, "conversation", "study_teacher")
    request = ModelRequest(system=[], messages=[], max_output_tokens=300)

    assert isinstance(port, UnconfiguredModel)
    events = [event async for event in port.stream(request)]

    assert len(events) == 1 and events[0].type == "failed"
    assert events[0].payload["not_dispatched"] is True
    assert "OXYY_API_KEY" in events[0].payload["message"]


@pytest.mark.parametrize("override", [None, "https://gateway.example/v1/"])
async def test_oxyy_streams_and_round_trips_tools_using_only_its_key(monkeypatch, override):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        expected = (
            "https://gateway.example/v1/chat/completions"
            if override
            else ("https://api.oxyy.ai/v1/chat/completions")
        )
        assert str(request.url) == expected
        assert request.headers["Authorization"] == "Bearer oxyy-test-key"
        body = seen[-1]
        assert body["model"] == "gpt-5-nano"
        assert body["stream_options"] == {"include_usage": True}
        if len(seen) == 1:
            assert body["tools"][0]["function"]["name"] == "lookup"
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
                                            "id": "call-1",
                                            "function": {
                                                "name": "lookup",
                                                "arguments": '{"query":"lock"}',
                                            },
                                        }
                                    ]
                                },
                                "finish_reason": "tool_calls",
                            }
                        ]
                    },
                    {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}},
                ),
            )
        assert body["messages"][-1] == {
            "role": "tool",
            "tool_call_id": "call-1",
            "content": "A lock.",
        }
        return httpx2.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": "A lock."}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 100,
                        "completion_tokens": 10,
                        "prompt_tokens_details": {"cached_tokens": 40},
                        "cost": 0.000219,
                    },
                },
            ),
        )

    mock_gateway(monkeypatch, handler)
    kwargs = {"oxyy_url": override} if override else {}
    cat = Catalog.from_settings(configured(**kwargs))
    port = Ports(cat).get(cat.resolve("oxyy:gpt-5-nano"), "conversation")
    tools = [ToolDefinition("lookup", "Look up a term.", {"type": "object"})]
    user = ModelMessage.text("user", "What is a lock?")
    try:
        request = ModelRequest(system=[], messages=[user], tools=tools, max_output_tokens=300)
        events = [e async for e in port.stream(request)]
        assert events[-1].payload["stop_reason"] == "tool_use"
        call = next(e for e in events if e.type == "tool_call")
        assert call.payload == {"id": "call-1", "name": "lookup", "arguments": {"query": "lock"}}
        follow = ModelRequest(
            system=[],
            max_output_tokens=300,
            messages=[
                user,
                ModelMessage("assistant", events[-1].payload["content"]),
                ModelMessage(
                    "user", [{"type": "tool_result", "tool_use_id": "call-1", "content": "A lock."}]
                ),
            ],
            tools=tools,
        )
        final = [e async for e in port.stream(follow)]
        assert "".join(e.payload["text"] for e in final if e.type == "text_delta") == "A lock."
        usage = next(e.payload for e in final if e.type == "usage" and e.payload["final"])
        assert usage["parts"][0]["model"] == "oxyy:gpt-5-nano"
        # Configured rates: 60*2 + 40*0.5 + 10*8 micro-USD, not the invoice field.
        assert charge_from_usage(usage) == 220
    finally:
        await port.aclose()


async def test_oxyy_structured_output_uses_the_existing_schema_adapter(monkeypatch):
    def handler(request):
        body = json.loads(request.content)
        assert body["response_format"]["type"] == "json_schema"
        return httpx2.Response(
            200,
            text=sse({"choices": [{"delta": {"content": '{"ok":true}'}, "finish_reason": "stop"}]}),
        )

    mock_gateway(monkeypatch, handler)
    cat = Catalog.from_settings(configured())
    port = Ports(cat).get(cat.resolve("oxyy:gpt-5-nano"), "background")
    try:
        request = ModelRequest(
            system=[],
            max_output_tokens=300,
            messages=[ModelMessage.text("user", "Check")],
            output_schema={"type": "object"},
        )
        events = [e async for e in port.stream(request)]
        assert events[-1].type == "completed"
        assert next(e.payload["text"] for e in events if e.type == "text_delta") == '{"ok":true}'
        usage = next(e.payload for e in events if e.type == "usage" and e.payload["final"])
        assert charge_from_usage(usage) is None  # missing usage is never free
    finally:
        await port.aclose()


@pytest.mark.parametrize(
    "status, code, unsent",
    [(401, "provider_auth", True), (429, "rate_limited", True), (500, "provider_error", False)],
)
@pytest.mark.parametrize("free", [False, True])
async def test_oxyy_errors_do_not_silently_dispatch_to_a_direct_provider(
    monkeypatch,
    status,
    code,
    unsent,
    free,
):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx2.Response(status, json={"error": {"message": "Gateway refused"}})

    mock_gateway(monkeypatch, handler)
    settings = configured()
    if free:
        settings = settings.model_copy(update={"models": json.dumps([FREE_OXYY_ENTRY])})
    cat = Catalog.from_settings(settings)
    name = "oxyy:glm-4.7-flash" if free else "oxyy:gpt-5-nano"
    port = Ports(cat).get(cat.resolve(name), "conversation")
    try:
        request = ModelRequest(system=[], messages=[], max_output_tokens=300)
        events = [e async for e in port.stream(request)]
        assert events[-1].type == "failed"
        assert events[-1].payload["code"] == code
        assert events[-1].payload["not_dispatched"] is unsent
        assert seen == ["https://api.oxyy.ai/v1/chat/completions"]
    finally:
        await port.aclose()


@pytest.mark.parametrize("budget", [False, True])
async def test_an_oxyy_turn_obeys_spending_limits_and_records_gateway_costs(
    monkeypatch,
    db,
    clock,
    owner,
    budget,
):
    from model_fakes import collect, finished, make_service, make_thread, set_budget

    requests = []

    def handler(request):
        requests.append(str(request.url))
        return httpx2.Response(
            200,
            text=sse(
                {"choices": [{"delta": {"content": "Hello."}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 10}},
            ),
        )

    mock_gateway(monkeypatch, handler)
    cat = Catalog.from_settings(configured())
    port = Ports(cat).get(cat.resolve("oxyy-chat"), "conversation")
    service = make_service(db, clock, port)
    if budget:
        set_budget(db, clock, owner)
    thread = make_thread(db, clock, owner, "workspace-a")
    try:
        turn_id = service.start(owner, thread, "hello", "gateway-turn")["turn_id"]
        await finished(service, turn_id)
        events = await collect(service, owner, turn_id)
        if not budget:
            assert events[-1]["type"] == "error"
            assert events[-1]["payload"]["code"] == "budget_not_configured"
            assert requests == []
        else:
            assert events[-1]["type"] == "completed"
            assert events[-1]["payload"]["cost"] == {"status": "exact", "microusd": 280}
            assert requests == ["https://api.oxyy.ai/v1/chat/completions"]
            with db.read() as conn:
                reservation = conn.execute("SELECT * FROM budget_reservations").fetchone()
            assert reservation["state"] == "observed"
            assert reservation["charged_microusd"] == 280
            assert reservation["held_microusd"] >= 280
            assert "oxyy:gpt-5-nano" in reservation["usage_json"]
    finally:
        await port.aclose()


def test_the_existing_model_api_can_select_oxyy_and_restore_the_direct_default(tmp_path, clock):
    app = create_app(
        configured(
            data_dir=tmp_path,
            allowed_hosts=["testserver"],
            primary_model="gpt-5-nano",
        ),
        clock=clock,
    )
    with TestClient(app) as client:
        listing = client.get("/api/v1/models")
        entry = next(m for m in listing.json()["models"] if m["id"] == "oxyy-chat")
        assert entry["available"] and entry["provider"] == "oxyy"
        assert "oxyy-test-key" not in listing.text
        picked = client.put(
            "/api/v1/settings/model", json={"primary": "oxyy-chat"}, headers=HEADERS
        )
        assert picked.status_code == 200
        assert picked.json()["primary"]["model"]["provider"] == "oxyy"
        reset = client.put("/api/v1/settings/model", json={"primary": None}, headers=HEADERS)
        assert reset.status_code == 200
        assert reset.json()["primary"]["chosen"] is None
        assert reset.json()["primary"]["model"]["provider"] == "openai"
