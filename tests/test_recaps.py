"""Session recaps: written when a real study session closes, shown on Today until put away."""

import pytest

from assistant.continuity.recaps import Recaps, headline
from assistant.continuity.service import ContinuityService
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.learning.recall import queue_missed


def ask(db, clock, owner, n, thread="thread-r"):
    with db.write() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO threads (id, owner_id, workspace_id, title, created_at)"
            " VALUES (?, ?, 'workspace-a', 'Transaction propagation', ?)",
            (thread, owner.owner_id, stamp(clock.now())),
        )
        for i in range(n):
            ordinal = conn.execute(
                "SELECT COALESCE(MAX(ordinal), 0) + 1 FROM messages WHERE thread_id = ?", (thread,)
            ).fetchone()[0]
            turn = f"turn-{thread}-{ordinal}"
            conn.execute(
                "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role,"
                " state, user_message_id, created_at) VALUES (?, ?, ?, 'workspace-a', ?,"
                " 'tutor', 'completed', ?, ?)",
                (turn, owner.owner_id, thread, turn, f"m-{turn}", stamp(clock.now())),
            )
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, ?, ?, ?, 'user', ?, 'complete', ?)",
                (f"m-{turn}", owner.owner_id, thread, turn, ordinal, f"question {i}",
                 stamp(clock.now())),
            )  # fmt: skip
            clock.advance(minutes=4)


def test_a_real_session_gets_one_recap_with_what_happened(db, clock, owner):
    continuity = ContinuityService(db, clock)
    continuity.note_use(owner, "workspace-a")
    ask(db, clock, owner, 5)
    with db.write() as conn:
        queue_missed(conn, owner, clock, "workspace-a", "What does REQUIRES_NEW do?",
                     "suspends the outer one", {"kind": "drill"}, "wrong")  # fmt: skip
    continuity.note_use(owner, "workspace-a")
    continuity.close_session(owner)
    continuity.sweep(owner)  # sweeping again adds nothing
    recap = Recaps(db, clock).latest(owner)
    assert recap["subject"] and recap["asked"] == 5 and recap["warm_up_added"] == 1
    assert recap["topics"] == ["Transaction propagation"]
    assert recap["minutes"] == 20
    assert recap["headline"] == (
        "20 minutes: you asked 5 questions. 1 missed question is in your next warm-up."
    )
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM session_recaps").fetchone()[0] == 1


def test_a_quick_visit_gets_no_recap(db, clock, owner):
    continuity = ContinuityService(db, clock)
    continuity.note_use(owner, "workspace-a")
    ask(db, clock, owner, 1)
    continuity.close_session(owner)
    assert Recaps(db, clock).latest(owner) is None


def test_a_recap_is_put_away_and_fades_after_a_few_days(db, clock, owner, other_owner):
    continuity = ContinuityService(db, clock)
    continuity.note_use(owner, "workspace-a")
    ask(db, clock, owner, 3)
    continuity.close_session(owner)
    recaps = Recaps(db, clock)
    recap = recaps.latest(owner)
    with pytest.raises(DomainError):
        recaps.dismiss(other_owner, recap["id"])
    clock.advance(days=4)
    assert recaps.latest(owner) is None
    clock.advance(days=-4)
    recaps.dismiss(owner, recap["id"])
    assert recaps.latest(owner) is None


def test_headline_reads_plainly():
    assert headline({"minutes": 35, "asked": 0, "drill": {"correct": 4, "partly": 1, "wrong": 1},
                     "reviewed": 1, "warm_up_added": 2}) == (
        "35 minutes: you drilled 6 (4 right) and answered 1 recall question."
        " 2 missed questions are in your next warm-up."
    )  # fmt: skip
