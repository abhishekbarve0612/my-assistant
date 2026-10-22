"""Repairing an earlier answer (V3 task D4): his own revision is a new attempt that leaves
the original alone, and the assistant's version comes only after he has tried or asked."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from v3_support import HEADERS, live, run_jobs, weak_feedback

ANSWER = "HashMap keeps the order you put things in, so it is fine for this."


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

    agent_jobs.configure({})
    yield agent_jobs
    agent_jobs.configure({})


@pytest.fixture
def original(app, ctx, clock, workspace):
    attempt, _ = weak_feedback(
        app, ctx, clock, workspace, "Which map keeps insertion order?", ANSWER,
        "HashMap makes no promise about order.",
    )  # fmt: skip
    return attempt


def test_his_revision_is_a_new_attempt_and_the_original_stays(app, services, ctx, original, models):
    client = TestClient(app)
    made = client.post(
        f"/api/v1/attempts/{original}/revisions",
        json={"answer": "LinkedHashMap keeps insertion order; HashMap does not.",
              "hints_used": 0, "request_id": "r1"},
        headers=HEADERS,
    )  # fmt: skip
    assert made.status_code == 201
    revision = made.json()
    assert revision["id"] != original and revision["revises_id"] == original
    before = services.learning.get_attempt(ctx, original)
    assert before["answer"] == ANSWER and before["revised_by"] == [revision["id"]]

    with pytest.raises(DomainError):
        services.revisions.request_rewrite(ctx, revision["id"], True, "w-rev")


def test_a_better_version_waits_until_he_tries_or_asks(services, ctx, original, models):
    with pytest.raises(DomainError) as refused:
        services.revisions.request_rewrite(ctx, original, False, "rw1")
    assert refused.value.code == "conflict"
    asked = services.revisions.request_rewrite(ctx, original, True, "rw2")
    assert asked["state"] == "queued" and asked["after"] == "asked"
    run_jobs(services)
    shown = services.revisions.rewrite(ctx, original)
    assert shown["state"] == "no_model" and shown["text"] is None  # nothing invented


def test_after_trying_the_version_comes_with_quoted_notes(
    app, services, ctx, clock, original, models
):
    services.revisions.revise(ctx, original, "LinkedHashMap, I think.", 0, "r1")
    run_jobs(services)  # his revision's feedback, with no model configured
    live(
        app, clock, ctx, models,
        {"improved_answer": "Use LinkedHashMap: it keeps insertion order. HashMap promises "
         "no order at all.",
         "notes": [{"quote": "HashMap keeps the order you put things in",
                    "change": "HashMap makes no order promise."}]},
    )  # fmt: skip
    made = services.revisions.request_rewrite(ctx, original, False, "rw1")
    assert made["after"] == "tried"
    run_jobs(services)
    shown = services.revisions.rewrite(ctx, original)
    assert shown["state"] == "ready" and "LinkedHashMap" in shown["text"]
    assert shown["notes"][0]["quote"] == "HashMap keeps the order you put things in"


def test_a_note_that_misquotes_the_original_is_rejected(
    app, services, ctx, clock, original, models
):
    live(
        app, clock, ctx, models,
        {"improved_answer": "Use LinkedHashMap.",
         "notes": [{"quote": "TreeMap is always sorted", "change": "Not what you wrote."}]},
    )  # fmt: skip
    services.revisions.request_rewrite(ctx, original, True, "rw1")
    run_jobs(services)
    shown = services.revisions.rewrite(ctx, original)
    assert shown["state"] == "rejected" and shown["text"] is None
