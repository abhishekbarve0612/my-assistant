"""The bounded assistant loop: model rounds with native tool calls, inside one turn.

Per turn, at most four model rounds, six tool calls and 90 seconds (spec §7). The first
limit reached ends the loop with the useful partial result: the text already streamed
stays, and the turn completes with `limited_by` saying which limit ended it. The last
allowed round keeps the tools visible but asks for an answer (tool_choice "none"), so the
model writes one instead of calling again.

Every round is a separate paid call, admitted against the budget before dispatch. A
model without native tools gets the direct-chat path: exactly one call, no tools.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass

from assistant.agent import care
from assistant.agent.contracts import ModelMessage
from assistant.agent.tools import ToolRegistry
from assistant.conversations.service import Runner, TurnHandle, care_chat, direct_chat
from assistant.core.contracts import DomainError

BUDGET_CODES = {"budget_exceeded", "budget_not_configured", "budget_blocked", "unpriced"}


@dataclass(frozen=True)
class Limits:
    rounds: int = 4
    tool_calls: int = 6
    seconds: float = 90.0
    web_searches: int = 2


LIMIT_NOTES = {
    "rounds": "I stopped here because this reply used its allowed number of steps.",
    "tool_calls": "I stopped here because this reply used its allowed number of lookups.",
    "time": "I stopped here because this reply reached its time limit.",
    "budget": "I stopped here because the spending limit was reached.",
}


def agent_runner(registry: ToolRegistry, limits: Limits | None = None) -> Runner:
    async def run(handle: TurnHandle) -> None:
        await run_agent(handle, registry, limits or Limits())

    run.registry = registry  # type: ignore[attr-defined]
    return run


async def run_agent(handle: TurnHandle, registry: ToolRegistry, limits: Limits) -> None:
    if care.classify(handle.user_text()):
        await care_chat(handle)  # no tools and no study while the owner may be in crisis
        return
    model = handle.model("conversation")
    if not model.capabilities.native_tools:
        await direct_chat(handle)
        return

    loop = asyncio.get_running_loop()
    deadline = loop.time() + limits.seconds
    messages = handle.history()
    tools = registry.definitions()
    calls_used = 0
    results_by_id: dict[str, dict] = {}
    results_by_call: dict[str, dict] = {}
    produced_text = False

    for round_no in range(limits.rounds):
        last_round = round_no == limits.rounds - 1 or calls_used >= limits.tool_calls
        request = handle.build_request(
            messages=messages,
            tools=tools,
            tool_choice="none" if (last_round and tools) else "auto",
        )
        try:
            result = await handle.call(model, request, round_no, deadline=deadline, web_searches=0)
        except DomainError as exc:
            if exc.code in BUDGET_CODES and round_no > 0:
                _limited(handle, "budget", produced_text)
                return
            raise
        produced_text = produced_text or bool(result.text)
        if result.stopped:
            return
        if result.failure:
            failure = result.failure
            handle.fail(
                failure.get("code", "provider_error"),
                failure.get("message", "The model failed."),
                bool(failure.get("retryable")),
            )
            return
        if result.timed_out:
            _limited(handle, "time", produced_text)
            return
        if not result.tool_calls or last_round:
            if result.tool_calls:
                _limited(
                    handle,
                    "tool_calls" if calls_used >= limits.tool_calls else "rounds",
                    produced_text,
                )
            else:
                handle.complete()
            return

        messages.append(ModelMessage("assistant", _assistant_content(result)))
        tool_results = []
        for call in result.tool_calls:
            call_id, name = call.get("id", ""), call.get("name", "")
            arguments = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            key = json.dumps([name, arguments], sort_keys=True)
            if call_id in results_by_id:
                outcome = results_by_id[call_id]  # a repeated call ID never runs twice
            elif key in results_by_call:
                outcome = results_by_call[key]  # nor does the same call with the same input
            elif calls_used >= limits.tool_calls:
                outcome = {
                    "ok": False,
                    "error": {"code": "limit", "message": "No more tool calls this turn."},
                }
            elif loop.time() >= deadline:
                outcome = {"ok": False, "error": {"code": "limit", "message": "Out of time."}}
            else:
                calls_used += 1
                summary = registry.describe(name, arguments)
                handle.tool_activity(call_id, name, summary, "running")
                outcome = await registry.execute(
                    handle.ctx, handle.workspace_id, call_id, name, arguments
                )
                handle.tool_activity(call_id, name, summary, "done" if outcome["ok"] else "failed")
                results_by_call[key] = outcome
            results_by_id[call_id] = outcome
            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": json.dumps(outcome, ensure_ascii=False, default=str),
                    "is_error": not outcome["ok"],
                }
            )
        # All results of one round go back in a single user message.
        messages.append(ModelMessage("user", tool_results))
        if not handle.running():
            return


def _assistant_content(result) -> list[dict]:
    """The assistant message to send back: the provider's own content when it gave one."""
    if result.content:
        return result.content
    blocks: list[dict] = []
    if result.text:
        blocks.append({"type": "text", "text": result.text})
    for call in result.tool_calls:
        blocks.append(
            {
                "type": "tool_use",
                "id": call.get("id", ""),
                "name": call.get("name", ""),
                "input": call.get("arguments") or {},
            }
        )
    return blocks


def _limited(handle: TurnHandle, limit: str, produced_text: bool) -> None:
    note = LIMIT_NOTES[limit]
    handle.text(f"\n\n{note}" if produced_text else note)
    handle.complete(limited_by=limit)
