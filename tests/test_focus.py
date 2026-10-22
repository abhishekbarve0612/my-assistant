"""Session purpose (V3 task D1): an intention per thread, and tangents parked only on the
owner's tap, linked to their message, and turned into a to-do or a thread."""

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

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
    return services.workspaces.create(ctx, "Spring", "w1")["id"]


@pytest.fixture
def thread(services, ctx, workspace):
    return services.workspaces.create_thread(ctx, workspace, "Transactions", "tutor", "t1")["id"]


def message(app, ctx, thread, workspace, text="What about Kafka though?"):
    """An owner message in the thread, written directly."""
    turn, mid = uuid.uuid4().hex, uuid.uuid4().hex
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " user_message_id, created_at) VALUES (?, ?, ?, ?, ?, 'tutor', 'completed', ?,"
            " '2026-10-22T04:30:00Z')",
            (turn, ctx.owner_id, thread, workspace, turn, mid),
        )
        conn.execute(
            "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text, state,"
            " created_at) VALUES (?, ?, ?, ?, 1, 'user', ?, 'complete', '2026-10-22T04:30:00Z')",
            (mid, ctx.owner_id, thread, turn, text),
        )
    return mid


def test_the_intention_reaches_the_turn_and_he_marks_it(services, ctx, workspace, thread):
    set_ = services.focus.set_intention(ctx, thread, "Understand propagation levels", "i1")
    assert set_["status"] == "open" and set_["status_text"] == "not marked yet"
    _, volatile = services.conversations.context_layers(ctx, workspace, thread, "tutor", "q")
    assert "The owner's intention for this session: Understand propagation levels" in volatile
    assert "park_tangent" in volatile

    closed = services.focus.close_intention(ctx, thread, "partly", "c1")
    assert closed["status"] == "partly" and closed["closed_at"]
    _, volatile = services.conversations.context_layers(ctx, workspace, thread, "tutor", "q")
    assert "intention" not in volatile  # a closed intention no longer steers the turn


def test_the_bookmark_shows_the_session_intention(app, services, ctx, workspace, thread):
    services.focus.set_intention(ctx, thread, "Understand propagation levels", "i1")
    session = services.study_sessions.current(ctx)
    services.focus.close_intention(ctx, thread, "met", "c1")
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO bookmarks (owner_id, workspace_id, revision, resolved_json, next_step,"
            " refs_json, origin, study_session_id, created_at) VALUES (?, ?, 'r1', '[]',"
            " 'Try REQUIRES_NEW', '[]', 'fallback', ?, '2026-10-22T05:00:00Z')",
            (ctx.owner_id, workspace, session),
        )
    bookmark = services.continuity.resume(ctx, workspace)
    (intention,) = bookmark.intentions
    assert intention["text"] == "Understand propagation levels"
    assert intention["status_text"] == "done" and intention["thread_title"] == "Transactions"


def test_the_assistant_only_offers_to_park_and_he_decides(app, services, ctx, workspace, thread):
    mid = message(app, ctx, thread, workspace)
    registry = services.conversations.runner.registry
    outcome = asyncio.run(
        registry.execute(
            ctx,
            workspace,
            "call-1",
            "park_tangent",
            {"text": "Kafka exactly-once delivery"},
            thread_id=thread,
            message_id=mid,
        )
    )
    assert outcome["ok"] and outcome["result"]["state"] == "proposed"
    (offer,) = services.focus.tangents(ctx, workspace)
    assert offer["message_id"] == mid and offer["origin"] == "assistant"

    parked = services.focus.decide(ctx, offer["id"], "park", "p1")
    assert parked["state"] == "parked"
    todo = services.focus.convert(ctx, offer["id"], "todo", "v1")
    assert todo["state"] == "converted" and todo["converted_kind"] == "todo"
    (action,) = [
        a for a in services.coaching.list_actions(ctx, workspace) if a["id"] == todo["converted_id"]
    ]
    assert action["state"] == "accepted" and action["created_by"] == "owner"
    assert services.focus.tangents(ctx, workspace) == []

    no_thread = asyncio.run(
        registry.execute(ctx, workspace, "call-2", "park_tangent", {"text": "Something"})
    )
    assert not no_thread["ok"]


def test_he_parks_one_himself_and_it_becomes_a_thread(app, services, ctx, workspace, thread):
    client = TestClient(app)
    mid = message(app, ctx, thread, workspace)
    made = client.post(
        f"/api/v1/threads/{thread}/tangents",
        json={"text": "Kafka exactly-once delivery", "message_id": mid, "request_id": "p1"},
        headers=HEADERS,
    )
    assert made.status_code == 201 and made.json()["state"] == "parked"
    converted = client.post(
        f"/api/v1/tangents/{made.json()['id']}/convert",
        json={"to": "thread", "request_id": "v1"},
        headers=HEADERS,
    ).json()
    titles = [t["title"] for t in services.workspaces.list_threads(ctx, workspace)]
    assert converted["converted_kind"] == "thread" and "Kafka exactly-once delivery" in titles

    other = services.workspaces.create_thread(ctx, workspace, "Other", "tutor", "t2")["id"]
    with pytest.raises(DomainError):
        services.focus.park(ctx, other, mid, "Not this thread's message", "p2")


def test_a_preference_applies_only_once_confirmed_and_removing_it_changes_the_next_turn(
    app, services, ctx, workspace, thread
):
    mid = message(app, ctx, thread, workspace, "Too long, keep it short please")
    proposed = services.preferences.propose(ctx, workspace, "p1", preset="shorter", message_id=mid)
    assert proposed["state"] == "proposed" and proposed["text"] == "Keep answers shorter."
    slow, _ = services.conversations.context_layers(ctx, workspace, thread, "tutor", "q")
    assert "Keep answers shorter." not in slow  # never inferred silently

    services.preferences.decide(ctx, proposed["id"], "confirm", "c1")
    slow, _ = services.conversations.context_layers(ctx, workspace, thread, "tutor", "q")
    assert "How the owner asked to have things explained" in slow
    assert "Keep answers shorter." in slow

    services.preferences.decide(ctx, proposed["id"], "remove", "r1")
    slow, _ = services.conversations.context_layers(ctx, workspace, thread, "tutor", "q")
    assert "Keep answers shorter." not in slow
    assert services.preferences.list(ctx, workspace) == []


def test_the_assistant_can_only_propose_a_preference(app, services, ctx, workspace, thread):
    client = TestClient(app)
    registry = services.conversations.runner.registry
    outcome = asyncio.run(
        registry.execute(
            ctx, workspace, "call-1", "propose_preference", {"text": "Show code first."},
            thread_id=thread,
        )
    )  # fmt: skip
    assert outcome["ok"] and outcome["result"]["state"] == "proposed"
    (item,) = client.get(f"/api/v1/workspaces/{workspace}/preferences").json()["items"]
    assert item["origin"] == "assistant"
    again = client.post(
        f"/api/v1/workspaces/{workspace}/preferences",
        json={"text": "Show code first.", "request_id": "dup"},
        headers=HEADERS,
    ).json()
    assert again["id"] == item["id"]  # the same wish is not stored twice
    confirmed = client.post(
        f"/api/v1/preferences/{item['id']}/decide",
        json={"action": "confirm", "request_id": "c1"},
        headers=HEADERS,
    ).json()
    assert confirmed["state"] == "active"


def test_he_picks_a_voice_from_the_short_list(app, services, ctx):
    client = TestClient(app)
    changed = client.patch(
        "/api/v1/settings", json={"voice": "socratic", "request_id": "v1"}, headers=HEADERS
    )
    assert changed.status_code == 200 and changed.json()["voice"] == "socratic"
    bad = client.patch(
        "/api/v1/settings", json={"voice": "pirate", "request_id": "v2"}, headers=HEADERS
    )
    assert bad.status_code == 422
