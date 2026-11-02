import pytest

from assistant.core.contracts import DomainError, OwnerContext
from model_fakes import DONE, GatedModel, finished, make_service, make_thread, text


async def failed_reply(db, clock, owner, partial=""):
    async def fail(handle):
        if partial:
            handle.text(partial)
        handle.fail("provider_error", "Connection lost.", True)

    service = make_service(db, clock, GatedModel(), runner=fail)
    thread = make_thread(db, clock, owner, "workspace-a")
    original = service.start(owner, thread, "Explain queues", "original")
    await finished(service, original["turn_id"])
    return service, thread, original


async def test_empty_failure_survives_reload_and_retry_reuses_user_and_receipt(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner)
    saved = service.messages(owner, thread)["items"][-1]
    assert saved["role"] == "assistant"
    assert saved["text"] == ""
    assert saved["error"]["code"] == "provider_error"
    assert saved["recovery"] == {"turn_id": original["turn_id"], "mode": "retry"}
    model = GatedModel([text("A queue is FIFO."), DONE])
    service = make_service(db, clock, model)
    retry = service.recover(owner, original["turn_id"], "retry-one", "retry")
    assert retry["user_message"]["id"] == original["user_message"]["id"]
    assert service.recover(owner, original["turn_id"], "retry-one", "retry") == retry
    await finished(service, retry["turn_id"])
    service = make_service(db, clock, model)  # A refreshed process replays the same receipt.
    assert service.recover(owner, original["turn_id"], "retry-one", "retry")["state"] == "completed"
    items = service.messages(owner, thread)["items"]
    assert len([m for m in items if m["role"] == "user"]) == 1
    assert model.dispatches == 1
    assert not items[1].get("recovery")
    with pytest.raises(DomainError):
        service.recover(owner, original["turn_id"], "retry-one", "continue")


async def test_continue_preserves_partial_and_builds_bounded_context(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner, "Queues preserve")
    model = GatedModel([text(" insertion order."), DONE])
    service.models["conversation"] = model
    retry = service.recover(owner, original["turn_id"], "continue-one", "continue")
    await finished(service, retry["turn_id"])
    assert [
        m["text"] for m in service.messages(owner, thread)["items"] if m["role"] == "assistant"
    ] == ["Queues preserve", " insertion order."]
    request = model.requests[-1]
    assert any("Queues preserve" in m.plain_text() for m in request.messages)
    assert "continue" in request.messages[-1].plain_text().lower()
    assert request.tools == [] and request.server_tools == []


async def test_recovery_rejects_other_owner_stale_running_and_confirmed_tools(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner)
    with pytest.raises(DomainError) as error:
        service.recover(
            OwnerContext(owner_id="other", auth_session_id="other"),
            original["turn_id"],
            "other",
            "retry",
        )
    assert error.value.code == "not_found"
    from assistant.conversations import events

    with db.write() as conn:
        events.append(
            conn,
            owner.owner_id,
            original["turn_id"],
            "tool_activity",
            {"state": "done", "name": "reminder"},
            clock.now().isoformat(),
        )
    with pytest.raises(DomainError, match="tool"):
        service.recover(owner, original["turn_id"], "unsafe", "retry")
    later = service.start(owner, thread, "Next question", "later")
    with pytest.raises(DomainError):
        service.recover(owner, original["turn_id"], "stale", "retry")
    with pytest.raises(DomainError):
        service.recover(owner, later["turn_id"], "running", "retry")
    await finished(service, later["turn_id"])


async def test_recovery_keeps_current_budget_admission_and_before_turn_guards(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner)

    def refuse(ctx, thread):
        raise DomainError("conflict", "Session ended.")

    service.before_turn.append(refuse)
    with pytest.raises(DomainError, match="Session ended"):
        service.recover(owner, original["turn_id"], "guarded", "retry")
    service.before_turn.clear()
    model = GatedModel(paid=True)
    service.models["conversation"] = model
    attempt = service.recover(owner, original["turn_id"], "paid", "retry")
    await finished(service, attempt["turn_id"])
    assert model.dispatches == 0
    saved = service.messages(owner, thread)["items"][-1]
    assert saved["error"]["code"] == "budget_not_configured"


@pytest.mark.parametrize("role", ["interviewer", "dsa_tutor"])
async def test_specialized_roles_cannot_recover(db, clock, owner, role):
    service, thread, original = await failed_reply(db, clock, owner)
    with db.write() as conn:
        conn.execute("UPDATE turns SET role = ? WHERE id = ?", (role, original["turn_id"]))
    with pytest.raises(DomainError):
        service.recover(owner, original["turn_id"], "specialized", "retry")


async def test_simulation_cannot_recover(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner)
    with db.write() as conn:
        conn.execute("UPDATE threads SET simulation = 1 WHERE id = ?", (thread,))
    with pytest.raises(DomainError):
        service.recover(owner, original["turn_id"], "simulation", "retry")


def test_recovery_route_persists_empty_failure_and_validates_mode(tmp_path):
    from fastapi.testclient import TestClient

    from assistant.app import create_app
    from assistant.config import Settings

    headers = {"X-Assistant-Request": "1"}
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))

    async def fail(handle):
        handle.fail("provider_error", "Connection lost.", True)

    app.state.services.conversations.runner = fail
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "W", "request_id": "w"}, headers=headers
        ).json()
        thread = client.post(
            f"/api/v1/workspaces/{workspace['id']}/threads",
            json={"title": "T", "request_id": "t"},
            headers=headers,
        ).json()
        original = client.post(
            f"/api/v1/threads/{thread['id']}/turns",
            json={"text": "hello", "request_id": "start"},
            headers=headers,
        ).json()
        assert "event: error" in client.get(f"/api/v1/turns/{original['turn_id']}/events").text
        endpoint = f"/api/v1/turns/{original['turn_id']}/recover"
        assert (
            client.post(
                endpoint, json={"request_id": "bad", "mode": "oops"}, headers=headers
            ).status_code
            == 422
        )
        attempt = client.post(
            endpoint, json={"request_id": "recover", "mode": "retry"}, headers=headers
        )
        assert attempt.status_code == 201
        assert attempt.json()["user_message"]["id"] == original["user_message"]["id"]
        assert (
            client.post(
                endpoint, json={"request_id": "recover", "mode": "retry"}, headers=headers
            ).json()["turn_id"]
            == attempt.json()["turn_id"]
        )


async def test_legacy_zero_text_failure_is_visible_without_rewriting_history(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner)
    # Earlier versions only persisted an assistant message if text arrived.
    with db.write() as conn:
        conn.execute(
            "DELETE FROM messages WHERE turn_id = ? AND role = ?",
            (original["turn_id"], "assistant"),
        )
        conn.execute(
            "UPDATE turns SET assistant_message_id = NULL WHERE id = ?", (original["turn_id"],)
        )
    saved = make_service(db, clock, GatedModel()).messages(owner, thread)["items"][-1]
    assert saved["role"] == "assistant" and saved["text"] == ""
    assert saved["recovery"]["turn_id"] == original["turn_id"]
    assert saved["error"]["code"] == "provider_error"


async def test_completed_length_limit_can_continue_without_repeating_partial_in_context(
    db, clock, owner
):
    from assistant.agent.contracts import ModelEvent

    model = GatedModel(
        [text("First part."), ModelEvent("completed", {"stop_reason": "max_tokens"})],
        [text("Second part."), ModelEvent("completed", {"stop_reason": "max_tokens"})],
        [text("Last part."), DONE],
    )
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    original = service.start(owner, thread, "Explain queues", "original")
    await finished(service, original["turn_id"])
    assert service.messages(owner, thread)["items"][-1]["recovery"]["mode"] == "continue"
    second = service.recover(owner, original["turn_id"], "continue-second", "continue")
    await finished(service, second["turn_id"])
    third = service.recover(owner, second["turn_id"], "continue-third", "continue")
    await finished(service, third["turn_id"])
    history = "\n".join(m.plain_text() for m in model.requests[-1].messages)
    assert history.count("First part.") == 1
    assert history.count("Second part.") == 1
    assert not service.messages(owner, thread)["items"][-1].get("recovery")


async def test_empty_failed_continuation_keeps_continue_intent_after_reload(db, clock, owner):
    service, thread, original = await failed_reply(db, clock, owner, "Already explained.")
    from assistant.agent.contracts import ModelEvent

    model = GatedModel(
        [ModelEvent("failed", {"code": "provider_error", "message": "Lost", "retryable": True})]
    )
    service.models["conversation"] = model
    attempt = service.recover(owner, original["turn_id"], "continue-one", "continue")
    await finished(service, attempt["turn_id"])
    service = make_service(db, clock, GatedModel())
    saved = service.messages(owner, thread)["items"][-1]
    assert saved["recovery"]["mode"] == "continue"
    next_attempt = service.recover(owner, attempt["turn_id"], "continue-two", "continue")
    await finished(service, next_attempt["turn_id"])
    history = service.models["conversation"].requests[-1].messages
    assert any("Already explained." in m.plain_text() for m in history)
    assert "continue" in history[-1].plain_text().lower()


async def test_long_continuation_chain_pins_original_request_and_recent_partial_context(
    db, clock, owner
):
    service, thread, original = await failed_reply(db, clock, owner, "First segment.")
    from assistant.agent.contracts import ModelEvent

    model = GatedModel(
        *[
            [text(f"Segment {index}."), ModelEvent("completed", {"stop_reason": "max_tokens"})]
            for index in range(42)
        ]
    )
    service.models["conversation"] = model
    prior = original
    for index in range(42):
        prior = service.recover(owner, prior["turn_id"], f"continue-{index}", "continue")
        await finished(service, prior["turn_id"])
    request = model.requests[-1]
    history = "\n".join(m.plain_text() for m in request.messages)
    assert history.count("Explain queues") == 1
    assert history.count("Segment 40.") == 1
    assert len(history) < 2000
