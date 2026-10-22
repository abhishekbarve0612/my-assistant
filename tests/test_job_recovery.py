import asyncio

import pytest

from assistant.jobs.handlers import Handler, JobRuntime, RetryableError
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.usage.service import BudgetService, StudySessions


@pytest.fixture
def jobs(db, clock):
    return JobService(db, clock)


def test_deterministic_job_retries_after_lease_expiry(jobs, owner, clock):
    queued = jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    jobs.claim("w1")  # the worker dies without heartbeats
    assert jobs.claim("w2") is None
    clock.advance(seconds=61)
    retried = jobs.claim("w2")
    assert retried.id == queued.id
    assert retried.attempts == 2


def test_heartbeat_keeps_the_lease(jobs, owner, clock):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    job = jobs.claim("w1")
    for _ in range(5):
        clock.advance(seconds=15)
        assert jobs.heartbeat(job.id, "w1")
    assert jobs.claim("w2") is None


def test_two_attempts_then_failure(jobs, owner, clock):
    queued = jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    jobs.claim("w1")
    clock.advance(seconds=61)
    jobs.claim("w2")
    clock.advance(seconds=61)
    assert jobs.claim("w3") is None
    assert jobs.get(owner, queued.id).state == "failed"


def test_paid_timeout_after_dispatch_needs_reconciliation(db, jobs, owner, clock):
    budgets = BudgetService(db, clock)
    budgets.set_limits(owner, session_microusd=5_000, day_microusd=5_000, request_id="l")
    session = StudySessions(db, clock).current(owner)
    reservation = budgets.reserve(owner, session, 700, "job-r1")
    queued = jobs.enqueue(owner, "workspace-a", "study_guide", {}, "r1", study_session_id=session)
    job = jobs.claim("w1")
    jobs.mark_dispatch(job.id, "w1", reservation.id)
    clock.advance(seconds=61)  # the worker dies mid-call
    assert jobs.claim("w2") is None
    after = jobs.get(owner, queued.id)
    assert after.state == "needs_reconciliation"
    assert after.reservation_id == reservation.id
    assert after.study_session_id == session
    # The lease ending does not release the money that may have been spent.
    assert budgets.day_summary(owner)["committed_microusd"] == 700


def test_known_safe_failure_is_retried_but_unknown_is_not(jobs, owner):
    safe = jobs.enqueue(owner, "workspace-a", "echo", {}, "safe")
    job = jobs.claim("w1")
    assert jobs.fail(job, "w1", "network down", retryable=True).state == "queued"
    job = jobs.claim("w1")
    assert job.id == safe.id and job.attempts == 2
    assert jobs.fail(job, "w1", "network down", retryable=True).state == "failed"

    jobs.enqueue(owner, "workspace-a", "echo", {}, "unsafe")
    job = jobs.claim("w1")
    assert jobs.fail(job, "w1", "boom", retryable=False).state == "failed"


def test_retryable_failure_after_dispatch_is_not_retried(jobs, owner):
    jobs.enqueue(owner, "workspace-a", "echo", {}, "r1")
    job = jobs.claim("w1")
    jobs.mark_dispatch(job.id, "w1", None)
    assert jobs.fail(job, "w1", "timeout", retryable=True).state == "needs_reconciliation"


def test_worker_runs_a_handler_and_records_the_result(jobs, owner):
    async def echo(job, runtime: JobRuntime):
        return {"echo": job.payload["text"]}

    queued = jobs.enqueue(owner, "workspace-a", "echo", {"text": "hi"}, "r1")
    handlers = {"echo": Handler(run=echo)}
    assert asyncio.run(run_once(jobs, handlers, "w1")) is True
    done = jobs.get(owner, queued.id)
    assert done.state == "succeeded"
    assert done.result == {"echo": "hi"}
    assert asyncio.run(run_once(jobs, handlers, "w1")) is False


def test_worker_times_out_long_handlers(jobs, owner):
    async def slow(job, runtime):
        await asyncio.sleep(1)

    queued = jobs.enqueue(owner, "workspace-a", "slow", {}, "r1")
    handlers = {"slow": Handler(run=slow)}
    asyncio.run(run_once(jobs, handlers, "w1", runtime_limit=0.05))
    # Nothing was dispatched, so the timeout is safe to retry once.
    assert jobs.get(owner, queued.id).state == "queued"
    asyncio.run(run_once(jobs, handlers, "w1", runtime_limit=0.05))
    failed = jobs.get(owner, queued.id)
    assert failed.state == "failed"
    assert failed.error["code"] == "timeout"


def test_worker_retries_a_retryable_error_once(jobs, owner):
    async def flaky(job, runtime):
        raise RetryableError("try again")

    queued = jobs.enqueue(owner, "workspace-a", "flaky", {}, "r1")
    handlers = {"flaky": Handler(run=flaky)}
    asyncio.run(run_once(jobs, handlers, "w1"))
    assert jobs.get(owner, queued.id).state == "queued"
    asyncio.run(run_once(jobs, handlers, "w1"))
    assert jobs.get(owner, queued.id).state == "failed"


def test_worker_marks_a_dispatched_timeout_for_reconciliation(jobs, owner):
    async def paid(job, runtime: JobRuntime):
        runtime.mark_dispatch(None)
        await asyncio.sleep(1)

    queued = jobs.enqueue(owner, "workspace-a", "paid", {}, "r1")
    asyncio.run(run_once(jobs, {"paid": Handler(run=paid)}, "w1", runtime_limit=0.05))
    assert jobs.get(owner, queued.id).state == "needs_reconciliation"


def test_unknown_kind_fails_without_retry(jobs, owner):
    queued = jobs.enqueue(owner, "workspace-a", "mystery", {}, "r1")
    asyncio.run(run_once(jobs, {}, "w1"))
    failed = jobs.get(owner, queued.id)
    assert failed.state == "failed"
    assert failed.error["code"] == "unknown_kind"
