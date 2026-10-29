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


def test_study_roles_see_groups_whose_actions_run_the_tools():
    """Whole-app plan R7: a study thread sees a handful of groups, each with an action."""
    from assistant.agent.tools import group_tools

    def tool(name, props, required=(), effect="read"):
        schema = {"type": "object", "properties": props, "required": list(required),
                  "additionalProperties": False}  # fmt: skip
        return Tool(name, f"{name} tool", schema, lambda call, args: {"ran": name, **args},
                    effect=effect, summary=lambda a: f"Ran {name}")  # fmt: skip

    members = [
        tool("quiz_me", {"limit": {"type": "integer", "minimum": 1, "maximum": 10}}),
        tool("record_attempt", {"prompt": {"type": "string", "maxLength": 50},
                                "answer": {"type": "string"}}, ["prompt", "answer"], "write"),
    ]  # fmt: skip
    registry = ToolRegistry(members + group_tools(members))
    assert [t.name for t in registry.definitions("study")] == ["practice"]
    assert [t.name for t in registry.definitions("mentor")] == []
    practice = registry.get("practice")
    assert practice.input_schema["properties"]["action"]["enum"] == ["quiz_me", "record_attempt"]
    assert "record_attempt(prompt, answer)" in practice.description
    assert practice.effect == "write"
    assert registry.read_only("practice", {"action": "quiz_me"})
    assert not registry.read_only("practice", {"action": "record_attempt"})
    assert registry.describe("practice", {"action": "quiz_me"}) == "Ran quiz_me"

    def run(name, arguments):
        ctx = OwnerContext(owner_id="o", auth_session_id="s")
        return asyncio.run(registry.execute(ctx, "w1", "c1", name, arguments, role="study"))

    assert run("practice", {"action": "quiz_me", "limit": 3}) == {
        "ok": True, "result": {"ran": "quiz_me", "limit": 3}
    }  # fmt: skip
    wrong = run("practice", {"action": "quiz_me", "answer": "x"})
    assert (
        wrong["error"]["code"] == "invalid_arguments"
        and "quiz_me(limit?)" in wrong["error"]["message"]
    )
    missing = run("practice", {"action": "record_attempt", "prompt": "Q"})
    assert missing["error"]["code"] == "invalid_arguments"
    assert run("quiz_me", {})["ok"]  # an older turn's call by the tool's own name still runs
