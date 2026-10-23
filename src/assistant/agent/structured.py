"""One structured policy call outside a conversation turn (jobs, reviews, proposals).

Admission, dispatch, and reconciliation follow the same rules as turns: a paid model is
quoted and reserved on the given study session before dispatch, and reconciled from
reported usage afterwards (missing usage keeps the whole hold charged). The result is
parsed, schema-checked, and checked against the policy's inputs before it is returned.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from dataclasses import dataclass

from assistant.agent.batches import Batches
from assistant.agent.contracts import ModelEvent, ModelPort, ModelRequest
from assistant.agent.costs import charge_from_usage, upper_bound_microusd
from assistant.agent.policies import Policy, check_output, parse_output
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.handlers import Deferred
from assistant.usage.service import BudgetService, UsageOutcome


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
) -> StructuredResult:
    """Raises DomainError for budget refusals, model failures, and rejected output.

    With `batch_key`, and a model that takes batches, the call goes through the provider's
    batch API (agent/batches.py): this raises jobs.handlers.Deferred until the result is in."""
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
    if failure is not None:
        raise DomainError(
            failure.get("code", "provider_error"),
            failure.get("message", "The model failed."),
            retryable=bool(failure.get("retryable")),
        )
    # With server tools the reply can hold several text blocks; the answer is the last.
    texts = [b.get("text", "") for b in content or [] if b.get("type") == "text"]
    if texts and request.server_tools:
        text = texts[-1]
    data = check_output(policy, parse_output(policy, text), inputs or {})
    return StructuredResult(data, reservation_id, charged, usage)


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
