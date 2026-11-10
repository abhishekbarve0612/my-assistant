"""One bounded model call per child job; publication and coverage commit together."""

import contextlib
import uuid
from datetime import datetime

from assistant.agent import jobs as agent_jobs
from assistant.agent.costs import charge_from_usage, upper_bound_microusd
from assistant.agent.structured import _consume
from assistant.audit.extraction import build_input, make_request, validate_output
from assistant.audit.service import AuditService, enqueue_next, source_signature
from assistant.core.clock import FrozenClock, stamp
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, register
from assistant.usage.service import BudgetService, UsageOutcome


def _pause(conn, run_id, reason, now):
    conn.execute(
        "UPDATE audit_runs SET state='paused',reason=?,updated_at=? WHERE id=? AND "
        "state IN ('queued','running')",
        (reason, now, run_id),
    )


async def run(job, runtime):
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        unit = conn.execute(
            "SELECT * FROM audit_units WHERE id=? AND run_id=? AND owner_id=?",
            (job.payload["unit_id"], job.payload["run_id"], job.owner_id),
        ).fetchone()
        parent = conn.execute(
            "SELECT * FROM audit_runs WHERE id=? AND owner_id=?",
            (job.payload["run_id"], job.owner_id),
        ).fetchone()
        if unit is None or parent is None or parent["state"] not in ("queued", "running"):
            return {"unit_id": job.payload["unit_id"], "skipped": True}
        if unit["job_id"] != job.id:
            return {"unit_id": unit["id"], "skipped": True}
        try:
            inputs = build_input(conn, unit)
        except DomainError as exc:
            return {"unit_id": unit["id"], "pause": exc.code}
    model = agent_jobs.live_model("background", "feedback_audit")
    if model is None:
        return {"unit_id": unit["id"], "pause": "no_live_model"}
    request = make_request(inputs, unit, job.study_session_id)
    reservation = None
    budgets = BudgetService(db, clock)
    if model.capabilities.paid:
        if not parent["cap_microusd"]:
            return {"unit_id": unit["id"], "pause": "run_cap"}
        bound = upper_bound_microusd(model.model, request)
        try:
            request_id = f"audit:{job.id}"
            with db.read() as conn:
                previous = conn.execute(
                    "SELECT request_id,state FROM budget_reservations WHERE owner_id=? "
                    "AND (request_id=? OR request_id LIKE ?) ORDER BY rowid DESC LIMIT 1",
                    (job.owner_id, request_id, request_id + ":%"),
                ).fetchone()
            if previous and previous["state"] == "held":
                request_id = previous["request_id"]
            elif previous and previous["state"] == "released":
                request_id += f":retry:{uuid.uuid4().hex}"
            elif previous:
                return {"unit_id": unit["id"], "pause": "needs_reconciliation"}
            reservation = budgets.reserve(
                job.ctx, job.study_session_id, bound, request_id, purpose="feedback_audit"
            )
            # Existing session/day admission happens first. The additional run admission
            # is transactional; a refusal releases the undispatched global hold.
            with db.write() as conn:
                current = conn.execute(
                    "SELECT state,cap_microusd FROM audit_runs WHERE id=?", (parent["id"],)
                ).fetchone()
                spent = conn.execute(
                    "SELECT COALESCE(SUM(b.charged_microusd),0) FROM audit_charges a JOIN "
                    "budget_reservations b ON b.id=a.reservation_id WHERE a.run_id=?",
                    (parent["id"],),
                ).fetchone()[0]
                attached = conn.execute(
                    "SELECT 1 FROM audit_charges WHERE reservation_id=? AND run_id=?",
                    (reservation.id, parent["id"]),
                ).fetchone()
                if current["state"] not in ("queued", "running"):
                    raise DomainError("cancelled", "The audit was cancelled before dispatch.")
                if spent + (0 if attached else bound) > current["cap_microusd"]:
                    raise DomainError("run_cap", "Choose an additional allowance to continue.")
                conn.execute(
                    "INSERT OR IGNORE INTO audit_charges(owner_id,run_id,reservation_id) "
                    "VALUES(?,?,?)",
                    (job.owner_id, parent["id"], reservation.id),
                )
        except DomainError as exc:
            if reservation:
                budgets.reconcile(job.ctx, reservation.id, UsageOutcome(0, dispatched=False))
            return {"unit_id": unit["id"], "pause": exc.code}
    try:
        runtime.mark_dispatch(reservation.id if reservation else None)
    except BaseException:
        if reservation:
            budgets.reconcile(job.ctx, reservation.id, UsageOutcome(0, dispatched=False))
        raise
    events = []
    try:
        async with contextlib.aclosing(model.stream(request)) as stream:
            async for event in stream:
                events.append(event)
    except Exception:
        if reservation is None:
            return {"unit_id": unit["id"], "pause": "provider_failed"}
        raise
    finally:
        text, usage, failure, dispatched, _content = _consume(events)
        if reservation:
            budgets.reconcile(
                job.ctx,
                reservation.id,
                UsageOutcome(charge_from_usage(usage), dispatched=dispatched, usage=usage),
            )
    if failure:
        # Unknown provider outcomes must not be automatically re-dispatched.
        return {
            "unit_id": unit["id"],
            "pause": "needs_reconciliation"
            if reservation and not failure.get("not_dispatched")
            else "provider_failed",
        }
    if not any(event.type == "completed" for event in events):
        return {
            "unit_id": unit["id"],
            "pause": "needs_reconciliation" if reservation else "provider_failed",
        }
    try:
        findings = validate_output(text, inputs)
    except DomainError as exc:
        return {"unit_id": unit["id"], "pause": exc.code}
    return {
        "unit_id": unit["id"],
        "_findings": findings,
        "_source_signature": inputs["source_signature"],
    }


def publish(job, result):
    findings = result.pop("_findings", None)
    signature = result.pop("_source_signature", None)
    clock = FrozenClock(datetime.fromisoformat(result.pop("_at")))

    def commit(conn):
        unit = conn.execute(
            "SELECT * FROM audit_units WHERE id=? AND owner_id=?", (result["unit_id"], job.owner_id)
        ).fetchone()
        if unit is None or unit["job_id"] != job.id:
            return
        if result.get("pause") == "coverage_gap":
            conn.execute("UPDATE audit_units SET state='gap' WHERE id=?", (unit["id"],))
            enqueue_next(conn, unit["run_id"], stamp(clock.now()))
        elif result.get("pause"):
            _pause(conn, unit["run_id"], result["pause"], stamp(clock.now()))
        elif findings is not None:
            try:
                if signature != source_signature(conn, unit["workspace_id"]):
                    raise DomainError("stale_input", "The feedback source context changed.")
                AuditService(None, clock).publish(conn, unit["id"], findings)
                result["findings_count"] = len(findings)
            except DomainError as exc:
                if exc.code not in ("stale_input", "cancelled"):
                    raise
                _pause(conn, unit["run_id"], exc.code, stamp(clock.now()))

    return commit


async def _run(job, runtime):
    result = await run(job, runtime)
    result["_at"] = stamp(runtime.service.clock.now())
    return result


HANDLER = Handler(_run, publish)
register("feedback_audit_unit", HANDLER)
