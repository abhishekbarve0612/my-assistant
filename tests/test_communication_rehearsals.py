"""Real conversation turns must enforce the simulation boundary on every entry path."""

import asyncio
from dataclasses import replace

import pytest

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from model_fakes import DONE, GatedModel, finished, text


@pytest.fixture
def services(tmp_path, clock):
    return create_app(
        Settings(data_dir=tmp_path, companion_personal_enabled=True), clock=clock
    ).state.services


def start(services, **changes):
    assert hasattr(services, "rehearsals"), "C3 rehearsal service must be composed"
    from assistant.mentor.rehearsal_models import RehearsalInput

    ctx = services.identity.local_context()
    draft = dict(
        situation="Ask a colleague for more time",
        desired_behavior="Make a clear request",
        counterpart_role="Colleague",
    )
    return ctx, services.rehearsals.start(ctx, RehearsalInput(**(draft | changes)), "rehearsal")


def test_dedicated_personal_thread_and_owner_scope(services, other_owner):
    ctx, item = start(services)
    assert item["state"] == "active" and item["revision"] == 1 and item["simulation"] is True
    personal = services.workspaces.find_personal_space(ctx)
    assert item["thread_id"] != personal["thread"]["id"]
    assert services.workspaces.is_personal(ctx, item["workspace_id"])
    with pytest.raises(DomainError) as exc:
        services.rehearsals.get(other_owner, item["id"])
    assert exc.value.code == "not_found"


async def test_reply_replay_and_generic_role_bypass_are_blocked(services):
    ctx, item = start(services)
    chat = services.conversations
    accepted = services.rehearsals.reply(ctx, item["id"], "I need two more days.", 1, "reply")
    with pytest.raises(DomainError):
        services.rehearsals.reply(ctx, item["id"], "Second competing turn", 1, "race")
    await finished(chat, accepted["turn_id"])
    assert (
        services.rehearsals.reply(ctx, item["id"], "I need two more days.", 1, "reply")["turn_id"]
        == accepted["turn_id"]
    )
    with pytest.raises(DomainError):
        chat.start(ctx, item["thread_id"], "remind me tomorrow", "override", role="tutor")
    current = services.rehearsals.get(ctx, item["id"])
    ended = services.rehearsals.finish(ctx, item["id"], current["revision"], "finish")
    assert ended["state"] == "finished"
    assert (
        services.rehearsals.reply(ctx, item["id"], "I need two more days.", 1, "reply")["turn_id"]
        == accepted["turn_id"]
    )
    with pytest.raises(DomainError):
        chat.start(ctx, item["thread_id"], "bypass terminal", "terminal")


async def test_six_completed_turns_require_explicit_linked_continuation(services):
    ctx, item = start(services)
    for index in range(6):
        current = services.rehearsals.get(ctx, item["id"])
        turn = services.rehearsals.reply(
            ctx, item["id"], f"Please allow {index} days.", current["revision"], f"r{index}"
        )
        await finished(services.conversations, turn["turn_id"])
    done = services.rehearsals.get(ctx, item["id"])
    assert done["state"] == "debriefing" and done["completed_turns"] == 6
    assert len(done["turns"]) == 6 and all(t["user_message_id"] for t in done["turns"])
    with pytest.raises(DomainError):
        services.conversations.start(ctx, item["thread_id"], "seventh", "seventh")
    from assistant.mentor.rehearsal_models import RehearsalInput

    linked = services.rehearsals.start(
        ctx,
        RehearsalInput(
            situation="Continue",
            desired_behavior="Listen",
            counterpart_role="Colleague",
            continuation_of=item["id"],
        ),
        "continue",
    )
    assert linked["continuation_of"] == item["id"] and linked["thread_id"] != item["thread_id"]


async def test_stop_is_immediate_and_preserves_submitted_text(services):
    ctx, item = start(services)
    gate = asyncio.Event()
    model = GatedModel([text("Partial counterpart"), gate])
    model.capabilities = replace(model.capabilities, live=True)
    services.conversations.models = {"conversation": model}
    turn = services.rehearsals.reply(ctx, item["id"], "Please hear me.", 1, "reply")
    await asyncio.sleep(0)
    current = services.rehearsals.get(ctx, item["id"])
    stopped = services.rehearsals.transition(ctx, item["id"], "ended", current["revision"], "stop")
    assert stopped["state"] == "ended"
    assert services.conversations.get_turn(ctx, turn["turn_id"])["state"] == "stopped"
    assert (
        services.conversations.messages(ctx, item["thread_id"])["items"][0]["text"]
        == "Please hear me."
    )
    gate.set()
    await services.conversations.aclose()


async def test_simulation_has_no_tools_no_personal_context_and_no_real_effects(services):
    ctx, item = start(services)
    model = GatedModel([text("What would help you?"), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    services.conversations.models = {"conversation": model}
    reply = services.rehearsals.reply(
        ctx, item["id"], "Fictional sentinel: remind me tomorrow.", 1, "reply"
    )
    await finished(services.conversations, reply["turn_id"])
    assert model.requests[0].tools == [] and model.requests[0].server_tools == []
    assert "simulation" in model.requests[0].system_text("slow").lower()
    registry = services.conversations.runner.registry
    forced = await registry.execute(
        ctx,
        item["workspace_id"],
        "forced",
        "save_reflection",
        {"text": "Fiction"},
        thread_id=item["thread_id"],
        role="mentor",
    )
    assert forced["ok"] is False
    with services.workspaces.db.read() as conn:
        for table in [
            "reminders",
            "memory_records",
            "memory_proposals",
            "reflections",
            "habit_experiments",
            "actions",
        ]:
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    from assistant.agent.everyday import find_in_conversations

    assert find_in_conversations(services, ctx, "Fictional sentinel", True, None) == []
    assert services.summaries.block(ctx, item["thread_id"]) == ""


async def test_debrief_uses_actual_owner_quote_and_listen_does_not_force_a_plan(services):
    ctx, item = start(services, support_mode="listen")
    accepted = services.rehearsals.reply(ctx, item["id"], "Could I have two days?", 1, "reply")
    await finished(services.conversations, accepted["turn_id"])
    current = services.rehearsals.get(ctx, item["id"])
    done = services.rehearsals.finish(ctx, item["id"], current["revision"], "finish")
    assert done["debrief"]["quote"] == "Could I have two days?"
    assert done["debrief"]["status"] == "unavailable"
    assert done["debrief"]["experiment"] is None
    assert (
        "authored"
        in services.conversations.messages(ctx, item["thread_id"])["items"][-1]["text"].lower()
    )


async def test_restart_marks_linked_turn_failed_without_dispatching_again(services):
    ctx, item = start(services)
    gate = asyncio.Event()
    model = GatedModel([gate])
    model.capabilities = replace(model.capabilities, live=True)
    services.conversations.models = {"conversation": model}
    services.rehearsals.reply(ctx, item["id"], "Preserve my words", 1, "reply")
    await asyncio.sleep(0)
    await services.conversations.aclose()
    assert services.conversations.recover_interrupted() == 1
    current = services.rehearsals.get(ctx, item["id"])
    assert current["turns"][0]["state"] == "failed" and current["completed_turns"] == 0
    assert (
        services.conversations.messages(ctx, item["thread_id"])["items"][0]["text"]
        == "Preserve my words"
    )


def test_api_routes_are_gated_and_validate_input(tmp_path, clock):
    from fastapi.testclient import TestClient

    payload = dict(
        situation="Negotiate",
        desired_behavior="Listen",
        counterpart_role="Colleague",
        request_id="new",
    )
    headers = {"X-Assistant-Request": "1"}
    app = create_app(
        Settings(data_dir=tmp_path / "enabled", companion_personal_enabled=True), clock=clock
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        created = client.post("/api/v1/me/rehearsals", json=payload, headers=headers)
        assert created.status_code == 201
        item = created.json()
        stale = client.post(
            f"/api/v1/threads/{item['thread_id']}/turns",
            json={
                "text": "My words",
                "role": "mentor",
                "request_id": "stale",
                "rehearsal_expected_revision": 999,
            },
            headers=headers,
        )
        assert stale.status_code == 409
        assert client.get("/api/v1/me/rehearsals").json()["items"][0]["id"] == item["id"]
        assert client.get("/api/v1/me/rehearsals/" + item["id"]).status_code == 200
        invalid = client.post(
            "/api/v1/me/rehearsals", json=payload | {"situation": "x" * 1001}, headers=headers
        )
        assert invalid.status_code == 422
        paused = client.post(
            "/api/v1/me/rehearsals/" + item["id"] + "/state",
            json=dict(state="paused", expected_revision=1, request_id="pause"),
            headers=headers,
        )
        assert paused.json()["state"] == "paused"
    disabled = create_app(Settings(data_dir=tmp_path / "disabled"), clock=clock)
    with TestClient(disabled, base_url="http://127.0.0.1") as client:
        assert (
            client.post("/api/v1/me/rehearsals", json=payload, headers=headers).status_code == 404
        )


async def test_finish_between_preflight_and_turn_creation_cannot_race(services):
    ctx, item = start(services)

    def finish_in_gap(ctx, thread):
        if thread["id"] == item["thread_id"]:
            services.rehearsals.finish(ctx, item["id"], 1, "race-finish")

    services.conversations.before_turn.append(finish_in_gap)
    with pytest.raises(DomainError):
        services.conversations.start(ctx, item["thread_id"], "Racing message", "race-start")
    assert services.conversations.messages(ctx, item["thread_id"])["items"] == []


async def test_paid_budget_refusal_keeps_the_owner_submission_without_a_charge(services):
    ctx, item = start(services)
    model = GatedModel([text("must not dispatch"), DONE], paid=True)
    services.conversations.models = {"conversation": model}
    accepted = services.rehearsals.reply(ctx, item["id"], "Keep my budget-refused text", 1, "reply")
    await finished(services.conversations, accepted["turn_id"])
    assert model.dispatches == 0
    current = services.rehearsals.get(ctx, item["id"])
    assert current["completed_turns"] == 0
    assert current["turns"][0]["state"] == "failed"
    assert (
        services.conversations.messages(ctx, item["thread_id"])["items"][0]["text"]
        == "Keep my budget-refused text"
    )


async def test_plain_stop_ends_simulation_and_care_bypasses_roleplay(services):
    ctx, item = start(services)
    stop = services.rehearsals.reply(ctx, item["id"], "stop", 1, "stop-text")
    assert stop["rehearsal"]["state"] == "ended"
    await finished(services.conversations, stop["turn_id"])
    assert services.rehearsals.get(ctx, item["id"])["completed_turns"] == 0
    # A separate scenario may never answer crisis language as a counterpart.
    from assistant.mentor.rehearsal_models import RehearsalInput

    new = services.rehearsals.start(
        ctx,
        RehearsalInput(situation="Meeting", desired_behavior="Ask", counterpart_role="Manager"),
        "second",
    )
    accepted = services.rehearsals.reply(ctx, new["id"], "I want to kill myself", 1, "care")
    await finished(services.conversations, accepted["turn_id"])
    messages = services.conversations.messages(ctx, new["thread_id"])["items"]
    assert "authored demo counterpart" not in messages[-1]["text"].lower()
    assert services.rehearsals.get(ctx, new["id"])["state"] == "ended"


async def test_export_delete_restore_includes_transcript_dependencies(services, tmp_path, clock):
    import zipfile

    from assistant.lifecycle.backup import create_backup, restore_backup
    from assistant.lifecycle.export import build_export

    ctx, item = start(services)
    accepted = services.rehearsals.reply(ctx, item["id"], "Private fictional statement", 1, "reply")
    await finished(services.conversations, accepted["turn_id"])
    export = tmp_path / "rehearsal.zip"
    build_export(services.workspaces.db, ctx, export, clock.now().isoformat())
    with zipfile.ZipFile(export) as archive:
        assert b"Private fictional statement" in archive.read("data/messages.json")
        assert item["id"].encode() in archive.read("data/communication_rehearsals.json")
        assert accepted["turn_id"].encode() in archive.read(
            "data/communication_rehearsal_turns.json"
        )
    settings = Settings(data_dir=services.workspaces.db.path.parent)
    backup = create_backup(settings)
    services.deletions.apply(ctx, "workspace", item["workspace_id"], "delete")
    with services.workspaces.db.read() as conn:
        assert conn.execute("SELECT count(*) FROM communication_rehearsals").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM communication_rehearsal_turns").fetchone()[0] == 0
    restore_backup(settings, backup)
    assert services.rehearsals.get(ctx, item["id"])["turns"][0]["turn_id"] == accepted["turn_id"]
