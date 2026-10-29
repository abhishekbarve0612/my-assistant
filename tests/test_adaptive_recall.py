"""Adaptive recall (V3 task C3): a readable rule, a 'why today' line from the stored history,
owner controls, and a backlog that spreads over days."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.learning.recall import next_gap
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
    return services.workspaces.create(ctx, "Java", "w1")["id"]


def kept(services, ctx, workspace, n=1, question="What does LinkedHashMap keep?"):
    items = []
    for i in range(n):
        (item,) = services.recall.propose(
            ctx,
            workspace,
            [{"question": f"{question} ({i})", "answer_hint": "Insertion order."}],
            {"kind": "attempt", "id": "a"},
            f"p{question}{i}",
        )
        items.append(services.recall.accept(ctx, item.id, f"k{question}{i}"))
    return items


@pytest.mark.parametrize(
    ("current", "result", "hints", "confidence", "expected"),
    [
        (1, "right", 0, "ok", 3),
        (21, "right", 0, "ok", 60),
        (120, "right", 0, "high", 120),  # never past 120
        (21, "right", 0, "low", 42),  # 60, shortened by about a third
        (21, "partly", 0, "ok", 21),  # keeps the gap
        (21, "partly", 0, "low", 15),
        (21, "right", 1, "ok", 10),  # a hint halves it
        (60, "wrong", 0, "high", 1),
        (1, "right", 1, "low", 1),  # never below a day
    ],
)
def test_the_rule_is_readable_and_bounded(current, result, hints, confidence, expected):
    assert next_gap(current, result, hints, confidence) == expected
    # The same history always gives the same gap.
    assert next_gap(current, result, hints, confidence) == expected


def test_each_due_item_says_why_from_its_history(services, ctx, clock, workspace):
    (item,) = kept(services, ctx, workspace)
    clock.advance(days=1)
    (due,) = services.recall.due(ctx)
    assert due.why == "New: first review since you kept it."

    after = services.recall.record_result(
        ctx, item.id, None, "r1", result="partly", confidence="low"
    )
    assert after.interval_days == 1 and after.due_on == "2026-10-24"
    clock.advance(days=10)
    (due,) = services.recall.due(ctx)
    assert due.why == (
        "Last answered partly right 10 days ago, not sure of it; about 70% chance you'd"
        " remember it now; waiting since 2026-10-24."
    )
    services.recall.record_result(ctx, item.id, None, "r2", result="right", hints=1)
    clock.advance(days=1)
    assert services.recall.get(ctx, item.id).why == (
        "Last answered right with a hint yesterday; about 95% chance you'd remember it now."
    )


def test_pin_slow_down_and_retire(services, ctx, clock, workspace):
    (item,) = kept(services, ctx, workspace)
    pinned = services.recall.pin(ctx, item.id, True, "pin")
    assert pinned.pinned
    clock.advance(days=1)
    after = services.recall.record_result(ctx, item.id, True, "r1")
    assert after.interval_days == 1  # pinned: the gap stays
    assert after.why == "Last answered right today; pinned at 1 day."

    services.recall.pin(ctx, item.id, False, "unpin")
    slower = services.recall.slow_down(ctx, item.id, "slow")
    assert slower.interval_days == 2 and slower.due_on == "2026-10-25"

    retired = services.recall.retire(ctx, item.id, "retire")
    assert retired.state == "dismissed" and retired.retired and retired.due_on is None
    with pytest.raises(DomainError):
        services.recall.record_result(ctx, item.id, True, "r2")


def test_a_backlog_never_puts_more_than_the_slot_on_one_day(services, ctx, clock, workspace):
    from assistant.coaching.daily import MAX_RECALL

    kept(services, ctx, workspace, n=40)
    clock.advance(days=30)
    reviewed: list[str] = []
    for day in range(8):
        local = clock.local_date("Asia/Kolkata").isoformat()
        plan = services.daily_plans.save(ctx, workspace, local, 600, [], None, f"plan{day}")
        slots = [i for i in plan.to_json()["items"] if i["slot"] == "review"]
        ids = [rid for s in slots for rid in s["recall_ids"]]
        assert len(ids) <= MAX_RECALL
        for n, rid in enumerate(ids):
            services.recall.record_result(ctx, rid, True, f"d{day}r{n}")
        reviewed += ids
        clock.advance(days=1)
    # Oldest first, a few a day, until the backlog is cleared.
    assert len(set(reviewed)) == 40


def test_the_api_takes_a_result_with_hints_and_confidence(app, services, ctx, clock, workspace):
    (item,) = kept(services, ctx, workspace)
    client = TestClient(app)
    clock.advance(days=1)
    answered = client.post(
        f"/api/v1/recall-items/{item.id}/results",
        json={"result": "right", "hints": 0, "confidence": "high", "request_id": "r1"},
        headers=HEADERS,
    ).json()
    # Sure of it with no hint is an easy grade in FSRS: about eight days.
    assert answered["interval_days"] == 8 and answered["why"] == "Last answered right today."
    legacy = client.post(
        f"/api/v1/recall-items/{item.id}/results",
        json={"passed": False, "request_id": "r2"},
        headers=HEADERS,
    ).json()
    assert legacy["interval_days"] == 1
    assert date.fromisoformat(legacy["due_on"]) > date(2026, 10, 22)
    retired = client.post(
        f"/api/v1/recall-items/{item.id}/retire", json={"request_id": "x"}, headers=HEADERS
    )
    assert retired.json()["retired"] is True
