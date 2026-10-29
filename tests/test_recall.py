from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.learning.recall import INTERVALS, RecallService, next_interval

HEADERS = {"X-Assistant-Request": "1"}
ORIGIN = {"kind": "study_guide", "id": "guide-1", "revision": "r1"}


@pytest.fixture
def recall(db, clock):
    return RecallService(db, clock)


def propose_one(recall, owner, request_id="p1"):
    items = recall.propose(
        owner,
        "workspace-a",
        [{"question": "What does volatile guarantee?", "answer_hint": "visibility"}],
        ORIGIN,
        request_id,
    )
    return items[0]


def test_ladder():
    # V3 (task C3) adds a 120-day step at the top of the ladder.
    assert INTERVALS == (1, 3, 7, 21, 60, 120)
    assert [next_interval(i, True) for i in INTERVALS] == [3, 7, 21, 60, 120, 120]
    assert all(next_interval(i, False) == 1 for i in INTERVALS)


def test_proposed_items_wait_for_the_owner(recall, owner, clock):
    item = propose_one(recall, owner)
    assert item.state == "proposed"
    clock.advance(days=5)
    assert recall.due(owner) == []


def test_items_follow_the_fsrs_memory_model_and_a_failure_resets(recall, owner, clock):
    today = date(2026, 10, 22)  # the fixture clock's local date in Asia/Kolkata
    item = recall.accept(owner, propose_one(recall, owner).id, "a1")
    assert (item.state, item.interval_days, item.due_on) == ("active", 1, "2026-10-23")
    seen = []
    # Right every time it is due: FSRS's default model stretches the gaps quickly.
    for n, expected in enumerate([2, 11, 46, 120, 120]):
        clock.advance(days=item.interval_days)
        assert [d.id for d in recall.due(owner)] == [item.id]
        item = recall.record_result(owner, item.id, passed=True, request_id=f"r{n}")
        seen.append(item.interval_days)
        assert item.interval_days == expected
    assert seen == [2, 11, 46, 120, 120]
    assert recall.due(owner) == []
    clock.advance(days=120)
    item = recall.record_result(owner, item.id, passed=False, request_id="fail")
    assert item.interval_days == 1
    local_today = today + timedelta(days=1 + 2 + 11 + 46 + 120 + 120)
    assert item.due_on == (local_today + timedelta(days=1)).isoformat()


def test_results_are_idempotent_and_need_an_active_item(recall, owner):
    item = propose_one(recall, owner)
    with pytest.raises(DomainError) as err:
        recall.record_result(owner, item.id, passed=True, request_id="r1")
    assert err.value.code == "conflict"
    recall.accept(owner, item.id, "a1")
    first = recall.record_result(owner, item.id, passed=True, request_id="r2")
    assert recall.record_result(owner, item.id, passed=True, request_id="r2") == first


def test_proposals_are_bounded_and_scoped(recall, owner, other_owner):
    with pytest.raises(DomainError):
        recall.propose(owner, "workspace-a", [], ORIGIN, "p1")
    six = [{"question": f"q{i}", "answer_hint": "h"} for i in range(6)]
    with pytest.raises(DomainError):
        recall.propose(owner, "workspace-a", six, ORIGIN, "p2")
    item = propose_one(recall, owner, "p3")
    with pytest.raises(DomainError) as err:
        recall.accept(other_owner, item.id, "x1")
    assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        recall.propose(other_owner, "workspace-a", six[:1], ORIGIN, "x2")


def test_due_and_results_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    clock = app.state.clock
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        proposed = client.post(
            f"/api/v1/workspaces/{workspace['id']}/recall-items",
            json={
                "items": [{"question": "q", "answer_hint": "h"}],
                "origin": ORIGIN,
                "request_id": "p1",
            },
            headers=HEADERS,
        )
        assert proposed.status_code == 201
        item_id = proposed.json()["items"][0]["id"]
        accepted = client.post(
            f"/api/v1/recall-items/{item_id}/accept", json={"request_id": "a1"}, headers=HEADERS
        )
        assert accepted.json()["state"] == "active"
        assert client.get("/api/v1/recall-items/due").json()["items"] == []
        result = client.post(
            f"/api/v1/recall-items/{item_id}/results",
            json={"passed": False, "request_id": "r1"},
            headers=HEADERS,
        )
        assert result.status_code == 200
        assert result.json()["interval_days"] == 1
    assert clock is not None
