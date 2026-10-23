"""Each role is offered only its tools (V4 task H3), and a call outside them is refused."""

import asyncio

from assistant.agent.tools import ROLE_TOOLS, Tool, ToolRegistry
from assistant.core.contracts import OwnerContext


def _tool(name: str) -> Tool:
    return Tool(
        name=name,
        description=f"{name} tool",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        handler=lambda call, args: {"ran": name},
    )


NAMES = ["park_tangent", "propose_action", "propose_preference", "record_attempt", "save_bookmark"]


def test_roles_get_their_own_tools_in_a_fixed_order():
    registry = ToolRegistry([_tool(n) for n in reversed(NAMES)])
    assert [t.name for t in registry.definitions("tutor")] == NAMES
    assert [t.name for t in registry.definitions("interviewer")] == ["record_attempt"]
    assert [t.name for t in registry.definitions("thinking_partner")] == sorted(
        ROLE_TOOLS["thinking_partner"] & set(NAMES)
    )
    # The mentor gets personal tools, not study ones (agent quality review).
    assert [t.name for t in registry.definitions("mentor")] == ["propose_action"]


def test_a_new_tool_reaches_every_role_but_the_interviewer():
    registry = ToolRegistry([_tool("brand_new"), _tool("record_attempt")])
    assert [t.name for t in registry.definitions("mentor")] == ["brand_new"]
    assert [t.name for t in registry.definitions("interviewer")] == ["record_attempt"]


def test_a_call_to_a_tool_the_role_lacks_is_refused():
    registry = ToolRegistry([_tool(n) for n in NAMES])
    ctx = OwnerContext("owner-1", "session-1")
    run = registry.execute(ctx, "w1", "c1", "save_bookmark", {}, role="interviewer")
    outcome = asyncio.run(run)
    assert outcome["ok"] is False and outcome["error"]["code"] == "unknown_tool"
    ok = asyncio.run(registry.execute(ctx, "w1", "c2", "save_bookmark", {}, role="tutor"))
    assert ok == {"ok": True, "result": {"ran": "save_bookmark"}}
