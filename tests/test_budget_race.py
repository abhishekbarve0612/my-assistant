"""A foreground turn and a background job share one budget: only what fits is dispatched."""

import asyncio

import pytest

from assistant.agent.contracts import ModelMessage
from assistant.agent.costs import upper_bound_microusd
from assistant.agent.policies import policy
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError
from assistant.usage.service import BudgetService, StudySessions
from model_fakes import DONE, GatedModel, finished, make_service, make_thread, text, usage


async def test_a_held_turn_leaves_no_room_for_a_background_job(db, clock, owner):
    gate = asyncio.Event()
    model = GatedModel([text("Working on it."), gate, usage(100, 20), DONE], paid=True)
    service = make_service(db, clock, model)
    thread = make_thread(db, clock, owner, "workspace-a")
    p = policy("bookmark")
    request = p.request([ModelMessage.text("user", "Summarise the session.")])
    job_bound = upper_bound_microusd(model.model, request)
    budgets = BudgetService(db, clock)
    budgets.set_limits(owner, session_microusd=10**6, day_microusd=10**6, request_id="b1")

    turn = service.start(owner, thread, "Explain a mutex.", "turn-1")
    for _ in range(1000):  # until the turn has reserved and dispatched
        if model.requests:
            break
        await asyncio.sleep(0)
    assert model.requests
    held = budgets.day_summary(owner)["held_microusd"]
    # The day now has room for the turn's hold, and a little less than the job's on top.
    limit = held + job_bound - 1
    budgets.set_limits(owner, session_microusd=limit, day_microusd=limit, request_id="b2")

    background = GatedModel(paid=True)
    with pytest.raises(DomainError) as refused:
        await run_policy(
            owner,
            p,
            request,
            background,
            budgets=budgets,
            study_session_id=StudySessions(db, clock).current(owner),
            request_id="job-1",
        )
    assert refused.value.code == "budget_exceeded"
    assert background.dispatches == 0

    gate.set()
    await finished(service, turn["turn_id"])
    summary = budgets.day_summary(owner)
    assert summary["committed_microusd"] <= limit
    assert summary["held_microusd"] == 0
