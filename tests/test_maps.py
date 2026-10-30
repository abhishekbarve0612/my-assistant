"""Learning maps (whole-app plan R3): seeds, proposals, record links, evidence and the builder."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.maps.seeds import check_graph, seeds, topological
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
    return services.workspaces.create(ctx, "DSA prep", "w1")["id"]


def node(found: dict, key: str) -> dict:
    return next(n for n in found["nodes"] if n["key"] == key)


def test_every_seed_is_a_valid_graph_in_teaching_order():
    found = seeds()
    assert set(found) == {"dsa", "java_spring", "lld", "hld"}
    for s in found.values():
        assert check_graph(s["nodes"]) == []
        assert all(n["why"] and n["match"] for n in s["nodes"])
    assert check_graph(
        [{"key": "a", "needs": ["b"]}, {"key": "b", "needs": ["a"]}, {"key": "c", "needs": []}]
    ) == ["the prerequisites go round in a circle"]
    assert topological([{"key": "b", "needs": ["a"]}, {"key": "a", "needs": []}]) == ["a", "b"]


def test_legacy_right_checks_do_not_establish_independent_strength(services, ctx, workspace, clock):
    proposed = services.maps.adopt_seed(ctx, workspace, "dsa", "legacy-map")
    topic_id = proposed["nodes"][0]["id"]
    for index in range(3):
        session = services.learn.start(ctx, topic_id, f"legacy-session-{index}")
        thread = session["thread_id"]
        services.learn.finish_step(ctx, thread, "warm_up")
        services.learn.finish_step(ctx, thread, "explain")
        services.learn.finish_step(ctx, thread, "check", question="What grows?", outcome="right")
        clock.advance(days=1)
    assert services.maps.node(ctx, topic_id)["evidence"]["state"] == "practising"


def test_a_seed_is_proposed_until_accepted_and_next_follows_prerequisites(services, ctx, workspace):
    maps = services.maps
    proposed = maps.adopt_seed(ctx, workspace, "dsa", "m1")
    assert proposed["state"] == "proposed" and proposed["origin"] == "seed"
    assert maps.adopt_seed(ctx, workspace, "dsa", "m2")["id"] == proposed["id"]
    assert maps.active(ctx, workspace) == []
    active = maps.accept(ctx, proposed["id"], "a1")
    assert active["state"] == "active" and active["counts"]["new"] == 20
    assert active["next"]["title"] == "Big-O and complexity budgets"

    maps.set_status(ctx, node(active, "complexity")["id"], "solid", "s1")
    after = maps.get(ctx, active["id"])
    assert after["next"]["title"] == "Arrays and hashing"
    maps.set_status(ctx, node(after, "two-pointers")["id"], "learning", "s2")
    assert maps.get(ctx, active["id"])["next"]["title"] == "Two pointers"
    with pytest.raises(DomainError):
        maps.set_status(ctx, node(after, "stack")["id"], "mastered", "s3")


def test_records_link_by_their_words_and_evidence_follows_fixed_rules(
    services, ctx, workspace, clock
):
    maps, recall = services.maps, services.recall
    active = maps.accept(ctx, maps.adopt_seed(ctx, workspace, "dsa", "m1")["id"], "a1")
    (item,) = recall.propose(
        ctx,
        workspace,
        [{"question": "When does a sliding window shrink from the left?", "answer_hint": ""}],
        _origin(services, ctx, workspace),
        "p1",
    )
    recall.accept(ctx, item.id, "k1")
    window = maps.node(ctx, node(maps.get(ctx, active["id"]), "sliding-window")["id"])
    assert [link["kind"] for link in window["linked"]] == ["recall_item"]
    assert window["evidence"]["state"] == "not_started"

    clock.advance(days=1)
    recall.record_result(ctx, item.id, None, "r1", result="wrong")
    shaky = maps.node(ctx, window["id"])
    assert shaky["evidence"]["state"] == "shaky" and shaky["suggestion"] == "learning"
    assert "sliding window" in shaky["learner_summary"].lower()
    assert "Prerequisites not yet solid: Two pointers" in shaky["learner_summary"]

    for n in range(3):
        clock.advance(days=1 + n * 2)
        recall.record_result(ctx, item.id, None, f"g{n}", result="right")
    clock.advance(days=22)
    later = maps.node(ctx, window["id"])
    assert later["evidence"]["practice"] == 4
    assert later["evidence"]["state"] in ("solid", "fading")

    labs = maps.node(ctx, node(maps.get(ctx, active["id"]), "complexity")["id"])
    assert labs["linked"] == []  # the DSA seed names no labs


def _origin(services, ctx, workspace) -> dict:
    source = services.sources.ingest(
        ctx, workspace, SourceInput("markdown", "windows.md", b"# Windows\n\nText."), "src1"
    )
    return {"kind": "source", "id": source.source_id, "revision": source.revision}


def test_his_link_replaces_a_matched_one(services, ctx, workspace):
    maps, recall = services.maps, services.recall
    active = maps.accept(ctx, maps.adopt_seed(ctx, workspace, "dsa", "m1")["id"], "a1")
    (item,) = recall.propose(
        ctx, workspace, [{"question": "Binary search on the answer?", "answer_hint": ""}],
        _origin(services, ctx, workspace), "p1",
    )  # fmt: skip
    recall.accept(ctx, item.id, "k1")
    heaps = node(maps.get(ctx, active["id"]), "heaps")["id"]
    maps.link(ctx, heaps, "recall_item", item.id, "l1")
    found = maps.get(ctx, active["id"])
    assert [x["by"] for x in maps.node(ctx, heaps)["linked"]] == ["owner"]
    assert maps.node(ctx, node(found, "binary-search")["id"])["linked"] == []


def test_the_api_lists_seeds_and_adopts_one(app, services, ctx, workspace):
    client = TestClient(app)
    seeds_ = client.get("/api/v1/maps/seeds", headers=HEADERS).json()["items"]
    assert {s["id"] for s in seeds_} == {"dsa", "java_spring", "lld", "hld"}
    made = client.post(
        "/api/v1/maps/seed",
        json={"workspace_id": workspace, "seed": "hld", "request_id": "x1"},
        headers=HEADERS,
    )
    assert made.status_code == 201
    accepted = client.post(
        f"/api/v1/maps/{made.json()['id']}/accept", json={"request_id": "x2"}, headers=HEADERS
    ).json()
    caching = node(accepted, "caching")
    detail = client.get(f"/api/v1/map-nodes/{caching['id']}", headers=HEADERS).json()
    assert {x["id"] for x in detail["linked"] if x["kind"] == "lab"} == {"cache", "cache-eviction"}
    listed = client.get(f"/api/v1/maps?workspace_id={workspace}", headers=HEADERS).json()
    assert [m["title"] for m in listed["items"]] == ["High-level design"]


ARTICLE = b"""# Hashing

Hash functions map keys to buckets.

# Collisions

Chaining and open addressing handle two keys in one bucket.

# Resizing

When the load factor passes a limit the table doubles.

# Consistent hashing

Keys and servers sit on one ring.
"""


def test_without_a_model_the_builder_makes_a_map_from_the_headings(services, ctx, workspace):
    services.sources.ingest(ctx, workspace, SourceInput("markdown", "hash.md", ARTICLE), "s1")
    services.jobs.enqueue(
        ctx, workspace, "map.build", {"subject": "Hash tables", "source_ids": []}, "b1"
    )
    run_jobs(services)
    (made,) = services.maps.list(ctx, workspace)
    assert made["origin"] == "headings" and made["state"] == "proposed"
    full = services.maps.get(ctx, made["id"])
    assert [n["title"] for n in full["nodes"]] == [
        "Hashing", "Collisions", "Resizing", "Consistent hashing",
    ]  # fmt: skip
    assert full["nodes"][0]["resources"][0]["kind"] == "location"


def test_a_built_map_must_cite_sections_it_was_given(app, services, ctx, workspace, clock):
    services.sources.ingest(ctx, workspace, SourceInput("markdown", "hash.md", ARTICLE), "s1")
    with services.workspaces.db.read() as conn:
        sections = conn.execute(
            "SELECT source_id, location_id FROM source_chunks ORDER BY rowid"
        ).fetchall()
    good = {
        "title": "Hash tables",
        "summary": "From buckets to rings.",
        "nodes": [
            {"key": "hashing", "title": "Hash functions", "why": "Everything starts here.",
             "parent": "", "needs": [], "related": [], "match": ["hash function"],
             "locations": [dict(sections[0])]},
            {"key": "collisions", "title": "Collisions", "why": "Two keys, one bucket.",
             "parent": "", "needs": ["hashing"], "related": [], "match": ["collision"],
             "locations": []},
            {"key": "collision-handling", "title": "Collisions", "why": "Duplicate.",
             "parent": "", "needs": ["hashing"], "related": [], "match": ["chaining"],
             "locations": []},
            {"key": "rings", "title": "Consistent hashing", "why": "Servers come and go.",
             "parent": "", "needs": ["collisions"], "related": [],
             "match": ["consistent hashing"], "locations": []},
        ],
    }  # fmt: skip
    bad = json.loads(json.dumps(good))
    bad["nodes"][0]["locations"] = [{"source_id": "nope", "location_id": "x"}]
    model = live(app, clock, ctx, agent_jobs, good)
    try:
        services.jobs.enqueue(
            ctx, workspace, "map.build", {"subject": "Hash tables", "source_ids": []}, "b1"
        )
        run_jobs(services)
    finally:
        agent_jobs.configure({})
    assert "Sections of his sources" in model.requests[0].messages[0].content[0]["text"]
    (made,) = services.maps.list(ctx, workspace)
    full = services.maps.get(ctx, made["id"])
    assert made["origin"] == "built"
    assert [n["key"] for n in full["nodes"]] == ["hashing", "collisions", "rings"]  # merged
    assert full["nodes"][0]["resources"][0]["source_id"] == sections[0]["source_id"]
    assert full["nodes"][1]["general"] is True

    from assistant.agent.policies import OutputRejected, check_output, policy

    with pytest.raises(OutputRejected):
        check_output(policy("map_outline"), bad, {"locations": [tuple(s) for s in sections]})


def test_learn_mode_keeps_the_step_order_on_the_server(app, services, ctx, workspace, clock):
    maps, learn = services.maps, services.learn
    active = maps.accept(ctx, maps.adopt_seed(ctx, workspace, "dsa", "m1")["id"], "a1")
    window = node(active, "sliding-window")["id"]
    session = learn.start(ctx, window, "l1")
    assert learn.start(ctx, window, "l1")["id"] == session["id"]
    thread = session["thread_id"]
    assert session["step"] == "warm_up"
    assert maps.node(ctx, window)["status"] == "learning"

    block = learn.context_block(ctx, thread)
    assert "## Learn mode: Sliding window" in block and "Step 1 of 4: warm up" in block
    slow, volatile = services.conversations.context_layers(ctx, workspace, thread, "tutor", "go")
    assert volatile.endswith(block)

    with pytest.raises(DomainError) as skipped:
        learn.finish_step(ctx, thread, "check")
    assert skipped.value.details == {"step": "warm_up"}
    learn.finish_step(ctx, thread, "warm_up", "Knows two pointers.")
    learn.finish_step(ctx, thread, "explain")
    with pytest.raises(DomainError):
        learn.finish_step(ctx, thread, "check", question="Shrink when?")  # no outcome
    again = learn.finish_step(ctx, thread, "check", question="Longest run of k ones?",
                              outcome="wrong")  # fmt: skip
    assert again["step"] == "explain" and again["explains"] == 1
    assert "another way" in learn.context_block(ctx, thread)
    learn.finish_step(ctx, thread, "explain")
    learn.finish_step(ctx, thread, "check", question="Smallest window with sum k?",
                      outcome="right")  # fmt: skip
    finished = learn.finish_step(ctx, thread, "wrap", "Next: binary search.")
    assert finished["step"] == "done" and finished["ended_at"]
    assert "finished" in learn.context_block(ctx, thread)
    evidence = maps.node(ctx, window)["evidence"]
    assert evidence["practice"] == 2 and evidence["state"] == "shaky"  # one wrong, one right

    assert learn.end(ctx, thread)["state"] == "ended"
    assert learn.for_thread(ctx, thread) is None and learn.context_block(ctx, thread) == ""


def test_learn_mode_from_the_api_and_the_tool_set(app, services, ctx, workspace):
    from assistant.agent.loop import run_agent  # noqa: F401  (learn_step is hidden outside it)

    client = TestClient(app)
    active = services.maps.accept(
        ctx, services.maps.adopt_seed(ctx, workspace, "lld", "m1")["id"], "a1"
    )
    first = active["nodes"][0]
    made = client.post(
        f"/api/v1/map-nodes/{first['id']}/learn", json={"request_id": "x1"}, headers=HEADERS
    )
    assert made.status_code == 201
    thread = made.json()["thread_id"]
    got = client.get(f"/api/v1/threads/{thread}/learn", headers=HEADERS).json()
    assert got["session"]["step"] == "warm_up"
    ended = client.post(f"/api/v1/threads/{thread}/learn/end", headers=HEADERS).json()
    assert ended["session"]["state"] == "ended"
    assert client.get(f"/api/v1/threads/{thread}/learn", headers=HEADERS).json() == {
        "session": None
    }


def test_the_web_fixture_has_the_shape_the_server_returns():
    """The web app's fake server replays maps-contract.json; re-record it when this fails
    (uv run python scripts/export-maps-contract.py)."""
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "export_maps", root / "scripts/export-maps-contract.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def shape(value):
        if isinstance(value, dict):
            return {k: shape(v) for k, v in value.items()}
        if isinstance(value, list):
            return [shape(value[0])] if value else []
        return type(value).__name__

    committed = json.loads((root / "web/src/api/__fixtures__/maps-contract.json").read_text())
    assert shape(json.loads(module.record())) == shape(committed)
