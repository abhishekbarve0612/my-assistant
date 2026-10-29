"""Today's session (whole-app plan R5): warm-up, one topic to learn, one practice item, close."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.session import interleave
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.sources.models import SourceInput
from v3_support import HEADERS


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
    return services.workspaces.create(ctx, "System design", "w1")["id"]


QUESTIONS = [
    "Why does an index make lookups faster?",
    "When is a b-tree index slower than a full scan?",
    "What does stateless mean for http servers?",
]


def setup_day(services, ctx, workspace, clock):
    maps, recall = services.maps, services.recall
    active = maps.accept(ctx, maps.adopt_seed(ctx, workspace, "hld", "m1")["id"], "a1")
    ids = {n["key"]: n["id"] for n in active["nodes"]}
    for key, status in (("requirements", "solid"), ("client-server", "solid"),
                        ("api-design", "skip"), ("databases", "solid")):  # fmt: skip
        maps.set_status(ctx, ids[key], status, f"s-{key}")
    source = services.sources.ingest(
        ctx, workspace, SourceInput("markdown", "db.md", b"# Indexes\n\nText."), "src1"
    )
    origin = {"kind": "source", "id": source.source_id, "revision": source.revision}
    items = recall.propose(
        ctx, workspace, [{"question": q, "answer_hint": ""} for q in QUESTIONS], origin, "p1"
    )
    for n, item in enumerate(items):
        recall.accept(ctx, item.id, f"k{n}")
    clock.advance(days=3)
    maps.get(ctx, active["id"])  # relinks the new recall items
    return ids


def test_the_session_is_planned_from_records_and_walked_in_order(services, ctx, workspace, clock):
    ids = setup_day(services, ctx, workspace, clock)
    sessions = services.daily_sessions
    today = sessions.today(ctx)
    assert today["workspace_id"] == workspace and today["state"] == "planned"
    kinds = [p["kind"] for p in today["parts"]]
    assert kinds == ["warm_up", "learn", "lab", "close"]
    warm = today["parts"][0]["items"]
    assert [w["topic"] for w in warm] == ["Indexes", "Clients, servers and HTTP", "Indexes"]
    learn = today["parts"][1]
    assert learn["node_id"] == ids["indexing"] and learn["minutes"] == 14
    assert today["parts"][2]["lab_id"] == "btree-index"
    assert sessions.today(ctx)["id"] == today["id"]  # planned once a day

    shorter = sessions.today(ctx, workspace, minutes=60)
    assert shorter["id"] == today["id"] and shorter["parts"][1]["minutes"] == 27

    with pytest.raises(DomainError):
        sessions.step(ctx, today["id"], 0)  # not started
    sessions.start(ctx, today["id"])
    with pytest.raises(DomainError):
        sessions.step(ctx, today["id"], 1)
    assert sessions.step(ctx, today["id"], 0)["step"] == 1
    assert sessions.today(ctx, workspace, minutes=20)["minutes"] == 60  # started: no re-plan
    closed = sessions.close(ctx, today["id"], "Indexes clicked.")
    assert closed["state"] == "closed" and closed["note"] == "Indexes clicked."
    with pytest.raises(DomainError):
        sessions.start(ctx, today["id"])


def test_a_due_dsa_revisit_comes_before_a_lab(services, ctx, workspace, clock):
    setup_day(services, ctx, workspace, clock)
    now = clock.now().isoformat()
    with services.workspaces.db.write() as conn:
        conn.execute(
            "INSERT INTO dsa_problems (id, owner_id, origin, slug, number, title, difficulty,"
            " statement, created_at, updated_at) VALUES ('p1', ?, 'paste', 'two-sum', 1,"
            " 'Two Sum', 'Easy', 'Find two numbers.', ?, ?)",
            (ctx.owner_id, now, now),
        )
        conn.execute(
            "INSERT INTO dsa_revisits (id, owner_id, workspace_id, problem_id, stage, due_on,"
            " state, created_at, updated_at) VALUES ('r1', ?, ?, 'p1', 0, '2000-01-01',"
            " 'active', ?, ?)",
            (ctx.owner_id, workspace, now, now),
        )
    practice = services.daily_sessions.today(ctx)["parts"][2]
    assert practice["kind"] == "dsa_revisit" and practice["title"] == "Re-solve 1. Two Sum"


def test_interleave_keeps_order_but_splits_topics():
    items = [("a", 1), ("a", 2), ("b", 3), (None, 4), ("a", 5)]
    assert interleave(items, lambda x: x[0]) == [("a", 1), ("b", 3), ("a", 2), (None, 4), ("a", 5)]


def test_the_api_plans_starts_steps_and_closes(app, services, ctx, workspace, clock):
    setup_day(services, ctx, workspace, clock)
    client = TestClient(app)
    got = client.get(f"/api/v1/today/session?workspace_id={workspace}", headers=HEADERS).json()
    sid = got["id"]
    assert client.post(f"/api/v1/today/session/{sid}/start", headers=HEADERS).json()["state"] == (
        "active"
    )
    stepped = client.post(f"/api/v1/today/session/{sid}/step", json={"done": 0}, headers=HEADERS)
    assert stepped.json()["step"] == 1
    closed = client.post(
        f"/api/v1/today/session/{sid}/close", json={"note": "ok"}, headers=HEADERS
    ).json()
    assert closed["state"] == "closed"
    assert client.get("/api/v1/today/session?minutes=5", headers=HEADERS).status_code == 422
