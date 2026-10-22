from assistant.usage.service import StudySessions
from assistant.workspaces.service import WorkspaceService


def test_new_threads_share_the_current_study_session(db, clock, owner):
    sessions = StudySessions(db, clock)
    workspaces = WorkspaceService(db, clock)
    first = sessions.current(owner)
    workspaces.create_thread(owner, "workspace-a", "One", "tutor", "t1")
    clock.advance(minutes=10)
    workspaces.create_thread(owner, "workspace-a", "Two", "coach", "t2")
    assert sessions.current(owner) == first


def test_thirty_idle_minutes_close_the_session_without_deleting_it(db, clock, owner):
    sessions = StudySessions(db, clock)
    first = sessions.current(owner)
    clock.advance(minutes=29)
    assert sessions.current(owner) == first
    clock.advance(minutes=31)
    second = sessions.current(owner)
    assert second != first
    with db.read() as conn:
        closed = conn.execute(
            "SELECT closed_at FROM study_sessions WHERE id = ?", (first,)
        ).fetchone()
    assert closed["closed_at"] is not None


def test_background_peek_does_not_keep_a_session_open(db, clock, owner):
    sessions = StudySessions(db, clock)
    first = sessions.current(owner)
    for _ in range(3):
        clock.advance(minutes=10)
        assert sessions.peek(owner) == first
    clock.advance(minutes=10)
    assert sessions.peek(owner) is None
    assert sessions.current(owner) != first


def test_explicit_close(db, clock, owner):
    sessions = StudySessions(db, clock)
    first = sessions.current(owner)
    sessions.close(owner)
    assert sessions.peek(owner) is None
    assert sessions.current(owner) != first


def test_sessions_are_per_owner(db, clock, owner, other_owner):
    sessions = StudySessions(db, clock)
    assert sessions.current(owner) != sessions.current(other_owner)
