"""Chat tools for DSA practice.

open_problem and start_practice reach the learning roles, so "let's do LeetCode 485" works
from any study thread. The rest work only inside a DSA practice thread, and the server checks
what the model records: steps move in order, missed key points are ones the answer key has,
hint rungs exist on their ladder, flags come only in interviews, and a judgement quotes the
owner's own words from the thread.
"""

from __future__ import annotations

from assistant.dsa.sessions import (
    ASPECTS,
    CASE_RESULTS,
    FLAGS,
    GOOD_MOVE,
    LADDERS,
    MODES,
    STATEMENT_ACTIONS,
    STEP_KEYS,
    STYLES,
    VERDICTS,
)

DSA_TOOLS = frozenset(
    {"mark_step", "record_hint", "suggest_case", "case_result", "record_check", "raise_flag"}
)


def _text(limit: int) -> dict:
    return {"type": "string", "minLength": 1, "maxLength": limit}


def dsa_tools(services) -> list:
    from assistant.agent.tools import Tool, ToolCall

    dsa = services.dsa

    async def open_problem(call: ToolCall, arguments: dict) -> dict:
        opened = await dsa.problems.open(call.ctx, arguments["ref"])
        if not opened["found"]:
            failure = opened["failure"]
            return {
                "found": False,
                "reason": failure["reason"],
                "message": failure["message"],
                "ways_forward": [w["text"] for w in failure["ways"]],
                "known_title": failure["memory"],
                "note": "Tell the owner in one line, and offer the ways forward in this order.",
            }
        p = opened["problem"]
        return {
            "found": True,
            "problem_id": p["id"],
            "label": p["label"],
            "difficulty": p["difficulty"],
            "origin": p["origin"],
            "statement": p["statement"][:3_000],
            "constraints": p["constraints"],
            "note": "To practise it, start_practice with this problem_id and the mode they want.",
        }

    def start_practice(call: ToolCall, arguments: dict) -> dict:
        session = dsa.sessions.start(
            call.ctx,
            call.workspace_id,
            arguments["problem_id"],
            mode=arguments["mode"],
            style=arguments.get("style", "live"),
            pen_paper=arguments.get("pen_paper", False),
            request_id=call.request_id,
        )
        return {
            "session_id": session["id"],
            "thread_id": session["thread_id"],
            "note": "The practice thread is ready; the owner opens it from the link in the app.",
        }

    def mark_step(call: ToolCall, arguments: dict) -> dict:
        return dsa.sessions.mark_step(
            call.ctx, call.thread_id, arguments["step"], arguments["status"],
            arguments.get("missed", []), arguments.get("note", ""),
        )  # fmt: skip

    def record_hint(call: ToolCall, arguments: dict) -> dict:
        return dsa.sessions.record_hint(
            call.ctx, call.thread_id, arguments["ladder"], arguments["rung"],
            arguments.get("note", ""), statement_action=arguments.get("statement_action"),
        )  # fmt: skip

    def suggest_case(call: ToolCall, arguments: dict) -> dict:
        return dsa.sessions.suggest_case(
            call.ctx, call.thread_id, case_input=arguments["input"],
            code_output=arguments["their_code_gives"], correct_output=arguments["correct_output"],
            why=arguments.get("why", ""),
        )  # fmt: skip

    def case_result(call: ToolCall, arguments: dict) -> dict:
        row = dsa.sessions._thread_session(call.ctx, call.thread_id)
        return dsa.sessions.case_result(
            call.ctx, row, arguments["case_id"], arguments["result"], arguments.get("actual", "")
        )

    def record_check(call: ToolCall, arguments: dict) -> dict:
        return dsa.sessions.record_check(
            call.ctx, call.thread_id, arguments["aspect"], arguments["verdict"],
            arguments["quote"], arguments["note"],
        )  # fmt: skip

    def raise_flag(call: ToolCall, arguments: dict) -> dict:
        return dsa.sessions.raise_flag(
            call.ctx, call.thread_id, arguments["category"], arguments["note"],
            arguments.get("quote", ""),
        )  # fmt: skip

    def schema(properties: dict, required: list[str]) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    rungs = sorted({r for ladder in LADDERS.values() for r in ladder})
    return [
        Tool(
            name="open_problem",
            description=(
                'Open a LeetCode problem by number, link or name ("485", "two sum"):'
                " fetched once and kept. If it can't be fetched, says why and the ways forward"
                " (capture from Chrome, paste, or the assistant's memory once confirmed)."
            ),
            input_schema=schema({"ref": _text(300)}, ["ref"]),
            handler=open_problem,
            summary=lambda a: f"Opened LeetCode {a.get('ref', '')}",
        ),
        Tool(
            name="start_practice",
            description=(
                "Start a practice session on an opened problem, in its own thread: tutor"
                " (step by step) or interview (judged as they go; style live flags mistakes at"
                " once, real waits for the end). pen_paper when they won't use LeetCode."
            ),
            input_schema=schema(
                {
                    "problem_id": _text(64),
                    "mode": {"type": "string", "enum": list(MODES)},
                    "style": {"type": "string", "enum": list(STYLES)},
                    "pen_paper": {"type": "boolean"},
                },
                ["problem_id", "mode"],
            ),
            handler=start_practice,
            effect="write",
            summary=lambda a: f"Started a {a.get('mode', '')} session",
        ),
        Tool(
            name="mark_step",
            description=(
                "Tutor: record the current step as done or skipped (naming missed key point"
                " ids from the answer key), or go back to an earlier step."
            ),
            input_schema=schema(
                {
                    "step": {"type": "string", "enum": list(STEP_KEYS)},
                    "status": {"type": "string", "enum": ["done", "skipped", "back"]},
                    "missed": {"type": "array", "maxItems": 8, "items": _text(4)},
                    "note": {"type": "string", "maxLength": 300},
                },
                ["step", "status"],
            ),
            handler=mark_step,
            effect="write",
            summary=lambda a: f"Step {a.get('step', '').replace('_', ' ')}: {a.get('status', '')}",
        ),
        Tool(
            name="record_hint",
            description=(
                "Record a hint as you give it, with its rung. approach ladder: question, nudge,"
                " pointer, worked_step. break_it ladder (finding a bug in their code):"
                " case_exists, case_kind, case_input, case_where, case_fix. For a statement"
                " scope check or clarification in tutoring, use approach and question with"
                " statement_action and a short note about the requirement."
            ),
            input_schema=schema(
                {
                    "ladder": {"type": "string", "enum": sorted(LADDERS)},
                    "rung": {"type": "string", "enum": rungs},
                    "statement_action": {"type": "string", "enum": list(STATEMENT_ACTIONS)},
                    "note": {"type": "string", "maxLength": 300},
                },
                ["ladder", "rung"],
            ),
            handler=record_hint,
            effect="write",
            summary=lambda a: (
                f"Statement {a['statement_action'].replace('_', ' ')}"
                if a.get("statement_action")
                else f"Hint: {a.get('rung', '').replace('_', ' ')}"
            ),
        ),
        Tool(
            name="suggest_case",
            description=(
                "Record an input you believe their code gets wrong, with what you expect their"
                " code to give and the right output. You don't run code; they check it."
            ),
            input_schema=schema(
                {
                    "input": _text(500),
                    "their_code_gives": _text(300),
                    "correct_output": _text(300),
                    "why": {"type": "string", "maxLength": 300},
                },
                ["input", "their_code_gives", "correct_output"],
            ),
            handler=suggest_case,
            effect="write",
            summary=lambda a: "Suggested a test case",
        ),
        Tool(
            name="case_result",
            description="Record what the owner found when they tried a suggested case.",
            input_schema=schema(
                {
                    "case_id": _text(8),
                    "result": {"type": "string", "enum": list(CASE_RESULTS)},
                    "actual": {"type": "string", "maxLength": 500},
                },
                ["case_id", "result"],
            ),
            handler=case_result,
            effect="write",
            summary=lambda a: f"Case {a.get('case_id', '')}: {a.get('result', '')}",
        ),
        Tool(
            name="record_check",
            description=(
                "Record your judgement of their solution, reasoning or explanation: sound,"
                " shaky or wrong, quoting their own words from this conversation exactly."
            ),
            input_schema=schema(
                {
                    "aspect": {"type": "string", "enum": list(ASPECTS)},
                    "verdict": {"type": "string", "enum": list(VERDICTS)},
                    "quote": _text(500),
                    "note": _text(300),
                },
                ["aspect", "verdict", "quote", "note"],
            ),
            handler=record_check,
            effect="write",
            summary=lambda a: f"Judged {a.get('aspect', '')}",
        ),
        Tool(
            name="raise_flag",
            description=(
                "Interview: flag a process mistake when it happens, or a good move."
                " Categories: " + ", ".join((*FLAGS, GOOD_MOVE)) + "."
            ),
            input_schema=schema(
                {
                    "category": {"type": "string", "enum": [*FLAGS, GOOD_MOVE]},
                    "note": _text(300),
                    "quote": {"type": "string", "maxLength": 500},
                },
                ["category", "note"],
            ),
            handler=raise_flag,
            effect="write",
            summary=lambda a: f"Flag: {a.get('category', '').replace('_', ' ')}",
        ),
    ]
