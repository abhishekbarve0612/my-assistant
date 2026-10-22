"""Misconceptions (V3 task C1): proposed only from repeated, quoted evidence; the owner
decides; deleting the evidence removes the link."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from v3_support import HEADERS, live, prompt_of, run_jobs, weak_feedback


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
    return services.workspaces.create(ctx, "Java", "w1")["id"]


@pytest.fixture
def models():
    from assistant.agent import jobs as agent_jobs

    yield agent_jobs
    agent_jobs.configure({})


HASHMAP_1 = (
    "What order does a HashMap iterate in?",
    "It iterates in the order you put the keys in.",
    "Wrong: HashMap makes no ordering promise; LinkedHashMap keeps insertion order.",
)
HASHMAP_2 = (
    "Why did your cache print entries out of order?",
    "I expected the HashMap to keep insertion order like a list.",
    "HashMap has no order. Use LinkedHashMap when order matters.",
)


def two_mistakes(app, ctx, clock, workspace):
    first = weak_feedback(app, ctx, clock, workspace, *HASHMAP_1)
    clock.advance(hours=1)
    second = weak_feedback(app, ctx, clock, workspace, *HASHMAP_2)
    return first, second


def pattern(*evidence, statement="Expects a HashMap to keep insertion order"):
    return {
        "patterns": [
            {
                "statement": statement,
                "topic": "Java collections",
                "evidence": [{"id": i, "quote": q} for i, q in evidence],
            }
        ]
    }


def test_one_mistake_is_not_a_pattern(services, app, ctx, clock, workspace, models):
    weak_feedback(app, ctx, clock, workspace, *HASHMAP_1)
    model = live(app, clock, ctx, models)
    assert services.misconceptions.scan(ctx, workspace, "scan1") is None
    assert services.misconceptions.scan_due(ctx) == 0
    run_jobs(services)
    assert model.dispatches == 0
    assert services.misconceptions.list(ctx, workspace) == []


def test_two_quoted_mistakes_become_a_proposal_the_owner_decides(
    services, app, ctx, clock, workspace, models
):
    (attempt_1, _), (attempt_2, _) = two_mistakes(app, ctx, clock, workspace)
    # Newest first: e1 is the second mistake.
    model = live(
        app,
        clock,
        ctx,
        models,
        pattern(("e2", "in the order you put the keys in"), ("e1", "keep insertion order like")),
    )
    assert services.misconceptions.scan_due(ctx) == 1
    assert services.misconceptions.scan_due(ctx) == 0  # nothing new since
    run_jobs(services)
    assert "insertion order like a list" in prompt_of(model)

    (proposal,) = services.misconceptions.list(ctx, workspace)
    assert proposal["state"] == "proposed" and proposal["origin"] == "model"
    assert {e["attempt_id"] for e in proposal["evidence"]} == {attempt_1, attempt_2}
    assert proposal["evidence"][0]["label"] in (HASHMAP_1[0], HASHMAP_2[0])

    reworded = services.misconceptions.update(
        ctx, proposal["id"], "r1", statement="I assume HashMap keeps insertion order"
    )
    assert reworded["statement"] == "I assume HashMap keeps insertion order"
    opened = services.misconceptions.decide(ctx, proposal["id"], "accept", "a1")
    assert opened["state"] == "open" and opened["opened_at"]

    # Linked evidence is not offered again.
    clock.advance(hours=1)
    weak_feedback(app, ctx, clock, workspace, "Another", "answer", "Something else wrong.")
    assert services.misconceptions.scan(ctx, workspace, "scan2") is None


def test_an_invented_quote_or_a_single_piece_of_evidence_is_rejected(
    services, app, ctx, clock, workspace, models
):
    two_mistakes(app, ctx, clock, workspace)
    live(
        app,
        clock,
        ctx,
        models,
        pattern(("e1", "HashMap sorts its keys"), ("e2", "in the order you put the keys in")),
    )
    services.misconceptions.scan(ctx, workspace, "scan1")
    run_jobs(services)
    assert services.misconceptions.list(ctx, workspace) == []

    live(app, clock, ctx, models, pattern(("e1", "insertion order"), ("e1", "keep insertion")))
    services.misconceptions.scan(ctx, workspace, "scan2")
    run_jobs(services)
    assert services.misconceptions.list(ctx, workspace) == []


def test_deleting_the_evidence_removes_the_link_and_reopens_the_question(
    services, app, ctx, clock, workspace, models
):
    (attempt_1, _), (attempt_2, _) = two_mistakes(app, ctx, clock, workspace)
    live(
        app,
        clock,
        ctx,
        models,
        pattern(("e2", "in the order you put the keys in"), ("e1", "keep insertion order like")),
    )
    services.misconceptions.scan(ctx, workspace, "scan1")
    run_jobs(services)
    (found,) = services.misconceptions.list(ctx, workspace)
    services.misconceptions.decide(ctx, found["id"], "accept", "a1")

    with app.state.db.write() as conn:
        conn.execute("DELETE FROM attempts WHERE id = ?", (attempt_1,))
    after = services.misconceptions.get(ctx, found["id"])
    assert [e["attempt_id"] for e in after["evidence"]] == [attempt_2]
    assert after["state"] == "open"

    with app.state.db.write() as conn:
        conn.execute("DELETE FROM attempts WHERE id = ?", (attempt_2,))
    after = services.misconceptions.get(ctx, found["id"])
    assert after["evidence"] == [] and after["state"] == "proposed"
    with pytest.raises(DomainError):
        services.misconceptions.decide(ctx, found["id"], "accept", "a2")


def test_dismissed_evidence_is_not_proposed_again(services, app, ctx, clock, workspace, models):
    two_mistakes(app, ctx, clock, workspace)
    live(
        app,
        clock,
        ctx,
        models,
        pattern(("e2", "in the order you put the keys in"), ("e1", "keep insertion order like")),
    )
    services.misconceptions.scan(ctx, workspace, "scan1")
    run_jobs(services)
    (found,) = services.misconceptions.list(ctx, workspace)
    services.misconceptions.decide(ctx, found["id"], "dismiss", "d1")
    assert services.misconceptions.scan(ctx, workspace, "scan2") is None
    assert services.misconceptions.scan_due(ctx) == 0


def test_the_owner_writes_and_merges_his_own_through_the_api(app, workspace, clock, ctx, models):
    client = TestClient(app)
    base = f"/api/v1/workspaces/{workspace}/misconceptions"
    first = client.post(
        base,
        json={"statement": "Mixing up == and equals", "topic": "Java", "request_id": "m1"},
        headers=HEADERS,
    ).json()
    second = client.post(
        base, json={"statement": "Using == on strings", "request_id": "m2"}, headers=HEADERS
    ).json()
    assert first["state"] == "open" and first["origin"] == "owner"
    merged = client.post(
        f"/api/v1/misconceptions/{first['id']}/merge",
        json={"other_id": second["id"], "request_id": "g1"},
        headers=HEADERS,
    )
    assert merged.status_code == 200
    items = client.get(base).json()["items"]
    assert [i["id"] for i in items] == [first["id"]]
    resolved = client.post(
        f"/api/v1/misconceptions/{first['id']}/decide",
        json={"action": "resolve", "request_id": "x1"},
        headers=HEADERS,
    ).json()
    assert resolved["state"] == "resolved" and resolved["resolved_at"]
    # Another owner's ID is not found.
    assert client.get("/api/v1/misconceptions/nope").status_code == 404
