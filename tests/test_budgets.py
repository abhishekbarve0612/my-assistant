import threading
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.usage.pricing import Priced, Unpriced, charge_for, parse_usd, quote
from assistant.usage.service import BudgetService, StudySessions, UsageOutcome
from chatty.pricing import UsagePart

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def budgets(db, clock, owner):
    service = BudgetService(db, clock)
    service.set_limits(owner, session_microusd=5_000, day_microusd=1_000, request_id="limits")
    return service


@pytest.fixture
def session_id(db, clock, owner):
    return StudySessions(db, clock).current(owner)


def test_concurrent_reservations_cannot_overspend_the_day(budgets, owner, session_id):
    admitted, rejected = [], []
    barrier = threading.Barrier(2)

    def reserve(request_id):
        barrier.wait()
        try:
            admitted.append(budgets.reserve(owner, session_id, 700, request_id))
        except DomainError as err:
            rejected.append(err.code)

    workers = [threading.Thread(target=reserve, args=(f"r{i}",)) for i in range(2)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert len(admitted) == 1
    assert rejected == ["budget_exceeded"]


def test_session_limit_is_shared_and_enforced(db, clock, owner, session_id):
    service = BudgetService(db, clock)
    service.set_limits(owner, session_microusd=1_000, day_microusd=10_000, request_id="l")
    service.reserve(owner, session_id, 600, "a")
    with pytest.raises(DomainError) as err:
        service.reserve(owner, session_id, 600, "b")
    assert err.value.code == "budget_exceeded"


def test_reserve_is_idempotent_by_request_id(budgets, owner, session_id):
    first = budgets.reserve(owner, session_id, 700, "same")
    again = budgets.reserve(owner, session_id, 700, "same")
    assert first.id == again.id
    assert budgets.day_summary(owner)["committed_microusd"] == 700


def test_missing_usage_keeps_the_full_hold(budgets, owner, session_id):
    reservation = budgets.reserve(owner, session_id, 700, "r1")
    budgets.reconcile(owner, reservation.id, UsageOutcome(actual_microusd=None))
    summary = budgets.day_summary(owner)
    assert summary["held_microusd"] == 700
    assert summary["observed_microusd"] == 0
    assert summary["missing_usage_count"] == 1


def test_observed_usage_releases_the_unused_hold(budgets, owner, session_id):
    reservation = budgets.reserve(owner, session_id, 700, "r1")
    budgets.reconcile(owner, reservation.id, UsageOutcome(actual_microusd=250))
    summary = budgets.day_summary(owner)
    assert summary["observed_microusd"] == 250
    assert summary["held_microusd"] == 0
    assert budgets.reserve(owner, session_id, 700, "r2")


def test_undispatched_call_releases_everything(budgets, owner, session_id):
    reservation = budgets.reserve(owner, session_id, 700, "r1")
    budgets.reconcile(owner, reservation.id, UsageOutcome(actual_microusd=None, dispatched=False))
    assert budgets.day_summary(owner)["committed_microusd"] == 0


def test_job_finishing_after_midnight_keeps_its_reservation_day(budgets, owner, session_id, clock):
    # 23:50 in Asia/Kolkata.
    clock.set(datetime(2026, 10, 22, 18, 20, tzinfo=UTC))
    reservation = budgets.reserve(owner, session_id, 700, "late")
    assert reservation.local_day == "2026-10-22"
    clock.set(datetime(2026, 10, 22, 18, 40, tzinfo=UTC))  # 00:10 the next day
    budgets.reconcile(owner, reservation.id, UsageOutcome(actual_microusd=600))
    assert budgets.day_summary(owner, "2026-10-22")["observed_microusd"] == 600
    assert budgets.day_summary(owner)["committed_microusd"] == 0


def test_paid_dispatch_needs_positive_limits(db, clock, owner, session_id):
    service = BudgetService(db, clock)
    with pytest.raises(DomainError) as err:
        service.reserve(owner, session_id, 10, "r1")
    assert err.value.code == "budget_not_configured"
    with pytest.raises(DomainError):
        service.set_limits(owner, session_microusd=0, day_microusd=1_000, request_id="z")


def test_unknown_pricing_has_no_bound():
    assert isinstance(quote("someone:mystery-model", 1_000, 500), Unpriced)
    with pytest.raises(DomainError) as err:
        quote("someone:mystery-model", 1_000, 500).bound()
    assert err.value.code == "unpriced"


def test_quote_is_a_conservative_integer_bound():
    q = quote("claude-sonnet-5-5", input_tokens=10_000, max_output_tokens=1_000, web_searches=2)
    assert isinstance(q, Priced)
    # Input at the cache-write rate ($2.50/MTok), output at $10/MTok, $10 per 1,000 searches.
    assert q.bound() == 25_000 + 10_000 + 20_000
    assert q.price_as_of and q.price_source.startswith("https://")
    part = UsagePart("claude-sonnet-5-5", input_tokens=10_000, output_tokens=1_000)
    assert charge_for((part,), web_searches=2) == 20_000 + 10_000 + 20_000
    assert charge_for((UsagePart("claude-sonnet-5-5", reported=False),)) is None


def test_fallback_needs_its_own_reservation(budgets, owner, session_id):
    primary = budgets.reserve(owner, session_id, 600, "turn-1")
    budgets.reconcile(owner, primary.id, UsageOutcome(actual_microusd=None))  # failed mid-call
    with pytest.raises(DomainError) as err:
        budgets.reserve(owner, session_id, 600, "turn-1:fallback")
    assert err.value.code == "budget_exceeded"


def test_unexpected_overage_blocks_paid_dispatch(budgets, owner, session_id):
    reservation = budgets.reserve(owner, session_id, 300, "r1")
    budgets.reconcile(owner, reservation.id, UsageOutcome(actual_microusd=450))
    summary = budgets.day_summary(owner)
    assert summary["observed_microusd"] == 450
    assert summary["discrepancies"][0]["overage_microusd"] == 150
    with pytest.raises(DomainError) as err:
        budgets.reserve(owner, session_id, 10, "r2")
    assert err.value.code == "budget_blocked"
    budgets.acknowledge_discrepancies(owner)
    assert budgets.reserve(owner, session_id, 10, "r3")


def test_reconcile_cannot_touch_another_owners_reservation(budgets, owner, other_owner, session_id):
    reservation = budgets.reserve(owner, session_id, 300, "r1")
    with pytest.raises(DomainError) as err:
        budgets.reconcile(other_owner, reservation.id, UsageOutcome(actual_microusd=1))
    assert err.value.code == "not_found"


def test_parse_usd_uses_decimal_micro_units():
    assert parse_usd("0.10") == 100_000
    assert parse_usd("2") == 2_000_000
    with pytest.raises(ValueError):
        parse_usd("0.0000001")
    with pytest.raises(ValueError):
        parse_usd("-1")


def test_budget_and_usage_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        assert client.get("/api/v1/budgets").json() == {
            "session_limit_usd": None,
            "day_limit_usd": None,
        }
        ok = client.patch(
            "/api/v1/budgets",
            json={"session_limit_usd": "0.50", "day_limit_usd": "2.00", "request_id": "b1"},
            headers=HEADERS,
        )
        assert ok.status_code == 200
        assert ok.json() == {"session_limit_usd": "0.50", "day_limit_usd": "2.00"}
        bad = client.patch(
            "/api/v1/budgets",
            json={"session_limit_usd": "0", "day_limit_usd": "2", "request_id": "b2"},
            headers=HEADERS,
        )
        assert bad.status_code == 422
        usage = client.get("/api/v1/usage").json()
        assert usage["day"]
        assert usage["committed_usd"] == "0.00"
        assert usage["price_source"].startswith("https://")
