from assistant.agent.contracts import Capabilities, ModelEvent, ModelMessage, ModelRequest
from assistant.agent.costs import upper_bound_microusd
from assistant.agent.loop import Limits, agent_runner, research_tools
from assistant.agent.providers.anthropic import AnthropicModel
from assistant.agent.tools import Tool, ToolRegistry
from assistant.usage.pricing import WEB_SEARCH_MICROUSD
from assistant.usage.service import BudgetService
from assistant.workspaces.service import WorkspaceService
from model_fakes import DONE, PAID_MODEL, GatedModel, finished, make_service, set_budget, text


def researcher(*calls, model: str = PAID_MODEL) -> GatedModel:
    fake = GatedModel(*calls, paid=True)
    fake.model = model
    fake.capabilities = Capabilities(native_tools=True, server_tools=True, usage=True, paid=True)
    return fake


def searched(searches: int, fetches: int = 0, input_tokens: int = 1_000) -> ModelEvent:
    part = {"model": PAID_MODEL, "input_tokens": input_tokens, "output_tokens": 50}
    return ModelEvent(
        "usage",
        {"parts": [part], "web_searches": searches, "web_fetches": fetches, "final": True},
    )


def lookup_tool() -> ToolRegistry:
    return ToolRegistry(
        [
            Tool(
                name="list_library",
                description="List the library.",
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                handler=lambda call, args: {"items": []},
            )
        ]
    )


def thread(db, clock, owner, role="tutor") -> str:
    return WorkspaceService(db, clock).create_thread(owner, "workspace-a", "R", role, "t1")["id"]


def tool_call(call_id: str) -> ModelEvent:
    return ModelEvent("tool_call", {"id": call_id, "name": "list_library", "arguments": {}})


async def test_the_turn_allowance_shrinks_as_searches_are_used(db, clock, owner):
    set_budget(db, clock, owner)
    model = researcher(
        [
            text("Looking. "),
            searched(2, 1),
            tool_call("c1"),
            ModelEvent("completed", {"stop_reason": "tool_use"}),
        ],
        [text("Found it."), searched(0, 2), DONE],
    )
    service = make_service(db, clock, model, runner=agent_runner(lookup_tool(), Limits()))
    turn = service.start(owner, thread(db, clock, owner), "Latest Go release notes?", "r1")
    await finished(service, turn["turn_id"])
    first, second = model.requests
    assert first.server_tools == ["web_search", "web_fetch"]
    assert first.server_tool_uses == {"web_search": 2, "web_fetch": 3}
    # Both searches are spent; two fetches remain.
    assert second.server_tools == ["web_fetch"]
    assert second.server_tool_uses == {"web_fetch": 2}


async def test_search_fees_are_reserved_and_reconciled(db, clock, owner):
    set_budget(db, clock, owner)
    model = researcher([text("Done."), searched(1), DONE])
    service = make_service(db, clock, model, runner=agent_runner(ToolRegistry(), Limits()))
    turn = service.start(owner, thread(db, clock, owner), "Search something", "r1")
    await finished(service, turn["turn_id"])
    request = model.requests[0]
    bare = ModelRequest(system=request.system, messages=request.messages, max_output_tokens=1200)
    # The quote holds both allowed searches and the results they can bring back.
    assert upper_bound_microusd(PAID_MODEL, request) >= (
        upper_bound_microusd(PAID_MODEL, bare) + 2 * WEB_SEARCH_MICROUSD
    )
    summary = BudgetService(db, clock).day_summary(owner)
    assert summary["observed_microusd"] >= WEB_SEARCH_MICROUSD  # the one search was charged
    assert summary["in_flight_microusd"] == 0 and summary["held_microusd"] == 0


def test_unpriced_research_is_unavailable_not_free():
    assert research_tools(researcher(model=PAID_MODEL)) == ["web_search", "web_fetch"]
    assert research_tools(researcher(model="mystery-model-1")) == []
    assert research_tools(GatedModel(paid=True)) == []  # no server tool support


async def test_mentor_turns_do_not_research(db, clock, owner):
    set_budget(db, clock, owner)
    model = researcher([text("Rest a bit."), searched(0), DONE])
    service = make_service(db, clock, model, runner=agent_runner(ToolRegistry(), Limits()))
    turn = service.start(owner, thread(db, clock, owner, "mentor"), "Plan my breaks", "r1")
    await finished(service, turn["turn_id"])
    assert model.requests[0].server_tools == []


async def test_server_tool_use_shows_as_activity(db, clock, owner):
    set_budget(db, clock, owner)
    content = [
        {
            "type": "server_tool_use",
            "id": "s1",
            "name": "web_search",
            "input": {"query": "go 1.30"},
        },
        {"type": "text", "text": "Go 1.30 is out."},
    ]
    model = researcher(
        [
            text("Go 1.30 is out."),
            searched(1),
            ModelEvent("completed", {"stop_reason": "end_turn", "content": content}),
        ]
    )
    service = make_service(db, clock, model, runner=agent_runner(ToolRegistry(), Limits()))
    turn = service.start(owner, thread(db, clock, owner), "What's new in Go?", "r1")
    await finished(service, turn["turn_id"])
    events = [e async for e in service.events(owner, turn["turn_id"], 0)]
    activity = [e["payload"] for e in events if e["type"] == "tool_activity"]
    assert activity == [
        {
            "call_id": "s1",
            "name": "web_search",
            "summary": "Searched the web: go 1.30",
            "state": "done",
        }
    ]


def test_adapter_caps_each_server_tool():
    model = AnthropicModel(PAID_MODEL, client=object(), fallbacks=False)
    request = ModelRequest(
        system=[],
        messages=[ModelMessage.text("user", "x")],
        max_output_tokens=100,
        server_tools=["web_search", "web_fetch"],
        server_tool_uses={"web_search": 0, "web_fetch": 1},
    )
    tools = model.params(request)["tools"]
    assert [t["name"] for t in tools] == ["web_fetch"]
    assert tools[0]["max_uses"] == 1 and tools[0]["max_content_tokens"] > 0


async def test_source_tools_search_and_read_within_the_workspace(
    db, clock, owner, other_owner, blobs, tmp_path
):
    import uuid

    from assistant.agent.tools import retrieval_tools
    from assistant.retrieval.service import RetrievalService
    from assistant.sources.models import SourceInput
    from assistant.sources.service import SourceService

    sources = SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")
    sources.ingest(
        owner,
        "workspace-a",
        SourceInput("text", "locks.md", b"# Mutexes\n\nA mutex lets one goroutine hold it."),
        uuid.uuid4().hex,
    )
    registry = ToolRegistry(retrieval_tools(RetrievalService(db, clock)))
    found = await registry.execute(owner, "workspace-a", "c1", "search_sources", {"query": "mutex"})
    hit = found["result"]["hits"][0]
    args = {"source_id": hit["source_id"], "location_id": hit["location_id"]}
    read = await registry.execute(owner, "workspace-a", "c2", "read_source", args)
    assert "one goroutine" in read["result"]["text"]
    other = await registry.execute(other_owner, "workspace-b", "c3", "read_source", args)
    assert other["ok"] is False
