"""Small background jobs are failed, not held for reconciliation, when lost after dispatch."""

from assistant.core.contracts import OwnerContext
from assistant.jobs.service import JobService


def _dispatched(db, clock, kind):
    jobs = JobService(db, clock)
    ctx = OwnerContext(owner_id="owner-a", auth_session_id="test")
    job = jobs.enqueue(ctx, "workspace-a", kind, {}, f"{kind}:1")
    claimed = jobs.claim("worker-1")
    assert claimed is not None and claimed.id == job.id
    with db.write() as conn:
        conn.execute("UPDATE jobs SET dispatched_at = updated_at WHERE id = ?", (job.id,))
    return jobs, claimed


def test_a_lost_background_job_fails_instead_of_waiting(db, clock, owner):
    jobs, job = _dispatched(db, clock, "word_week")
    assert jobs.fail(job, "worker-1", "provider timed out", retryable=True).state == "failed"


def test_a_lost_paid_job_still_waits_for_reconciliation(db, clock, owner):
    jobs, job = _dispatched(db, clock, "debrief.write")
    assert jobs.fail(job, "worker-1", "x", retryable=True).state == "needs_reconciliation"


def test_an_expired_background_lease_fails(db, clock, owner):
    jobs, job = _dispatched(db, clock, "write_bookmark")
    clock.advance(minutes=5)
    jobs.claim("worker-2")
    assert jobs.get(OwnerContext(owner_id="owner-a", auth_session_id="t"), job.id).state == "failed"
