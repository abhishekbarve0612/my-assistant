"""Research without provider tools (V4 task I): Brave search and the app's page reader, a
research setting, priced searches, per-turn limits, and refusals for local addresses."""

import json

import httpx
import pytest

from assistant.agent.loop import Limits, agent_runner
from assistant.agent.tools import ToolRegistry, web_tools
from assistant.core.contracts import DomainError
from assistant.research.brave import BraveSearch
from assistant.research.web import WebResearch
from assistant.usage.service import BudgetService
from model_fakes import (
    DONE,
    GatedModel,
    finished,
    make_service,
    make_thread,
    set_budget,
    text,
)
from test_agent_loop import call
from test_url_sources import fetcher, server  # noqa: F401 - the local page server fixture

RESULTS = {
    "web": {
        "results": [
            {
                "title": "Mutex - Wikipedia",
                "url": "https://en.wikipedia.org/wiki/Mutual_exclusion",
                "description": "A <strong>mutex</strong> lets one thread in at a time.",
            }
        ]
    }
}


def brave(status: int = 200, seen: list | None = None) -> BraveSearch:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=RESULTS if status == 200 else {"error": "no"})

    return BraveSearch("key-1", transport=httpx.MockTransport(handler))


async def test_brave_results_are_plain_titles_links_and_snippets():
    seen: list = []
    (result,) = await brave(seen=seen).search("what is a mutex")
    assert result == {
        "title": "Mutex - Wikipedia",
        "url": "https://en.wikipedia.org/wiki/Mutual_exclusion",
        "snippet": "A mutex lets one thread in at a time.",
    }
    assert seen[0].headers["X-Subscription-Token"] == "key-1"
    assert seen[0].url.params["q"] == "what is a mutex"
    with pytest.raises(DomainError) as refused:
        await brave(401).search("x")
    assert refused.value.code == "search_failed"


def test_the_research_setting_picks_provider_brave_or_off(db, clock, owner):
    web = WebResearch(db, clock, brave())
    assert web.mode(owner, provider_tools=True) == "provider"
    assert web.mode(owner, provider_tools=False) == "off"  # Brave has no price yet
    web.update(owner, {"brave_price_microusd": 5000})
    assert web.mode(owner, provider_tools=False) == "brave"
    web.update(owner, {"mode": "brave"})
    assert web.mode(owner, provider_tools=True) == "brave"
    web.update(owner, {"mode": "provider"})
    assert web.mode(owner, provider_tools=False) == "off"
    web.update(owner, {"mode": "off"})
    assert web.mode(owner, provider_tools=True) == "off"
    assert WebResearch(db, clock, None).settings(owner)["brave_ready"] is False
    with pytest.raises(DomainError):
        web.update(owner, {"brave_price_microusd": 1_000_000})


async def run_turn(db, clock, owner, model, web: WebResearch):
    registry = ToolRegistry(web_tools(web))
    service = make_service(db, clock, model, runner=agent_runner(registry, Limits(), web=web))
    thread = make_thread(db, clock, owner, "workspace-a")
    turn_id = service.start(owner, thread, "what is a mutex?", "r1")["turn_id"]
    await finished(service, turn_id)


async def test_a_tutor_turn_without_provider_tools_searches_brave_and_is_charged(db, clock, owner):
    set_budget(db, clock, owner)
    web = WebResearch(db, clock, brave())
    web.update(owner, {"brave_price_microusd": 5000})
    model = GatedModel(
        [call("a", "search_web", query="mutex"), call("b", "search_web", query="lock"),
         call("c", "search_web", query="semaphore"), DONE],
        [text("A mutex lets one thread in (https://en.wikipedia.org/wiki/Mutual_exclusion)."),
         DONE],
    )  # fmt: skip
    assert not model.capabilities.server_tools
    await run_turn(db, clock, owner, model, web)

    offered = [t.name for t in model.requests[0].tools]
    assert offered == ["read_web_page", "search_web"]
    results = [json.loads(b["content"]) for b in model.requests[1].messages[-1].content]
    assert results[0]["ok"] and "Cite the URL" in results[0]["result"]["note"]
    assert results[2]["error"]["code"] == "limit"  # two searches a reply
    day = BudgetService(db, clock).day_summary(owner)
    assert day["observed_microusd"] == 2 * 5000


async def test_with_research_off_or_unpriced_no_web_tools_are_offered(db, clock, owner):
    set_budget(db, clock, owner)
    web = WebResearch(db, clock, brave())  # no price set
    model = GatedModel([call("a", "search_web", query="mutex"), DONE], [text("ok"), DONE])
    await run_turn(db, clock, owner, model, web)
    assert model.requests[0].tools == []
    (result,) = model.requests[1].messages[-1].content
    assert json.loads(result["content"])["error"]["code"] == "unknown_tool"


async def test_the_page_reader_reads_public_pages_and_refuses_local_ones(server, db, clock):  # noqa: F811
    web = WebResearch(db, clock, None, fetcher(server))
    page = await web.read_page("http://public.example/page")
    assert page["title"] == "Go channels" and "Send." in page["text"]
    assert "Cite the URL" in page["note"]
    with pytest.raises(DomainError) as refused:
        await web.read_page("http://public.example/to-loopback")
    assert refused.value.code == "url_blocked"
