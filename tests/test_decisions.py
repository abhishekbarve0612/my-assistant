"""The Thinking Partner role and the decision journal (V3 task D3)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.agent.policies import policy
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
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
    return services.workspaces.create(ctx, "Career", "w1")["id"]


KAFKA = {
    "question": "Learn Kafka now, or go deeper on Spring first?",
    "assumptions": ["Backend roles I want ask for Kafka", "I can give it 4 hours a week"],
    "options": ["Kafka now", "Spring first", "A one-week Kafka taster"],
    "chosen": "A one-week Kafka taster",
    "experiment": "Build a producer and consumer for a toy order service.",
    "expected": "I'll know whether it's worth a month.",
}


def test_the_thinking_partner_is_a_conversation_role(services, ctx, workspace):
    thread = services.workspaces.create_thread(ctx, workspace, "Kafka?", "thinking_partner", "t1")
    assert thread["role"] == "thinking_partner"
    text = policy("thinking_partner").system_blocks[0].text
    assert "Role: Thinking partner." in text
    assert "never as independent opinions or evidence" in text


def test_a_decision_needs_an_assumption_and_a_choice_among_its_options(services, ctx, workspace):
    with pytest.raises(DomainError, match="assumption"):
        services.decisions.create(ctx, workspace, "d0", **{**KAFKA, "assumptions": ["  "]})
    with pytest.raises(DomainError, match="one of the options"):
        services.decisions.create(ctx, workspace, "d1", **{**KAFKA, "chosen": "Rust"})
    with pytest.raises(DomainError, match="within the next year"):
        services.decisions.create(ctx, workspace, "d2", **KAFKA, review_on="2026-10-01")


def test_the_review_date_becomes_a_reminder_and_the_review_records_what_held(
    services, ctx, clock, workspace
):
    made = services.decisions.create(ctx, workspace, "d1", **KAFKA, review_on="2026-11-05")
    assert made["state"] == "decided" and [a["held"] for a in made["assumptions"]] == [None, None]
    action = services.coaching.get_action(ctx, made["review_action_id"])
    assert action["kind"] == "todo" and action["state"] == "accepted"
    assert action["title"].startswith("Review your decision: Learn Kafka now")

    # The reminder machinery picks it up for the morning of the review date (09:00 IST).
    planned = services.reminders.plan(ctx, datetime(2026, 11, 4, 12, 0, tzinfo=UTC))
    (reminder,) = [r for r in planned if r.target_id == action["id"]]
    assert reminder.due_at == datetime(2026, 11, 5, 3, 30, tzinfo=UTC)

    with pytest.raises(DomainError):
        services.decisions.review(ctx, made["id"], "It was worth it.", [True], "r0")
    reviewed = services.decisions.review(
        ctx, made["id"], "The taster showed Kafka is worth a month.", [True, False], "r1"
    )
    assert reviewed["state"] == "reviewed" and reviewed["outcome"].startswith("The taster")
    assert [a["held"] for a in reviewed["assumptions"]] == [True, False]
    assert reviewed["expected"] == "I'll know whether it's worth a month."
    assert services.coaching.get_action(ctx, action["id"])["state"] == "completed"


def test_the_api_saves_and_lists_decisions(app, workspace):
    client = TestClient(app)
    made = client.post(
        f"/api/v1/workspaces/{workspace}/decisions",
        json={**KAFKA, "request_id": "d1"},
        headers=HEADERS,
    )
    assert made.status_code == 201 and made.json()["review_on"] is None
    listed = client.get(f"/api/v1/workspaces/{workspace}/decisions").json()["items"]
    assert [d["question"] for d in listed] == [KAFKA["question"]]
