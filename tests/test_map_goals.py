"""Maps from a goal (map-from-a-goal plan): nested topics, Break this down, related topics,
notes for a topic, and the linked graph with typed [[links]]."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.agent.policies import OutputRejected, check_output, policy
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.maps import graph as map_graph
from assistant.maps.seeds import check_graph, topological, tree_order
from assistant.sources.models import SourceInput
from v3_support import HEADERS, live, run_jobs


@pytest.fixture
def app(tmp_path, clock):
    return create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Frontend", "w1")["id"]


def topic(key, title, parent="", needs=(), related=(), match=None, why=None) -> dict:
    return {
        "key": key, "title": title, "why": why or f"{title} matters.", "parent": parent,
        "needs": list(needs), "related": list(related), "match": match or [title.lower()],
        "locations": [],
    }  # fmt: skip


FRONTEND = {
    "title": "Frontend developer",
    "summary": "From the web's basics to React.",
    "nodes": [
        topic("internet", "How the web works", match=["http", "browser"]),
        topic("html", "HTML", needs=["internet"]),
        topic("css", "CSS", needs=["html"]),
        topic("javascript", "JavaScript", needs=["html"], match=["javascript", "closures"]),
        topic("react", "React", needs=["javascript"], match=["react"]),
        topic("components", "Components and props", parent="react", match=["props"]),
        topic("state", "State", parent="react", needs=["components"], match=["usestate"]),
        topic(
            "hooks",
            "Hooks",
            parent="react",
            needs=["state"],
            related=["javascript"],
            match=["hooks", "useeffect"],
        ),  # fmt: skip
        topic(
            "routing", "Routing", parent="react", needs=["components"], match=["react router"]
        ),  # fmt: skip
    ],
}


def by_key(found: dict, key: str) -> dict:
    return next(n for n in found["nodes"] if n["key"] == key)


def build(services, ctx, workspace, app, clock, reply, **payload) -> tuple[dict, object]:
    model = live(app, clock, ctx, agent_jobs, reply)
    try:
        services.jobs.enqueue(ctx, workspace, "map.build", payload, payload.pop("rid", "b1"))
        run_jobs(services)
    finally:
        agent_jobs.configure({})
    (made,) = [m for m in services.maps.list(ctx, workspace) if m["state"] == "proposed"]
    return services.maps.get(ctx, made["id"]), model


def test_nested_maps_check_parents_depth_and_what_a_topic_may_need():
    nodes = [dict(n) for n in FRONTEND["nodes"]]
    assert check_graph(nodes) == []
    order = topological(nodes)
    assert order.index("react") < order.index("components") < order.index("state")
    assert tree_order(nodes)[:6] == ["internet", "html", "css", "javascript", "react", "components"]

    under_itself = [*nodes[:5], {"key": "x", "parent": "y", "needs": []},
                    {"key": "y", "parent": "x", "needs": []}]  # fmt: skip
    assert "x sits under a topic that sits under it" in check_graph(under_itself)
    needs_parent = [*nodes[:5], {"key": "hooks", "parent": "react", "needs": ["react"]}]
    assert check_graph(needs_parent) == ["hooks needs react, which it sits under"]
    parent_needs_child = [*nodes[:5], {"key": "c", "parent": "react", "needs": []}]
    parent_needs_child[4] = {**nodes[4], "needs": ["c"]}
    assert check_graph(parent_needs_child) == ["the prerequisites go round in a circle"]
    deep = [{"key": f"k{i}", "parent": f"k{i - 1}" if i else "", "needs": []} for i in range(8)]
    assert any("levels deep" in p for p in check_graph(deep))
    wide = [{"key": "top", "needs": []}] + [
        {"key": f"c{i}", "parent": "top", "needs": []} for i in range(13)
    ]
    assert "top has 13 topics under it, more than 12" in check_graph(wide)


def test_a_map_from_a_goal_nests_relates_and_reads_in_order(app, services, ctx, workspace, clock):
    full, model = build(
        services, ctx, workspace, app, clock, FRONTEND,
        subject="become a frontend developer", source_ids=[], made_from="goal",
        instruction="go deep on React",
    )  # fmt: skip
    sent = model.requests[0].messages[0].content[0]["text"]
    assert "His goal: become a frontend developer" in sent
    assert "His instruction for this map: go deep on React" in sent
    assert "No sources were given" in sent
    assert full["made_from"] == "goal" and full["instruction"] == "go deep on React"
    assert full["origin"] == "built" and full["levels"] == 2 and full["topics"] == 9
    assert [n["key"] for n in full["nodes"]][4:9] == [
        "react", "components", "state", "hooks", "routing",
    ]  # fmt: skip
    react, hooks = by_key(full, "react"), by_key(full, "hooks")
    assert hooks["parent_id"] == react["id"] and hooks["depth"] == 1
    assert react["children"] == [by_key(full, k)["id"] for k in
                                 ("components", "state", "hooks", "routing")]  # fmt: skip
    assert react["progress"] == {"done": 0, "total": 4}
    assert full["progress"] == {"done": 0, "total": 8}  # topics with nothing under them
    assert all(n["general"] for n in full["nodes"])
    assert {"id": by_key(full, "javascript")["id"], "title": "JavaScript", "by": "model"} in hooks[
        "related"
    ]

    maps = services.maps
    active = maps.accept(ctx, full["id"], "a1")
    for key in ("internet", "html", "css", "javascript"):
        maps.set_status(ctx, by_key(active, key)["id"], "solid", f"s-{key}")
    after = maps.get(ctx, full["id"])
    assert after["next"]["title"] == "Components and props"  # the parent itself is a group
    for key in ("components", "state", "hooks", "routing"):
        maps.set_status(ctx, by_key(after, key)["id"], "solid", f"t-{key}")
    done = maps.get(ctx, full["id"])
    assert by_key(done, "react")["progress"] == {"done": 4, "total": 4}
    assert done["progress"] == {"done": 8, "total": 8} and done["next"] is None

    detail = maps.node(ctx, hooks["id"])
    assert detail["path"] == [{"id": react["id"], "title": "React"}]
    assert "Part of: React." in detail["learner_summary"]
    assert "Related topics elsewhere in the map: JavaScript" in detail["learner_summary"]
    parent = maps.node(ctx, react["id"])
    assert (
        "It has topics under it: Components and props, State, Hooks, Routing"
        in parent["learner_summary"]
    )


def test_without_a_model_a_goal_or_question_uses_the_starter_map_it_names(services, ctx, workspace):
    services.jobs.enqueue(
        ctx, workspace, "map.build",
        {"subject": "learn high-level design", "made_from": "goal"}, "g1",
    )  # fmt: skip
    services.jobs.enqueue(
        ctx, workspace, "map.build",
        {"subject": "When does a sliding window shrink from the left?", "made_from": "question"},
        "q1",
    )  # fmt: skip
    services.jobs.enqueue(
        ctx, workspace, "map.build", {"subject": "learn pottery", "made_from": "goal"}, "p1"
    )
    run_jobs(services)
    found = {m["title"]: m for m in services.maps.list(ctx, workspace)}
    hld = found["High-level design"]
    assert hld["origin"] == "seed" and hld["made_from"] == "goal"
    question = next(m for t, m in found.items() if t.endswith("up to Sliding window"))
    keys = [n["key"] for n in services.maps.get(ctx, question["id"])["nodes"]]
    assert keys[-1] == "sliding-window" and "two-pointers" in keys and "trees" not in keys
    with services.jobs.db.read() as conn:
        pottery = conn.execute(
            "SELECT result_json FROM jobs WHERE request_id LIKE '%p1'"
        ).fetchone()
    assert json.loads(pottery["result_json"]) == {"skipped": "needs_model"}


def test_break_this_down_waits_for_his_ok_then_goes_one_level_deeper(
    app, services, ctx, workspace, clock
):
    full, _ = build(
        services, ctx, workspace, app, clock, FRONTEND, subject="frontend", made_from="goal"
    )
    maps, breakdowns = services.maps, services.breakdowns
    maps.accept(ctx, full["id"], "a1")
    hooks = by_key(full, "hooks")
    reply = {
        "children": [
            {"key": "use-state", "title": "useState", "why": "Local state.", "needs": [],
             "related": [], "match": ["usestate"]},
            {"key": "use-effect", "title": "useEffect", "why": "Effects after render.",
             "needs": ["use-state"], "related": ["internet"], "match": ["useeffect"]},
            {"key": "custom-hooks", "title": "Custom hooks", "why": "Reuse logic.",
             "needs": ["use-effect"], "related": [], "match": ["custom hook"]},
        ]
    }  # fmt: skip
    model = live(app, clock, ctx, agent_jobs, reply)
    try:
        started = breakdowns.start(ctx, hooks["id"], "only what interviews ask", "d1")
        assert started["state"] == "building"
        assert (
            breakdowns.start(ctx, hooks["id"], "only what interviews ask", "d1")["id"]
            == (started["id"])
        )
        run_jobs(services)
    finally:
        agent_jobs.configure({})
    sent = model.requests[0].messages[0].content[0]["text"]
    assert "Break down: Hooks (React > Hooks)" in sent
    assert "His instruction: only what interviews ask" in sent
    assert "Beside it (leave these out): Components and props; State; Routing" in sent
    proposed = maps.node(ctx, hooks["id"])["breakdown"]
    assert proposed["state"] == "proposed"
    assert [c["title"] for c in proposed["children"]] == ["useState", "useEffect", "Custom hooks"]
    assert maps.get(ctx, full["id"])["topics"] == 9  # nothing added before his OK

    breakdowns.accept(ctx, proposed["id"], "ok1")
    after = maps.get(ctx, full["id"])
    assert after["topics"] == 12 and after["levels"] == 3
    effect = by_key(after, "use-effect")
    assert effect["depth"] == 2 and effect["parent_id"] == hooks["id"]
    assert effect["needs"] == [by_key(after, "use-state")["id"]]
    assert any(r["title"] == "How the web works" for r in effect["related"])
    keys = [n["key"] for n in after["nodes"]]
    assert keys.index("hooks") < keys.index("use-state") < keys.index("routing")
    assert maps.node(ctx, hooks["id"])["breakdown"] is None
    with pytest.raises(DomainError) as again:
        breakdowns.start(ctx, hooks["id"], "", "d2")
    assert again.value.code == "conflict"

    bad = {"children": [dict(c) for c in reply["children"][:2]]}
    bad["children"][0]["key"] = "react"
    shape = [{"key": n["key"], "parent": None, "needs": []} for n in after["nodes"]]
    with pytest.raises(OutputRejected):
        check_output(
            policy("map_expand"), bad,
            {"keys": [n["key"] for n in after["nodes"]], "above": ["routing", "react"],
             "shape": shape, "under": "routing"},
        )  # fmt: skip


def test_without_a_model_a_topic_breaks_down_by_his_sources_headings(services, ctx, workspace):
    article = (
        b"# Kafka partitions\n\nA topic is split into partitions.\n\n"
        b"# Kafka consumer groups\n\nEach partition goes to one consumer in a group.\n\n"
        b"# Kafka retention\n\nKafka keeps messages for a while.\n"
    )
    services.sources.ingest(ctx, workspace, SourceInput("markdown", "kafka.md", article), "s1")
    maps = services.maps
    made = maps.accept(ctx, maps.adopt_seed(ctx, workspace, "hld", "m1")["id"], "a1")
    queues = by_key(made, "queues")
    started = services.breakdowns.start(ctx, queues["id"], "", "d1")
    run_jobs(services)
    found = services.breakdowns.get(ctx, started["id"])
    assert found["state"] == "proposed"
    assert [c["title"] for c in found["children"]] == [
        "Kafka partitions", "Kafka consumer groups", "Kafka retention",
    ]  # fmt: skip
    services.breakdowns.accept(ctx, found["id"], "ok")
    group = by_key(maps.get(ctx, made["id"]), "kafka-consumer-groups")
    assert group["resources"][0]["label"] == "Kafka consumer groups"

    nothing = services.breakdowns.start(ctx, by_key(made, "requirements")["id"], "", "d2")
    run_jobs(services)
    failed = services.breakdowns.get(ctx, nothing["id"])
    assert failed["state"] == "failed" and "needs a live model" in failed["problem"]
    services.breakdowns.dismiss(ctx, failed["id"], "x1")
    assert maps.node(ctx, by_key(made, "requirements")["id"])["breakdown"] is None


class Pages:
    """Stands in for web search and the public fetcher."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, ctx, query, request_id):
        self.queries.append(query)
        return {
            "engine": "searxng",
            "results": [
                {"title": f"Page {n}", "url": f"https://example.com/hooks-{n}", "snippet": "…"}
                for n in range(7)
            ],
        }

    async def fetch(self, url):
        body = (
            b"<html><head><title>React hooks guide</title></head><body><main><h1>Hooks</h1>"
            b"<p>useEffect runs after the render commits. Its dependency array decides when"
            b" it runs again. Cleanup runs before the next effect.</p>"
            b"<h2>Rules</h2><p>Call hooks at the top level, never inside conditions.</p>"
            b"</main></body></html>"
        )
        return SourceInput("html", "React hooks guide", body, {"url": url, "final_url": url})


def test_notes_for_a_topic_find_pages_save_them_and_stay_linked(
    app, services, ctx, workspace, clock
):
    full, _ = build(
        services, ctx, workspace, app, clock, FRONTEND, subject="frontend", made_from="goal"
    )
    services.maps.accept(ctx, full["id"], "a1")
    hooks = by_key(full, "hooks")["id"]
    notes = services.topic_notes
    pages = Pages()
    notes.web, services.research.fetcher = pages, pages
    assert notes.estimate(ctx, hooks) == {"sources": 0, "needs_pages": True}
    with pytest.raises(DomainError):
        notes.make(ctx, hooks, "n0")

    import asyncio

    found = asyncio.run(notes.find_pages(ctx, hooks, "f1"))
    assert pages.queries == ["Hooks React explained"]
    assert len(found["pages"]) == 5 and found["pages"][0]["saved"] is False
    saved = asyncio.run(notes.save_pages(ctx, hooks, [found["pages"][0]["url"]], "p1"))
    assert [s["name"] for s in saved["saved"]] == ["React hooks guide"]
    topic = saved["topic"]
    assert topic["general"] is False and topic["resources"][0]["label"] == "saved page"
    assert asyncio.run(notes.find_pages(ctx, hooks, "f2"))["pages"][0]["saved"] is True

    estimate = notes.estimate(ctx, hooks)
    assert estimate["sources"] == 1 and estimate["live"] is False
    job = notes.make(ctx, hooks, "n1")["job"]
    assert services.maps.node(ctx, hooks)["notes_jobs"] == [
        {"job_id": job["id"], "state": "queued"}
    ]
    run_jobs(services)
    detail = services.maps.node(ctx, hooks)
    assert detail["notes_jobs"] == [] and len(detail["notes"]) == 1
    note = detail["notes"][0]
    learn = services.learn.start(ctx, hooks, "l1")
    assert f"note_id {note['id']}" in services.learn.context_block(ctx, learn["thread_id"])

    found = map_graph.graph(services.maps.db, services.library, ctx, workspace)
    edges = {(e["source"], e["target"], e["kind"]) for e in found["edges"]}
    source = saved["saved"][0]["source_id"]
    assert (f"n:{note['id']}", f"t:{hooks}", "about") in edges
    assert (f"n:{note['id']}", f"s:{source}", "cites") in edges
    assert (f"t:{hooks}", f"s:{source}", "cites") in edges
    assert (f"t:{by_key(full, 'react')['id']}", f"t:{hooks}", "parent") in edges


def test_the_graph_follows_typed_links_mentions_and_focus(app, services, ctx, workspace, clock):
    full, _ = build(
        services, ctx, workspace, app, clock, FRONTEND, subject="frontend", made_from="goal"
    )
    services.maps.accept(ctx, full["id"], "a1")
    library = services.library
    first = library.apply(
        ctx, workspace,
        {"type": "create_note", "kind": "my_note", "title": "Effects cheat sheet",
         "markdown": "# Effects\nCleanup first."},
        "initial", "n1",
    )  # fmt: skip
    revision = library.tree(ctx, workspace)["revision"]
    second = library.apply(
        ctx, workspace,
        {"type": "create_note", "kind": "my_note", "title": "My React notes",
         "markdown": "# React\nSee [[Effects cheat sheet|the cheat sheet]], [[Hooks]] and"
                     " [[Suspense]]. Props flow down; javascript closures matter."},
        revision, "n2",
    )  # fmt: skip
    found = map_graph.graph(services.maps.db, library, ctx, workspace)
    edges = {(e["source"], e["target"], e["kind"]) for e in found["edges"]}
    mine = f"n:{second.id}"
    hooks, js = by_key(full, "hooks")["id"], by_key(full, "javascript")["id"]
    assert (mine, f"n:{first.id}", "link") in edges
    assert (mine, f"t:{hooks}", "link") in edges
    assert (mine, "m:suspense", "link") in edges
    assert (mine, f"t:{js}", "mentions") in edges
    assert (f"t:{hooks}", f"t:{js}", "related") in edges or (
        f"t:{js}",
        f"t:{hooks}",
        "related",
    ) in edges
    assert found["counts"]["missing"] == 1

    near = map_graph.graph(services.maps.db, library, ctx, workspace, focus=f"t:{hooks}")
    assert {d["id"] for d in near["nodes"]} >= {f"t:{hooks}", mine, f"t:{js}"}
    assert f"n:{first.id}" not in {d["id"] for d in near["nodes"]}

    links = map_graph.note_links(services.maps.db, library, ctx, second.id)
    assert [(link["text"], link["target"]["kind"]) for link in links["links"]] == [
        ("the cheat sheet", "note"), ("Hooks", "topic"), ("Suspense", "missing"),
    ]  # fmt: skip
    assert any(t["node_id"] == js and t["why"] == "mentions" for t in links["topics"])


def test_the_api_builds_breaks_down_and_draws_the_graph(app, services, ctx, workspace):
    client = TestClient(app)
    made = client.post(
        "/api/v1/maps/build",
        json={"workspace_id": workspace, "subject": "learn low-level design",
              "made_from": "goal", "instruction": "keep it short", "request_id": "b1"},
        headers=HEADERS,
    )  # fmt: skip
    assert made.status_code == 202
    run_jobs(services)
    (proposed,) = client.get(f"/api/v1/maps?workspace_id={workspace}", headers=HEADERS).json()[
        "items"
    ]
    assert proposed["made_from"] == "goal" and proposed["instruction"] == "keep it short"
    client.post(f"/api/v1/maps/{proposed['id']}/accept", json={"request_id": "a"}, headers=HEADERS)
    first = client.get(f"/api/v1/maps/{proposed['id']}", headers=HEADERS).json()["nodes"][0]
    started = client.post(
        f"/api/v1/map-nodes/{first['id']}/breakdown",
        json={"instruction": "", "request_id": "d1"},
        headers=HEADERS,
    )
    assert started.status_code == 202 and started.json()["state"] == "building"
    run_jobs(services)
    assert (
        client.get(f"/api/v1/map-breakdowns/{started.json()['id']}", headers=HEADERS).json()[
            "state"
        ]
        == "failed"
    )
    estimate = client.get(f"/api/v1/map-nodes/{first['id']}/notes/estimate", headers=HEADERS)
    assert estimate.json() == {"sources": 0, "needs_pages": True}
    drawn = client.get(f"/api/v1/workspaces/{workspace}/graph", headers=HEADERS).json()
    assert drawn["counts"]["topics"] == len(
        client.get(f"/api/v1/maps/{proposed['id']}", headers=HEADERS).json()["nodes"]
    )
    assert {e["kind"] for e in drawn["edges"]} <= set(map_graph.EDGE_KINDS)


def test_the_assistant_can_propose_a_goal_map_and_a_breakdown(services, ctx, workspace):
    from assistant.agent.tools import ToolCall

    tools = {t.name: t for t in services.conversations.runner.registry._tools.values()}
    tool = tools["learning_map"]
    call = ToolCall(ctx=ctx, workspace_id=workspace, call_id="t1")
    started = tool.handler(
        call, {"action": "propose_built", "subject": "learn high-level design",
               "made_from": "goal", "instruction": "two levels"},
    )  # fmt: skip
    assert "from the goal" in started["note"]
    run_jobs(services)
    (made,) = services.maps.list(ctx, workspace)
    services.maps.accept(ctx, made["id"], "a1")
    first = services.maps.get(ctx, made["id"])["nodes"][0]
    call = ToolCall(ctx=ctx, workspace_id=workspace, call_id="t2")
    proposed = tool.handler(call, {"action": "break_down", "topic_id": first["id"]})
    assert proposed["state"] == "building"
    seen = tool.handler(
        ToolCall(ctx=ctx, workspace_id=workspace, call_id="t3"),
        {"action": "overview"},
    )
    assert seen["maps"][0]["topics"][0]["level"] == 1
