"""The bounded assistant loop: model rounds with native tool calls, inside one turn.

Per turn, at most eight model rounds, ten tool calls and 120 seconds (raised from the
spec's 4/6/90 by the 2026-10-23 quality review, so a real question can look things up and
still answer). The first limit reached ends the loop with the useful partial result: the
text already streamed stays, and the turn completes with `limited_by` saying which limit
ended it; the app shows that as a quiet chip, so no canned sentence is added to a reply
that already says something. The last allowed round keeps the tools visible but asks for
an answer (tool_choice "none"), so the model writes one instead of calling again.

A reply cut off by the output limit is continued once in a further round; if it is cut
again the turn completes with `limited_by="length"`. A retryable provider failure before
any text or tool call is retried once after a short pause.

Every round is a separate paid call, admitted against the budget before dispatch. A
model without native tools gets the direct-chat path: exactly one call, no tools.

Tutor and coach turns may also use the provider's web search and web fetch, at most two
searches and three fetched pages per turn in all. Each round's quote reserves the search
fees and result tokens that round allows, and reported usage reconciles them. Research is
offered only when it can be priced: an unpriced model gets no research rather than free
research.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, replace

from assistant.agent import care
from assistant.agent.contracts import ModelMessage
from assistant.agent.tools import GROUP_OF, WEB_TOOLS, ToolRegistry
from assistant.conversations.service import Runner, TurnHandle, care_chat, direct_chat
from assistant.core.contracts import DomainError
from assistant.ide.tools import IDE_TOOLS
from assistant.usage.pricing import quote

BUDGET_CODES = {"budget_exceeded", "budget_not_configured", "budget_blocked", "unpriced"}


@dataclass(frozen=True)
class Limits:
    rounds: int = 8
    tool_calls: int = 10
    seconds: float = 120.0
    web_searches: int = 2
    web_fetches: int = 3


# Written only when the turn produced no text at all; otherwise `limited_by` alone says it.
LIMIT_NOTES = {
    "rounds": "I stopped here because this reply used its allowed number of steps.",
    "tool_calls": "I stopped here because this reply used its allowed number of lookups.",
    "time": "I stopped here because this reply reached its time limit.",
    "budget": "I stopped here because the spending limit was reached.",
    "length": "I stopped here because this reply reached its length limit.",
}
CONTINUE = (
    "Your reply was cut off by the length limit. Continue exactly where it stopped, "
    "mid-sentence if needed, without repeating or summarising what you already wrote."
)
RETRY_DELAY_SECONDS = 1.0


# What a small local model is offered (Capabilities.compact): the everyday core, by role.
COMPACT_TOOLS = frozenset(
    {
        # The study roles' groups (tools.py GROUPS) that hold the tools below.
        "plan",
        "material",
        "practice",
        "today",
        "set_reminder",
        "accept_suggestion",
        "propose_action",
        "propose_memory",
        "search_sources",
        "quiz_me",
        "record_attempt",
        "save_reflection",
    }
)
COMPACT_ROUNDS = 3
COMPACT_NOTE = (
    "Only the tools attached to this request are available right now; for anything else, "
    "answer directly or say where in the app to do it."
)

RESEARCH_ROLES = {"study", "tutor", "coach", "thinking_partner"}
SERVER_ACTIVITY = {"web_search": "Searched the web", "web_fetch": "Read a web page"}


def research_tools(model) -> list[str]:
    """The server tools a model may use: none unless they are supported and priced."""
    if not model.capabilities.server_tools:
        return []
    try:
        quote(model.model, 0, 0, web_searches=1).bound()
    except DomainError:
        return []
    return ["web_search", "web_fetch"]


def agent_runner(
    registry: ToolRegistry, limits: Limits | None = None, web=None, ide=None
) -> Runner:
    """`web` (research/web.py) decides per turn whether research uses the provider's tools,
    Brave through the app's own tools, or nothing. `ide` (ide/service.py) says whether the
    thread has an editor folder it may read; without one its tools are not offered."""

    async def run(handle: TurnHandle) -> None:
        await run_agent(handle, registry, limits or Limits(), web, ide)

    run.registry = registry  # type: ignore[attr-defined]
    return run


async def run_agent(
    handle: TurnHandle, registry: ToolRegistry, limits: Limits, web=None, ide=None
) -> None:
    if care.classify(handle.user_text()):
        await care_chat(handle)  # no tools and no study while the owner may be in crisis
        return
    if handle.mode == "drill" and getattr(handle.service, "drill", None) is not None:
        await handle.service.drill.run_turn(handle)  # the server asks, marks and moves on
        return
    model = handle.model("conversation")
    note = getattr(model, "fallback_note", None)
    if note:
        handle.tool_activity("model_fallback", "model_fallback", note, "done")
    if not model.capabilities.native_tools:
        await direct_chat(handle)
        return

    compact = model.capabilities.compact
    if compact:
        limits = replace(limits, rounds=min(limits.rounds, COMPACT_ROUNDS))
    loop = asyncio.get_running_loop()
    deadline = loop.time() + limits.seconds
    messages = handle.history()
    research = research_tools(model) if handle.role in RESEARCH_ROLES else []
    mode = "provider" if research else "off"
    if web is not None and handle.role in RESEARCH_ROLES:
        mode = web.mode(handle.ctx, provider_tools=bool(research))
    if mode != "provider":
        research = []
    # The app's own web tools are offered only when research goes through its own search.
    hidden = frozenset() if mode == "search" else frozenset(WEB_TOOLS)
    if ide is None or not ide.linked(handle.ctx, handle.thread_id):
        hidden |= IDE_TOOLS
    tools = registry.definitions(handle.role, hidden=hidden, mode=handle.mode)
    if compact:
        tools = [t for t in tools if t.name in COMPACT_TOOLS]
    offered = {t.name for t in tools}
    used = {"web_search": 0, "web_fetch": 0}
    allowance = {"web_search": limits.web_searches, "web_fetch": limits.web_fetches}
    # The same per-turn allowance holds for the app's own search and page reads.
    app_used = {"search_web": 0, "read_web_page": 0}
    app_allowance = {"search_web": limits.web_searches, "read_web_page": limits.web_fetches}
    calls_used = 0
    results_by_id: dict[str, dict] = {}
    results_by_call: dict[str, dict] = {}
    produced_text = False
    continued = False
    calls = 0  # model calls so far; a retry is a call but not a round

    async def call_model(request):
        nonlocal calls
        result = await handle.call(model, request, calls, deadline=deadline)
        calls += 1
        failure = result.failure or {}
        if (
            failure.get("retryable")
            and not result.text
            and not result.tool_calls
            and not result.stopped
            and loop.time() + RETRY_DELAY_SECONDS < deadline
        ):
            await asyncio.sleep(RETRY_DELAY_SECONDS)
            result = await handle.call(model, request, calls, deadline=deadline)
            calls += 1
        return result

    await handle.prepare()
    for round_no in range(limits.rounds):
        last_round = round_no == limits.rounds - 1 or calls_used >= limits.tool_calls
        remaining = {name: allowance[name] - used[name] for name in allowance}
        server = [] if last_round else [n for n in research if remaining[n] > 0]
        request = handle.build_request(
            messages=messages,
            tools=tools,
            server_tools=server,
            server_tool_uses={n: remaining[n] for n in server},
            tool_choice="none" if (last_round and (tools or research)) else "auto",
            extra_volatile=(COMPACT_NOTE,) if compact else (),
        )
        try:
            result = await call_model(request)
        except DomainError as exc:
            if exc.code in BUDGET_CODES and round_no > 0:
                _limited(handle, "budget", produced_text)
                return
            raise
        produced_text = produced_text or bool(result.text)
        if result.usage:
            used["web_search"] += int(result.usage.get("web_searches") or 0)
            used["web_fetch"] += int(result.usage.get("web_fetches") or 0)
        _server_activity(handle, result)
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
        if result.stop_reason == "pause_turn" and not result.tool_calls:
            # The provider paused a long server-tool turn; send its content back to resume.
            if last_round:
                _limited(handle, "rounds", produced_text)
                return
            messages.append(ModelMessage("assistant", _assistant_content(result)))
            continue
        if result.stop_reason == "max_tokens" and not result.tool_calls:
            if continued or last_round:
                _limited(handle, "length", produced_text)
                return
            continued = True
            messages.append(ModelMessage("assistant", _assistant_content(result)))
            messages.append(ModelMessage.text("user", CONTINUE))
            continue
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
        # Decide every call first (repeats, limits), then run them: read-only calls next to
        # each other run at the same time, anything that writes runs on its own, in order.
        outcomes: list[dict | None] = []
        planned: list[tuple[int, str, str, dict, str]] = []
        first_by_key: dict[str, int] = {}
        repeats: dict[int, int] = {}
        for index, call in enumerate(result.tool_calls):
            call_id, name = call.get("id", ""), call.get("name", "")
            arguments = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            if name not in offered and GROUP_OF.get(name) in offered:
                # A grouped tool called by its own name, as in an older turn: run it as the
                # group's action.
                name, arguments = GROUP_OF[name], {"action": name, **arguments}
            key = json.dumps([name, arguments], sort_keys=True)
            outcome = None
            if call_id in results_by_id:
                outcome = results_by_id[call_id]  # a repeated call ID never runs twice
            elif key in results_by_call:
                outcome = results_by_call[key]  # nor does the same call with the same input
            elif key in first_by_key:
                repeats[index] = first_by_key[key]  # the same call twice in one round
            elif name not in offered:
                outcome = {
                    "ok": False,
                    "error": {"code": "unknown_tool", "message": f"There is no tool named {name}."},
                }
            elif name in app_used and app_used[name] >= app_allowance[name]:
                outcome = {
                    "ok": False,
                    "error": {"code": "limit", "message": "No more of these this reply."},
                }
            elif calls_used >= limits.tool_calls:
                outcome = {
                    "ok": False,
                    "error": {"code": "limit", "message": "No more tool calls this turn."},
                }
            elif loop.time() >= deadline:
                outcome = {"ok": False, "error": {"code": "limit", "message": "Out of time."}}
            else:
                calls_used += 1
                if name in app_used:
                    app_used[name] += 1
                first_by_key[key] = index
                planned.append((index, call_id, name, arguments, key))
            outcomes.append(outcome)

        async def execute(call_id: str, name: str, arguments: dict) -> dict:
            summary = registry.describe(name, arguments)
            handle.tool_activity(call_id, name, summary, "running")
            outcome = await registry.execute(
                handle.ctx,
                handle.workspace_id,
                call_id,
                name,
                arguments,
                thread_id=handle.thread_id,
                message_id=handle.user_message_id,
                role=handle.role,
                mode=handle.mode,
            )
            handle.tool_activity(call_id, name, summary, "done" if outcome["ok"] else "failed")
            if not registry.read_only(name, arguments):
                handle.note(_note(summary, outcome))
            return outcome

        for group in _groups(planned, registry):
            done = await asyncio.gather(*(execute(c, n, a) for _, c, n, a, _ in group))
            for (index, _, _, _, key), outcome in zip(group, done, strict=True):
                outcomes[index] = outcome
                results_by_call[key] = outcome
        for index, first in repeats.items():
            outcomes[index] = outcomes[first]

        tool_results = []
        for call, outcome in zip(result.tool_calls, outcomes, strict=True):
            call_id = call.get("id", "")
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


# Result fields worth keeping in a reply's tool note: enough to refer back to the thing.
NOTE_FIELDS = ("id", "href", "title", "state", "at", "source_id")


def _note(summary: str, outcome: dict) -> str:
    """One line for the history about a tool that changed something."""
    if not outcome.get("ok"):
        return f"{summary} (failed: {outcome.get('error', {}).get('message', 'error')})"
    result = outcome.get("result")
    if not isinstance(result, dict):
        return summary
    kept = [f"{k} {result[k]}" for k in NOTE_FIELDS if result.get(k) not in (None, "")]
    return f"{summary} ({', '.join(kept)})" if kept else summary


def _groups(planned: list, registry: ToolRegistry) -> list[list]:
    """Consecutive read-only calls form one group, run together; each write is its own."""
    groups: list[list] = []
    for item in planned:
        reads = registry.read_only(item[2], item[3])
        if reads and groups and registry.read_only(groups[-1][-1][2], groups[-1][-1][3]):
            groups[-1].append(item)
        else:
            groups.append([item])
    return groups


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


def _server_activity(handle: TurnHandle, result) -> None:
    """Show provider-run searches and fetches like other tool activity."""
    for block in result.content or []:
        if block.get("type") == "server_tool_use" and block.get("name") in SERVER_ACTIVITY:
            arguments = block.get("input") or {}
            detail = arguments.get("query") or arguments.get("url") or ""
            summary = SERVER_ACTIVITY[block["name"]] + (f": {detail}"[:120] if detail else "")
            handle.tool_activity(block.get("id", ""), block["name"], summary, "done")


def _limited(handle: TurnHandle, limit: str, produced_text: bool) -> None:
    if not produced_text:
        handle.text(LIMIT_NOTES[limit])
    handle.complete(limited_by=limit)
