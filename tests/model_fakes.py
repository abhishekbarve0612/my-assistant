"""Fake models and helpers for conversation tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from assistant.agent.contracts import Capabilities, ModelEvent, ModelRequest
from assistant.conversations.service import ConversationService
from assistant.core.contracts import OwnerContext
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService, WorkspaceService

PAID_MODEL = "claude-haiku-5-5"


def text(value: str) -> ModelEvent:
    return ModelEvent("text_delta", {"text": value})


def usage(
    input_tokens: int = 100, output_tokens: int | None = 20, final: bool = True
) -> ModelEvent:
    part = {"model": PAID_MODEL, "input_tokens": input_tokens, "output_tokens": output_tokens}
    return ModelEvent("usage", {"parts": [part], "web_searches": 0, "final": final})


DONE = ModelEvent("completed", {"stop_reason": "end_turn"})


class GatedModel:
    """Plays scripted calls. A step that is an asyncio.Event pauses until it is set."""

    def __init__(self, *calls: list, paid: bool = False) -> None:
        self.calls = list(calls)
        self.requests: list[ModelRequest] = []
        self.model = PAID_MODEL if paid else "demo"
        self.capabilities = Capabilities(native_tools=True, usage=True, paid=paid)

    @property
    def dispatches(self) -> int:
        return len(self.requests)

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        steps = self.calls.pop(0) if self.calls else [text("ok"), DONE]
        for step in steps:
            if isinstance(step, asyncio.Event):
                await step.wait()
            else:
                yield step


def make_service(db, clock, model, **kwargs) -> ConversationService:
    return ConversationService(
        db,
        clock,
        models={"conversation": model, "background": model},
        study_sessions=StudySessions(db, clock),
        budgets=BudgetService(db, clock),
        settings=SettingsService(db, clock),
        **kwargs,
    )


def make_thread(db, clock, ctx: OwnerContext, workspace_id: str, request_id: str = "t1") -> str:
    return WorkspaceService(db, clock).create_thread(
        ctx, workspace_id, "Locks", "tutor", request_id
    )["id"]


def set_budget(db, clock, ctx: OwnerContext, usd_micro: int = 1_000_000) -> None:
    BudgetService(db, clock).set_limits(
        ctx, session_microusd=usd_micro, day_microusd=usd_micro, request_id="budget"
    )


async def finished(service: ConversationService, turn_id: str) -> None:
    task = service._tasks.get(turn_id)
    if task is not None:
        await task


async def collect(service: ConversationService, ctx, turn_id: str, after: int = 0) -> list[dict]:
    return [event async for event in service.events(ctx, turn_id, after)]


async def until_seq(service: ConversationService, ctx, turn_id: str, seq: int) -> None:
    for _ in range(200):
        if service.get_turn(ctx, turn_id)["last_seq"] >= seq:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"turn never reached seq {seq}")
