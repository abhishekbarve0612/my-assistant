"""One structured policy call outside a conversation turn (jobs, reviews, proposals).

Admission, dispatch, and reconciliation follow the same rules as turns: a paid model is
quoted and reserved on the given study session before dispatch, and reconciled from
reported usage afterwards (missing usage keeps the whole hold charged). The result is
parsed, schema-checked, and checked against the policy's inputs before it is returned.

A result that fails its contract is not thrown away whole (agent quality review, phase 5):
for list policies, items that fail their own check are dropped and the rest kept; anything
else gets one repair round, where the model sees the problems and returns corrected JSON
(a second paid call, reserved like the first). Batch results are not repaired.
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from assistant.agent.batches import Batches
from assistant.agent.contracts import ModelEvent, ModelMessage, ModelPort, ModelRequest
from assistant.agent.costs import charge_from_usage, upper_bound_microusd
from assistant.agent.policies import OutputRejected, Policy, check_output, parse_output
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.handlers import Deferred
from assistant.usage.service import BudgetService, UsageOutcome

# Policies whose result is a list of independent items: an item that fails its check is
# dropped, and the rest are kept, as long as at least one remains.
SALVAGE = {
    "mail_extract": "items",
    "recall": "items",
    "note_review": "marks",
    "question_extract": "questions",
    "note_points": "points",
    "drill_set": "questions",
    "study_milestone_extract": "items",
}
REPAIR = (
    "That JSON was rejected for these reasons:\n{problems}\n"
    "Return the whole corrected JSON object only, keeping everything that was right."
)
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StructuredResult:
    data: dict
    reservation_id: str | None
    charged_microusd: int | None
    usage: dict | None


async def run_policy(
    ctx: OwnerContext,
    policy: Policy,
    request: ModelRequest,
    model: ModelPort,
    *,
    budgets: BudgetService,
    study_session_id: str | None,
    request_id: str,
    inputs: dict | None = None,
    on_dispatch: Callable[[str | None], None] | None = None,
    batch_key: str | None = None,
    job_id: str | None = None,
    trace: Callable[[str, str, ModelRequest, dict], None] | None = None,
) -> StructuredResult:
    """Raises DomainError for budget refusals, model failures, and rejected output.

    With `batch_key`, and a model that takes batches, the call goes through the provider's
    batch API (agent/batches.py): this raises jobs.handlers.Deferred until the result is in.

    `trace` receives each request and its reply (stage, model, request, reply), the repair
    round included, before anything is checked; it must not raise."""

    def traced(stage: str, sent: ModelRequest, text: str, failure, usage) -> None:
        if trace is not None:
            trace(stage, model.model, sent, {"text": text, "failure": failure, "usage": usage})

    # Every call is traced against its owner, whichever caller built the request.
    request.attribution.setdefault("owner_id", ctx.owner_id)
    batches = Batches(budgets.db, budgets.clock) if batch_key and model.capabilities.batch else None
    found = batches.find(ctx, batch_key) if batches else None
    reservation_id = found.reservation_id if found else None
    if found is None and model.capabilities.paid:
        if study_session_id is None:
            raise DomainError("budget_not_configured", "Paid work needs a study session.")
        reservation_id = budgets.reserve(
            ctx,
            study_session_id,
            upper_bound_microusd(model.model, request),
            request_id=request_id,
            purpose=f"policy:{policy.name}",
        ).id
    if found is None and on_dispatch is not None:
        on_dispatch(reservation_id)  # e.g. JobRuntime.mark_dispatch, before anything is sent
    if batches is not None:
        if found is None:
            try:
                await batches.submit(ctx, model, request, batch_key, reservation_id, job_id)
            except Deferred:
                raise
            except BaseException:
                if reservation_id is not None:  # the request may have gone: keep the hold
                    budgets.reconcile(ctx, reservation_id, UsageOutcome(None, dispatched=True))
                raise
        events = await batches.collect(ctx, model, found, request)
        text, usage, failure, dispatched, content = _consume(events)
        charged = charge_from_usage(usage)
        if reservation_id is not None and not found.reconciled:
            budgets.reconcile(
                ctx,
                reservation_id,
                UsageOutcome(actual_microusd=charged, dispatched=dispatched, usage=usage),
            )
        batches.mark_reconciled(found.id)
    else:
        text, usage, failure, content, charged = await _stream(
            ctx, model, request, budgets, reservation_id
        )
    traced(policy.name, request, text, failure, usage)
    _raise_failure(failure)
    text = _answer(request, text, content)
    try:
        data = _checked(policy, text, inputs or {})
    except OutputRejected as exc:
        if batches is not None or request.server_tools:
            raise
        # One repair round: the model sees its answer and what was wrong with it.
        problems = "\n".join(f"- {p}" for p in exc.details.get("problems", []))
        study_policy = policy.name.startswith("study_")
        if study_policy:
            log.warning(
                "Study Coach repairing output stage=%s request=%s details=%s",
                policy.name, request_id, exc.details,
            )
        repair = replace(
            request,
            messages=[
                *request.messages,
                *([ModelMessage.text("assistant", text)] if text.strip() else []),
                ModelMessage.text("user", REPAIR.format(problems=problems) + (
                    "\nRedo the original task. Return its output fields, "
                    "never the input study records." if study_policy else ""
                )),
            ],
        )
        repair_reservation = None
        if model.capabilities.paid:
            repair_reservation = budgets.reserve(
                ctx,
                study_session_id,
                upper_bound_microusd(model.model, repair),
                request_id=f"{request_id}:repair",
                purpose=f"policy:{policy.name}:repair",
            ).id
        text, repair_usage, failure, content, repair_charged = await _stream(
            ctx, model, repair, budgets, repair_reservation
        )
        traced(f"{policy.name}:repair", repair, text, failure, repair_usage)
        _raise_failure(failure)
        try:
            data = _checked(policy, _answer(repair, text, content), inputs or {})
        except OutputRejected:
            if study_policy:
                raise  # Report what is still invalid after the repair.
            raise exc from None  # the first answer's problems say more than the repair's
        usage = repair_usage
        if charged is not None or repair_charged is not None:
            charged = (charged or 0) + (repair_charged or 0)
    return StructuredResult(data, reservation_id, charged, usage)


async def _stream(
    ctx: OwnerContext,
    model: ModelPort,
    request: ModelRequest,
    budgets: BudgetService,
    reservation_id: str | None,
):
    """One direct call, reconciled whatever happens: text, usage, failure, content, charge."""
    events: list[ModelEvent] = []
    try:
        async with contextlib.aclosing(model.stream(request)) as stream:
            async for event in stream:
                events.append(event)
    finally:
        text, usage, failure, dispatched, content = _consume(events)
        charged = charge_from_usage(usage)
        if reservation_id is not None:
            budgets.reconcile(
                ctx,
                reservation_id,
                UsageOutcome(actual_microusd=charged, dispatched=dispatched, usage=usage),
            )
    return text, usage, failure, content, charged


def _raise_failure(failure: dict | None) -> None:
    if failure is not None:
        raise DomainError(
            failure.get("code", "provider_error"),
            failure.get("message", "The model failed."),
            retryable=bool(failure.get("retryable")),
        )


def _answer(request: ModelRequest, text: str, content) -> str:
    # With server tools the reply can hold several text blocks; the answer is the last.
    texts = [b.get("text", "") for b in content or [] if b.get("type") == "text"]
    return texts[-1] if texts and request.server_tools else text


def _checked(policy: Policy, text: str, inputs: dict) -> dict:
    """Parse and check; for list policies, drop the items that fail and keep the rest."""
    data = parse_output(policy, text)
    field = SALVAGE.get(policy.name)
    for _ in range(50):
        try:
            return check_output(policy, data, inputs)
        except OutputRejected as exc:
            problems = exc.details.get("problems", [])
            pattern = re.compile(rf"^{field}\[(\d+)\]") if field else None
            matches = [pattern.match(p) for p in problems] if pattern else []
            if not matches or not all(matches):
                raise
            bad = {int(m.group(1)) for m in matches}
            kept = [item for i, item in enumerate(data[field]) if i not in bad]
            if not kept:
                raise
            data = {**data, field: kept}
    raise OutputRejected(policy.name, ["too many items failed their checks"])


def _consume(events: list[ModelEvent]):
    """Text, usage, failure, whether anything was sent, and the final content."""
    text, usage, failure, dispatched, content = "", None, None, True, None
    for event in events:
        if event.type == "text_delta":
            text += event.payload.get("text", "")
        elif event.type == "usage":
            usage = event.payload
        elif event.type == "completed":
            content = event.payload.get("content")
        elif event.type == "failed":
            failure = event.payload
            dispatched = not failure.get("not_dispatched")
    return text, usage, failure, dispatched, content
