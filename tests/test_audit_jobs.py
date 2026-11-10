import json

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.agent.contracts import Capabilities, ModelEvent
from assistant.audit.extraction import build_input, validate_output
from assistant.audit.jobs import HANDLER
from assistant.audit.service import AuditService
from assistant.core.contracts import DomainError
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from test_audit import exchange, item


class Model:
    model = "test-local"
    capabilities = Capabilities(live=True)

    def __init__(self, data):
        self.data = data
        self.calls = []

    async def stream(self, request):
        self.calls.append(request)
        yield ModelEvent("text_delta", {"text": json.dumps({"findings": self.data})})
        yield ModelEvent("completed")


def unit_input(db, clock, owner, **start_options):
    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "start", **start_options)
    with db.read() as conn:
        unit = conn.execute("SELECT * FROM audit_units WHERE run_id=?", (run["id"],)).fetchone()
        inputs = build_input(conn, unit)
    return service, run, user, inputs


def test_validation_requires_real_scoped_evidence_and_disallows_false_diagnosis(db, clock, owner):
    _, _, user, inputs = unit_input(db, clock, owner)
    assert validate_output(json.dumps({"findings": [item(user)]}), inputs)
    bad = item(user)
    bad["evidence"][0]["quote"] = "invented"
    with pytest.raises(DomainError):
        validate_output(json.dumps({"findings": [bad]}), inputs)
    bad = item("another-owner-message")
    with pytest.raises(DomainError):
        validate_output(json.dumps({"findings": [bad]}), inputs)
    bad = item(user)
    bad["certainty"] = "observed"
    with pytest.raises(DomainError):
        validate_output(json.dumps({"findings": [bad]}), inputs)
    bad = item(user)
    bad["scope"] = "reply"
    with pytest.raises(DomainError):
        validate_output(json.dumps({"findings": [bad]}), inputs)


async def test_worker_publishes_findings_and_checkpoints_in_same_finish(db, clock, owner):
    service, run, user, _ = unit_input(db, clock, owner)
    model = Model([item(user), item(user, bucket="app")])
    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": model})
    try:
        assert await run_once(
            JobService(db, clock), {"feedback_audit_unit": HANDLER}, "audit-worker"
        )
        assert service.get(owner, run["id"])["state"] == "completed"
        assert len(service.findings(owner, run["id"], "workspace-a")) == 2
        with db.read() as conn:
            result = conn.execute(
                "SELECT result_json FROM jobs WHERE kind='feedback_audit_unit'"
            ).fetchone()[0]
            assert "hints" not in result and "instruction" not in result
            assert conn.execute("SELECT COUNT(*) FROM audit_coverage").fetchone()[0] == 1
        assert not model.calls[0].tools and not model.calls[0].server_tools
    finally:
        agent_jobs.configure(previous)


async def test_invalid_output_never_advances_coverage(db, clock, owner):
    service, run, _, _ = unit_input(db, clock, owner)
    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Model([item("made-up")])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["state"] == "paused"
        with db.read() as conn:
            assert conn.execute("SELECT COUNT(*) FROM audit_coverage").fetchone()[0] == 0
    finally:
        agent_jobs.configure(previous)


async def test_demo_pauses_without_claiming_review(db, clock, owner):
    service, run, _, _ = unit_input(db, clock, owner)
    previous = dict(agent_jobs._models)
    agent_jobs.configure({})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        found = service.get(owner, run["id"])
        assert found["state"] == "paused" and found["reason"] == "no_live_model"
        assert found["done_units"] == 0
    finally:
        agent_jobs.configure(previous)


def test_expired_lease_does_not_publish_even_without_another_claim(db, clock, owner):
    jobs = JobService(db, clock)
    jobs.enqueue(owner, "workspace-a", "echo", {}, "lease")
    job = jobs.claim("slow")
    clock.advance(seconds=61)
    published = []
    result = jobs.finish(job, "slow", {}, publish=lambda conn: published.append(True))
    assert result.state != "succeeded" and not published


def test_tool_activity_on_new_turn_does_not_invalidate_prior_coverage(db, clock, owner):
    service, run, _, _ = unit_input(db, clock, owner)
    with db.write() as conn:
        unit = conn.execute("SELECT id FROM audit_units WHERE run_id=?", (run["id"],)).fetchone()
        service.publish(conn, unit["id"], [])
    _, _, assistant = exchange(db, clock, owner, text="A new topic")
    with db.write() as conn:
        conn.execute(
            "UPDATE messages SET actions_json='[\"Used search\"]' WHERE id=?", (assistant,)
        )
    assert service.start(owner, "after-tools")["total_turns"] == 1


async def test_run_cap_pauses_before_dispatch_and_resume_keeps_coverage(
    db, clock, owner, monkeypatch
):
    import assistant.audit.jobs as module
    from assistant.usage.service import BudgetService

    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "cap", cap_microusd=50)
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1000, day_microusd=1000, request_id="limits"
    )
    model = Model([item(user)])
    model.capabilities = Capabilities(paid=True, live=True)
    monkeypatch.setattr(module, "upper_bound_microusd", lambda *_: 100)
    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": model})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        paused = service.get(owner, run["id"])
        assert paused["state"] == "paused" and paused["reason"] == "run_cap"
        assert not model.calls and paused["done_units"] == 0
        service.resume(owner, run["id"], "resume", cap_microusd=100)
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        finished = service.get(owner, run["id"])
        assert finished["state"] == "completed" and len(model.calls) == 1
        assert finished["charged_microusd"] == 100 and finished["actual_microusd"] is None
    finally:
        agent_jobs.configure(previous)


async def test_cancellation_during_call_never_publishes(db, clock, owner):
    service, run, user, _ = unit_input(db, clock, owner)

    class Cancelling(Model):
        async def stream(self, request):
            service.cancel(owner, run["id"], "cancel-inside")
            async for event in super().stream(request):
                yield event

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Cancelling([item(user)])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["state"] == "cancelled"
        with db.read() as conn:
            assert conn.execute("SELECT COUNT(*) FROM audit_findings").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM audit_coverage").fetchone()[0] == 0
    finally:
        agent_jobs.configure(previous)


async def test_source_changes_during_call_cannot_publish(db, clock, owner):
    service, run, user, _ = unit_input(db, clock, owner)

    class Editing(Model):
        async def stream(self, request):
            with db.write() as conn:
                conn.execute("UPDATE messages SET text='Changed during call' WHERE id=?", (user,))
            async for event in super().stream(request):
                yield event

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Editing([item(user)])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["state"] == "paused"
        with db.read() as conn:
            assert conn.execute("SELECT COUNT(*) FROM audit_findings").fetchone()[0] == 0
            assert conn.execute("SELECT COUNT(*) FROM audit_coverage").fetchone()[0] == 0
    finally:
        agent_jobs.configure(previous)


def test_multiple_turn_batches_supply_overlap_without_new_anchors(db, clock, owner):
    for _ in range(5):
        exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "overlap")
    with db.write() as conn:
        units = conn.execute(
            "SELECT * FROM audit_units WHERE run_id=? ORDER BY position", (run["id"],)
        ).fetchall()
        assert len(units) == 2
        service.publish(conn, units[0]["id"], [])
        inputs = build_input(conn, units[1])
        assert len(inputs["new_message_ids"]) == 2
        assert len(inputs["messages"]) == 6
        old = next(
            m["id"]
            for m in inputs["messages"]
            if m["id"] not in inputs["new_message_ids"] and m["role"] == "user"
        )
        with pytest.raises(DomainError):
            validate_output(json.dumps({"findings": [item(old)]}), inputs)


async def test_cancelling_uncertain_call_cannot_bypass_reconciliation(
    db, clock, owner, monkeypatch
):
    import assistant.audit.jobs as audit_jobs
    from assistant.usage.service import BudgetService

    service, run, _, _ = unit_input(db, clock, owner, cap_microusd=100)
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1000, day_microusd=1000, request_id="limits"
    )
    monkeypatch.setattr(audit_jobs, "upper_bound_microusd", lambda *_: 10)

    class Uncertain(Model):
        capabilities = Capabilities(live=True, paid=True)

        async def stream(self, request):
            yield ModelEvent("failed", {"code": "timeout", "message": "Outcome unknown"})

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Uncertain([])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["reason"] == "needs_reconciliation"
        service.cancel(owner, run["id"], "cancel-unknown")
        with pytest.raises(DomainError) as exc:
            service.start(owner, "bypass")
        assert exc.value.code == "needs_reconciliation"
    finally:
        agent_jobs.configure(previous)


async def test_deleted_known_feedback_cannot_be_republished_via_another_thread(db, clock, owner):
    from test_audit import complete

    _, old_user, _ = exchange(db, clock, owner, thread="old-thread")
    service = AuditService(db, clock)
    old = service.start(owner, "old")
    complete(service, db, old, [item(old_user)])
    _, user, _ = exchange(db, clock, owner, thread="new-thread")
    run = service.start(owner, "new")

    class Deleting(Model):
        async def stream(self, request):
            with db.write() as conn:
                conn.execute("DELETE FROM threads WHERE id='old-thread'")
            async for event in super().stream(request):
                yield event

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Deleting([item(user)])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["reason"] == "stale_input"
        with db.read() as conn:
            assert conn.execute("SELECT COUNT(*) FROM audit_findings").fetchone()[0] == 0
    finally:
        agent_jobs.configure(previous)


async def test_retry_after_reservation_attachment_is_idempotent(db, clock, owner, monkeypatch):
    import assistant.audit.jobs as module
    from assistant.jobs.handlers import JobRuntime
    from assistant.usage.service import BudgetService

    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "recover-hold", cap_microusd=100)
    jobs = JobService(db, clock)
    job = jobs.claim("w")
    budgets = BudgetService(db, clock)
    budgets.set_limits(owner, session_microusd=1000, day_microusd=1000, request_id="limits")
    hold = budgets.reserve(
        owner, job.study_session_id, 100, f"audit:{job.id}", purpose="feedback_audit"
    )
    with db.write() as conn:
        conn.execute(
            "INSERT INTO audit_charges(owner_id,run_id,reservation_id) VALUES(?,?,?)",
            (owner.owner_id, run["id"], hold.id),
        )
    model = Model([item(user)])
    model.capabilities = Capabilities(live=True, paid=True)
    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": model})
    monkeypatch.setattr(module, "upper_bound_microusd", lambda *_: 100)
    try:
        result = await HANDLER.run(job, JobRuntime(jobs, job, "w"))
        assert "pause" not in result
        jobs.finish(job, "w", result, publish=HANDLER.publish(job, result))
        assert service.get(owner, run["id"])["state"] == "completed"
        assert len(model.calls) == 1
    finally:
        agent_jobs.configure(previous)


async def test_oversized_thread_does_not_block_other_threads(db, clock, owner):
    exchange(db, clock, owner, text="x" * 170000, thread="a-large")
    _, user, _ = exchange(db, clock, owner, thread="b-normal")
    service = AuditService(db, clock)
    run = service.start(owner, "large-and-small")
    model = Model([item(user)])
    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": model})
    try:
        jobs = JobService(db, clock)
        for _ in range(2):
            await run_once(jobs, {"feedback_audit_unit": HANDLER}, "w")
        found = service.get(owner, run["id"])
        assert len(model.calls) == 1 and found["done_units"] == 1
        assert found["reason"] == "coverage_gap" and found["coverage_gaps"] == 1
    finally:
        agent_jobs.configure(previous)


async def test_retry_never_dispatches_against_a_released_reservation(db, clock, owner, monkeypatch):
    import assistant.audit.jobs as module
    from assistant.jobs.handlers import JobRuntime
    from assistant.usage.service import BudgetService, UsageOutcome

    _, user, _ = exchange(db, clock, owner)
    service = AuditService(db, clock)
    run = service.start(owner, "released-hold", cap_microusd=100)
    jobs = JobService(db, clock)
    job = jobs.claim("w")
    budgets = BudgetService(db, clock)
    budgets.set_limits(owner, session_microusd=1000, day_microusd=1000, request_id="limits")
    hold = budgets.reserve(
        owner, job.study_session_id, 100, f"audit:{job.id}", purpose="feedback_audit"
    )
    with db.write() as conn:
        conn.execute(
            "INSERT INTO audit_charges(owner_id,run_id,reservation_id) VALUES(?,?,?)",
            (owner.owner_id, run["id"], hold.id),
        )
    budgets.reconcile(owner, hold.id, UsageOutcome(0, dispatched=False))
    model = Model([item(user)])
    model.capabilities = Capabilities(live=True, paid=True)
    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": model})
    monkeypatch.setattr(module, "upper_bound_microusd", lambda *_: 100)
    try:
        result = await HANDLER.run(job, JobRuntime(jobs, job, "w"))
        jobs.finish(job, "w", result, publish=HANDLER.publish(job, result))
        assert service.get(owner, run["id"])["charged_microusd"] == 100
    finally:
        agent_jobs.configure(previous)


@pytest.mark.parametrize("throws", [False, True])
async def test_free_provider_failure_can_be_explicitly_resumed(db, clock, owner, throws):
    service, run, user, _ = unit_input(db, clock, owner)

    class Failing(Model):
        async def stream(self, request):
            if throws:
                raise ConnectionError("Local model disconnected")
            yield ModelEvent("failed", {"code": "timeout", "message": "Local model unavailable"})

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Failing([])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        saved = service.get(owner, run["id"])
        assert saved["state"] == "paused" and saved["reason"] == "provider_failed"
        assert saved["done_units"] == 0
        service.resume(owner, run["id"], "retry-local")
        agent_jobs.configure({"background": Model([item(user)])})
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["state"] == "completed"
    finally:
        agent_jobs.configure(previous)


async def test_known_paid_charge_allows_explicit_retry_without_erasing_cost(
    db, clock, owner, monkeypatch
):
    import assistant.audit.jobs as audit_jobs
    from assistant.usage.service import BudgetService

    service, run, user, _ = unit_input(db, clock, owner, cap_microusd=100)
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1000, day_microusd=1000, request_id="limits"
    )
    monkeypatch.setattr(audit_jobs, "upper_bound_microusd", lambda *_: 10)
    monkeypatch.setattr(audit_jobs, "charge_from_usage", lambda _: 5)

    class ChargedFailure(Model):
        capabilities = Capabilities(live=True, paid=True)

        async def stream(self, request):
            yield ModelEvent("usage", {"final": True})
            yield ModelEvent("failed", {"code": "error", "message": "Output lost"})

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": ChargedFailure([])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        saved = service.get(owner, run["id"])
        assert saved["reason"] == "ready_to_retry" and saved["charged_microusd"] == 5
        service.resume(owner, run["id"], "retry-known-charge")
        agent_jobs.configure({"background": Model([item(user)])})
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, run["id"])["charged_microusd"] == 5
        assert service.get(owner, run["id"])["state"] == "completed"
    finally:
        agent_jobs.configure(previous)


async def test_unknown_paid_call_also_blocks_resuming_another_paused_run(
    db, clock, owner, monkeypatch
):
    import assistant.audit.jobs as audit_jobs
    from assistant.usage.service import BudgetService

    service, earlier, _, _ = unit_input(db, clock, owner)

    class Failure(Model):
        async def stream(self, request):
            yield ModelEvent("failed", {"code": "timeout", "message": "Unavailable"})

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Failure([])})
    try:
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        service.get(owner, earlier["id"])
        BudgetService(db, clock).set_limits(
            owner, session_microusd=1000, day_microusd=1000, request_id="limits"
        )
        monkeypatch.setattr(audit_jobs, "upper_bound_microusd", lambda *_: 10)
        later = service.start(owner, "paid-later", cap_microusd=100)
        paid = Failure([])
        paid.capabilities = Capabilities(live=True, paid=True)
        agent_jobs.configure({"background": paid})
        await run_once(JobService(db, clock), {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, later["id"])["reason"] == "needs_reconciliation"
        with pytest.raises(DomainError) as error:
            service.resume(owner, earlier["id"], "must-not-bypass")
        assert error.value.code == "needs_reconciliation"
    finally:
        agent_jobs.configure(previous)


def test_released_audit_hold_is_reported_as_known_zero_cost(db, clock, owner):
    from assistant.usage.service import BudgetService, UsageOutcome

    service, run, _, _ = unit_input(db, clock, owner, cap_microusd=100)
    budgets = BudgetService(db, clock)
    budgets.set_limits(owner, session_microusd=1000, day_microusd=1000, request_id="limits")
    with db.read() as conn:
        session = conn.execute(
            "SELECT study_session_id FROM audit_runs WHERE id=?", (run["id"],)
        ).fetchone()[0]
    hold = budgets.reserve(owner, session, 10, "released-audit-hold", purpose="feedback_audit")
    with db.write() as conn:
        conn.execute(
            "INSERT INTO audit_charges(owner_id,run_id,reservation_id) VALUES(?,?,?)",
            (owner.owner_id, run["id"], hold.id),
        )
    budgets.reconcile(owner, hold.id, UsageOutcome(0, dispatched=False))
    saved = service.get(owner, run["id"])
    assert saved["charged_microusd"] == 0 and saved["actual_microusd"] == 0


@pytest.mark.parametrize("operation", ["start", "resume"])
async def test_cancelling_inflight_paid_call_keeps_uncertainty_guard(
    db, clock, owner, monkeypatch, operation
):
    import assistant.audit.jobs as audit_jobs
    from assistant.usage.service import BudgetService

    service, earlier, _, _ = unit_input(db, clock, owner)

    class Failure(Model):
        async def stream(self, request):
            yield ModelEvent("failed", {"code": "timeout", "message": "Unavailable"})

    previous = dict(agent_jobs._models)
    agent_jobs.configure({"background": Failure([])})
    try:
        jobs = JobService(db, clock)
        await run_once(jobs, {"feedback_audit_unit": HANDLER}, "w")
        service.get(owner, earlier["id"])
        BudgetService(db, clock).set_limits(
            owner, session_microusd=1000, day_microusd=1000, request_id="limits"
        )
        monkeypatch.setattr(audit_jobs, "upper_bound_microusd", lambda *_: 10)
        later = service.start(owner, "paid-inflight", cap_microusd=100)

        class Cancelling(Model):
            capabilities = Capabilities(live=True, paid=True)

            async def stream(self, request):
                service.cancel(owner, later["id"], "cancel-inflight")
                yield ModelEvent("failed", {"code": "timeout", "message": "Outcome unknown"})

        agent_jobs.configure({"background": Cancelling([])})
        await run_once(jobs, {"feedback_audit_unit": HANDLER}, "w")
        assert service.get(owner, later["id"])["state"] == "cancelled"
        with pytest.raises(DomainError) as error:
            if operation == "start":
                service.start(owner, "new-after-inflight")
            else:
                service.resume(owner, earlier["id"], "resume-after-inflight")
        assert error.value.code == "needs_reconciliation"
    finally:
        agent_jobs.configure(previous)
