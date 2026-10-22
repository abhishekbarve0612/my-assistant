import pytest

from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once


def test_mutation_runs_once_and_replay_returns_the_stored_result(db, owner, clock):
    calls = []

    def mutation(conn):
        calls.append(1)
        return {"id": "w-new", "n": len(calls)}

    with db.write() as conn:
        first = apply_once(
            conn, owner, "req-1", "create_workspace", {"title": "Java"}, mutation, clock
        )
    with db.write() as conn:
        replay = apply_once(
            conn, owner, "req-1", "create_workspace", {"title": "Java"}, mutation, clock
        )
    assert replay == first
    assert len(calls) == 1


def test_same_request_id_with_a_different_payload_conflicts(db, owner, clock):
    with db.write() as conn:
        apply_once(conn, owner, "req-1", "create_workspace", {"title": "Java"}, lambda c: {}, clock)
    with pytest.raises(DomainError) as err, db.write() as conn:
        apply_once(conn, owner, "req-1", "create_workspace", {"title": "Go"}, lambda c: {}, clock)
    assert err.value.code == "request_id_conflict"


def test_payload_key_order_does_not_matter(db, owner, clock):
    with db.write() as conn:
        apply_once(conn, owner, "r", "op", {"a": 1, "b": 2}, lambda c: {"ok": 1}, clock)
    with db.write() as conn:
        assert apply_once(conn, owner, "r", "op", {"b": 2, "a": 1}, lambda c: {}, clock) == {
            "ok": 1
        }


def test_receipts_are_per_owner(db, owner, other_owner, clock):
    with db.write() as conn:
        apply_once(conn, owner, "r", "op", {}, lambda c: {"who": "a"}, clock)
    with db.write() as conn:
        assert apply_once(conn, other_owner, "r", "op", {}, lambda c: {"who": "b"}, clock) == {
            "who": "b"
        }


def test_failed_mutation_leaves_no_receipt(db, owner, clock):
    def failing(conn):
        raise DomainError("invalid", "nope")

    with pytest.raises(DomainError), db.write() as conn:
        apply_once(conn, owner, "r", "op", {}, failing, clock)
    with db.write() as conn:
        assert apply_once(conn, owner, "r", "op", {}, lambda c: {"second": True}, clock) == {
            "second": True
        }
