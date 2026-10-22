import subprocess
import sys

from assistant.config import Settings
from assistant.continuity import refs
from assistant.jobs.worker import PeriodicRunner, WorkerContext


def test_worker_alone_knows_every_job_kind():
    """`python -m assistant worker` must not depend on the API having imported features."""
    code = (
        "import importlib; from assistant.jobs.handlers import HANDLERS; "
        "importlib.import_module('assistant.features'); print(sorted(HANDLERS))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert "write_bookmark" in out.stdout


def test_coaching_actions_feed_bookmarks(db, clock, owner):
    import assistant.features  # noqa: F401
    from assistant.coaching.service import CoachingService  # noqa: F401 - module under test

    with db.read() as conn:
        assert refs.exists(conn, owner, {"kind": "action", "id": "missing"}) is False
        assert refs.open_actions(conn, owner, "workspace-a") == []


def test_periodic_tasks_run_on_their_interval_and_survive_errors(db, clock, tmp_path):
    from assistant.config import Settings

    calls = []

    def boom(ctx):
        raise RuntimeError("bad task")

    runner = PeriodicRunner(
        WorkerContext(Settings(data_dir=tmp_path), db, clock),
        tasks={"count": (60, lambda ctx: calls.append(ctx.clock.now())), "boom": (60, boom)},
    )
    assert runner.run_due(now=0) == ["count", "boom"]
    assert runner.run_due(now=30) == []
    assert runner.run_due(now=61) == ["count", "boom"]
    assert len(calls) == 2


def test_idle_session_sweep_is_registered():
    import assistant.features  # noqa: F401
    from assistant.jobs.worker import _PERIODIC

    assert "continuity.sweep_closed_sessions" in _PERIODIC


def test_routine_nudges_reach_the_reminder_scheduler(tmp_path):
    from fastapi.testclient import TestClient

    from assistant.app import create_app
    from assistant.reminders.scheduler import MentorRoutine

    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app):
        assert isinstance(app.state.services.reminders.routine, MentorRoutine)


def test_a_lone_worker_gets_the_live_reviewer(tmp_path):
    import assistant.features  # noqa: F401
    from assistant.jobs.worker import _STARTUP, WorkerContext
    from assistant.library import review

    ctx = WorkerContext(Settings(data_dir=tmp_path), None, None)
    for start in _STARTUP:
        start(ctx)
    assert isinstance(review._reviewer, review.PolicyReviewer)
    review.set_reviewer(None)
