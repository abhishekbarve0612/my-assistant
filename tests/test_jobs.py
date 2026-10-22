import threading

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.jobs.service import JobService

HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def jobs(db, clock):
    return JobService(db, clock)


@pytest.fixture
def fake_notes(db):
    """A stand-in for note revisions until the library exists (Task 7)."""
    with db.write() as conn:
        conn.execute("CREATE TABLE fake_notes (id TEXT PRIMARY KEY, revision TEXT, body TEXT)")
        conn.execute("INSERT INTO fake_notes VALUES ('n1', 'rev-1', 'mine')")
    return db


def note_revision(conn):
    return conn.execute("SELECT revision FROM fake_notes WHERE id = 'n1'").fetchone()[0]


def publish_body(body):
    def publish(conn):
        conn.execute(
            "UPDATE fake_notes SET revision = 'rev-job', body = ? WHERE id = 'n1'", (body,)
        )

    return publish


def current_body(db):
    with db.read() as conn:
        return conn.execute("SELECT body FROM fake_notes WHERE id = 'n1'").fetchone()[0]


def test_duplicate_enqueue_returns_the_same_job(jobs, owner):
    first = jobs.enqueue(owner, "workspace-a", "echo", {"x": 1}, "r1")
    again = jobs.enqueue(owner, "workspace-a", "echo", {"x": 1}, "r1")
    assert first.id == again.id
    with pytest.raises(DomainError) as err:
        jobs.enqueue(owner, "workspace-a", "echo", {"x": 2}, "r1")
    assert err.value.code == "request_id_conflict"


def test_enqueue_checks_workspace_scope(jobs, owner, other_owner):
    with pytest.raises(DomainError) as err:
        jobs.enqueue(other_owner, "workspace-a", "echo", {}, "r1")
    assert err.value.code == "not_found"


def test_two_workers_cannot_claim_one_job(jobs, owner):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    claimed = []
    barrier = threading.Barrier(4)

    def claim(worker):
        barrier.wait()
        job = jobs.claim(worker)
        if job is not None:
            claimed.append(job.id)

    workers = [threading.Thread(target=claim, args=(f"w{i}",)) for i in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert len(claimed) == 1


def test_finish_publishes_inside_the_same_transaction(jobs, owner, fake_notes):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1", input_revision="rev-1")
    job = jobs.claim("w1")
    finished = jobs.finish(
        job, "w1", {"ok": True}, publish=publish_body("from job"), revision_of=note_revision
    )
    assert finished.state == "succeeded"
    assert current_body(fake_notes) == "from job"


def test_cancelled_result_never_becomes_current(jobs, owner, fake_notes):
    queued = jobs.enqueue(owner, "workspace-a", "echo", {}, "r1", input_revision="rev-1")
    job = jobs.claim("w1")
    assert jobs.cancel(owner, queued.id).state == "cancelled"
    result = jobs.finish(job, "w1", {}, publish=publish_body("late"), revision_of=note_revision)
    assert result.state == "cancelled"
    assert current_body(fake_notes) == "mine"


def test_stale_input_result_never_overwrites_user_work(jobs, owner, fake_notes):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1", input_revision="rev-1")
    job = jobs.claim("w1")
    with fake_notes.write() as conn:  # the owner edits the note while the job runs
        conn.execute("UPDATE fake_notes SET revision = 'rev-2', body = 'edited' WHERE id = 'n1'")
    result = jobs.finish(job, "w1", {}, publish=publish_body("stale"), revision_of=note_revision)
    assert result.state == "failed"
    assert result.error["code"] == "stale_input"
    assert current_body(fake_notes) == "edited"


def test_deleted_workspace_result_is_dropped(jobs, owner, db):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    job = jobs.claim("w1")
    with db.write() as conn:
        conn.execute("UPDATE workspaces SET archived_at = 'now' WHERE id = 'workspace-a'")
    assert jobs.finish(job, "w1", {}).state == "cancelled"


def test_cancel_is_owner_scoped(jobs, owner, other_owner):
    job = jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    with pytest.raises(DomainError) as err:
        jobs.cancel(other_owner, job.id)
    assert err.value.code == "not_found"


def test_job_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    services = app.state.services
    ctx = services.identity.local_context()
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        job = services.jobs.enqueue(ctx, ws["id"], "echo", {}, "j1")
        got = client.get(f"/api/v1/jobs/{job.id}")
        assert got.status_code == 200 and got.json()["state"] == "queued"
        cancelled = client.post(f"/api/v1/jobs/{job.id}/cancel", headers=HEADERS)
        assert cancelled.json()["state"] == "cancelled"
        assert client.get("/api/v1/jobs/nope").status_code == 404


def test_a_job_deleted_while_running_settles_quietly(jobs, owner, db):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    job = jobs.claim("w1")
    with db.write() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (job.id,))
    assert jobs.finish(job, "w1", {"ok": True}).id == job.id
    assert jobs.fail(job, "w1", "boom", retryable=True).id == job.id
