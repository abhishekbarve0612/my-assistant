"""The debrief through the app: its routes, the feedback log route, and the two lines it adds
to the Telegram morning message."""

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.telegram.digests import TelegramDigests
from debrief_support import at, check, dsa_session, flag, goal, problem, verdict
from v3_support import HEADERS, run_jobs


@pytest.fixture
def app(tmp_path, clock):
    agent_jobs.configure({})
    yield create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    agent_jobs.configure({})


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "DSA", "w1")["id"]


def seed(app, ctx, workspace):
    with app.state.db.write() as conn:
        for n, days in ((485, 1), (1004, 2)):
            p = problem(conn, ctx.owner_id, n, f"Problem {n}")
            dsa_session(conn, ctx.owner_id, workspace, p, at(days), [
                flag("no_clarifying", "so I'll loop"),
                check("explanation", "sound", "I reset the count on every zero"),
                verdict(),
            ])  # fmt: skip
        goal(conn, ctx.owner_id, workspace)


def test_the_routes_show_today_settings_history_and_evidence(app, services, ctx, workspace):
    client = TestClient(app)
    assert client.get("/api/v1/debriefs/today").json() == {"debrief": None}
    seed(app, ctx, workspace)
    services.debriefs.tick(ctx)
    run_jobs(services)
    today = client.get("/api/v1/debriefs/today").json()["debrief"]
    assert today["state"] == "ready" and today["went_well"] and today["noticed"]
    # No weekly minutes are set, so the tasks stay on the card rather than in the plan.
    assert today["tasks"] and {t["state"] for t in today["tasks"]} == {"card_only"}
    got = client.get(f"/api/v1/debriefs/{today['id']}").json()
    assert got["id"] == today["id"]
    assert client.get("/api/v1/debriefs").json()["items"][0]["id"] == today["id"]
    assert client.get("/api/v1/debriefs/day/2026-10-22").json()["items"][0]["id"] == today["id"]

    settings = client.put(
        "/api/v1/debriefs/settings", json={"tone": "gentle", "max_tasks": 2}, headers=HEADERS
    )
    assert settings.json()["tone"] == "gentle" and settings.json()["max_tasks"] == 2
    bad = client.put("/api/v1/debriefs/settings", json={"max_tasks": 9}, headers=HEADERS)
    assert bad.status_code == 422

    tapped = client.post(
        f"/api/v1/debriefs/{today['id']}/feedback", json={"kind": "too_much"}, headers=HEADERS
    )
    assert tapped.status_code == 200
    assert client.get("/api/v1/debriefs/settings").json()["max_tasks"] == 1

    mistakes = client.get("/api/v1/evidence", params={"polarity": "mistake"}).json()["items"]
    assert mistakes and {e["polarity"] for e in mistakes} == {"mistake"}
    assert client.get("/api/v1/evidence", params={"days": 500}).status_code == 422

    ran = client.post("/api/v1/debriefs/run", headers=HEADERS)
    assert ran.status_code == 202 and ran.json()["origin"] == "owner"
    dismissed = client.post(f"/api/v1/debriefs/{today['id']}/dismiss", headers=HEADERS)
    assert dismissed.json()["state"] == "dismissed"


def test_the_morning_message_carries_the_strength_and_main_task(app, services, ctx, clock,
                                                                workspace):  # fmt: skip
    from test_telegram import FakeBot

    seed(app, ctx, workspace)
    services.debriefs.tick(ctx)
    run_jobs(services)
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO telegram_links (owner_id, chat_id, linked_at) VALUES (?, 42, ?)",
            (ctx.owner_id, at(0)),
        )
    bot = FakeBot()
    assert TelegramDigests(app.state.db, clock, bot).morning(ctx, [])
    sent = bot.sent[0][1]
    assert "Went well:" in sent and "I reset the count on every zero" in sent
    assert "Today's focus:" in sent
    assert sent.startswith("☀️ Today's plan\n\nWent well:")
