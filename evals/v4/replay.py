"""The replay set (V4 task H1): `python -m evals.v4.replay [--json out.json]`.

Measures, without calling any model, what the app sends:

- **Per role or policy**: the bytes of each part of the first request of every eval case a
  live run would send (system layers, tools, messages), and an estimate in tokens.
- **A long thread**: 60 turns of a tutor conversation, recording each request. For each turn
  after the first it works out how much of the request a provider could read from the
  cache: the previous request's prefix is reusable only when the new request starts with
  it byte for byte, up to one of its cache breakpoints (the end of the slow system layer,
  and the end of the last message).

The numbers are the baseline that each V4 tuning change is compared against. Token figures
are estimates at about four bytes a token.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from evals.v1.run import checks_a_scripted_failure, load_cases, run_policy_case, run_turn_case

BYTES_PER_TOKEN = 4
LONG_THREAD_TURNS = 60


def _bytes(value) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode())


def parts(request) -> dict:
    layers = {"stable": 0, "slow": 0, "volatile": 0}
    for block in request.system:
        layers[block.layer] += len(block.text.encode())
    tools = [[t.name, t.description, t.input_schema] for t in request.tools]
    return {
        **{f"{k}_bytes": v for k, v in layers.items()},
        "tools_bytes": _bytes(tools) if tools else 0,
        "tool_count": len(request.tools),
        "messages_bytes": sum(_bytes(m.content) for m in request.messages),
    }


def total(p: dict) -> int:
    return sum(v for k, v in p.items() if k.endswith("_bytes"))


async def case_requests() -> list[tuple[str, str, object]]:
    found = []
    for case in load_cases():
        if checks_a_scripted_failure(case):
            continue
        captured: list = []
        demo = {**case, "script": case.get("script", "")}
        if "policy" in case:
            await run_policy_case(demo, capture=captured)
            kind = case["policy"]
        else:
            await run_turn_case(demo, capture=captured)
            kind = f"turn:{case['role']}"
        if captured:
            found.append((case["name"], kind, captured[0]))
    return found


def by_kind(requests) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for _, kind, request in requests:
        groups[kind].append(parts(request))
    rows = []
    for kind, items in sorted(groups.items()):
        mean = {k: round(sum(i[k] for i in items) / len(items)) for k in items[0]}
        cached = mean["stable_bytes"] + mean["slow_bytes"] + mean["tools_bytes"]
        rows.append(
            {
                "kind": kind,
                "cases": len(items),
                **mean,
                "tokens": total(mean) // BYTES_PER_TOKEN,
                # Compare with the model's minimum cacheable prefix (512 tokens on current
                # Claude models, up to 4,096 on some older ones): below it, nothing is cached.
                "cached_prefix_tokens": cached // BYTES_PER_TOKEN,
            }
        )
    return rows


def _prefix(request, upto_messages: int | None, layers=("stable", "slow")) -> bytes:
    """The serialised request up to a breakpoint: tools, the cached system layers named and,
    when `upto_messages` is given, that many messages."""
    tools = [[t.name, t.description, t.input_schema] for t in request.tools]
    system = [b.text for b in request.ordered_system() if b.layer in layers]
    messages = [m.content for m in request.messages[: upto_messages or 0]]
    return json.dumps([tools, system, messages], ensure_ascii=False).encode()


def cache_reuse(previous, current) -> tuple[int, bool]:
    """Bytes of `current` a provider could read from what `previous` wrote to the cache, and
    whether that included the conversation history. Breakpoints, as the adapter places them:
    the last message, the end of the slow layer, the end of the stable layer."""
    whole = _prefix(previous, len(previous.messages))
    if _prefix(current, len(previous.messages)) == whole and len(current.messages) > len(
        previous.messages
    ):
        return len(whole), True
    for layers in (("stable", "slow"), ("stable",)):
        head = _prefix(previous, None, layers)
        if _prefix(current, None, layers) == head:
            return len(head), False
    return 0, False


async def long_thread(turns: int = LONG_THREAD_TURNS) -> dict:
    from assistant.agent.providers.demo import DemoModel
    from assistant.app import create_app
    from assistant.config import Settings

    with tempfile.TemporaryDirectory() as data_dir:
        app = create_app(Settings(data_dir=Path(data_dir)))
        services = app.state.services
        ctx = services.identity.local_context()
        workspace = services.workspaces.create(ctx, "Replay", "replay-ws")["id"]
        thread = services.workspaces.create_thread(ctx, workspace, "Locks", "tutor", "t")["id"]
        model = DemoModel()
        services.conversations.models = {"conversation": model, "background": model}
        for i in range(turns):
            started = services.conversations.start(
                ctx, thread, f"Question {i}: how does lock {i} behave under contention?", f"r{i}"
            )
            task = services.conversations._tasks.get(started["turn_id"])
            if task is not None:
                await task
        await services.conversations.aclose()
    requests = model.requests
    rows = []
    for i in range(1, len(requests)):
        size = len(_prefix(requests[i], len(requests[i].messages)))
        reused, history = cache_reuse(requests[i - 1], requests[i])
        rows.append({"turn": i + 1, "bytes": size, "reused": reused, "history": history})
    late = [r for r in rows if r["turn"] > 25]
    return {
        "turns": turns,
        "last_request_tokens": rows[-1]["bytes"] // BYTES_PER_TOKEN,
        "reuse_share_all": round(sum(r["reused"] for r in rows) / sum(r["bytes"] for r in rows), 3),
        "reuse_share_after_turn_25": round(
            sum(r["reused"] for r in late) / sum(r["bytes"] for r in late), 3
        ),
        "turns_missing_history_cache": sum(1 for r in rows if not r["history"]),
    }


async def measure() -> dict:
    requests = await case_requests()
    return {"by_kind": by_kind(requests), "long_thread": await long_thread()}


def render(report: dict) -> str:
    lines = [
        "| Role or policy | Cases | Stable | Slow | Volatile | Tools (count) | Messages"
        " | ~Tokens | ~Cached prefix |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in report["by_kind"]:
        lines.append(
            f"| {r['kind']} | {r['cases']} | {r['stable_bytes']} | {r['slow_bytes']} |"
            f" {r['volatile_bytes']} | {r['tools_bytes']} ({r['tool_count']}) |"
            f" {r['messages_bytes']} | {r['tokens']} | {r['cached_prefix_tokens']} |"
        )
    t = report["long_thread"]
    lines += [
        "",
        f"Long thread ({t['turns']} turns): last request ~{t['last_request_tokens']} tokens;"
        f" cacheable share reused {t['reuse_share_all']:.0%} overall,"
        f" {t['reuse_share_after_turn_25']:.0%} after turn 25;"
        f" {t['turns_missing_history_cache']} turns could not reuse the history.",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.v4.replay")
    parser.add_argument("--json", type=Path, help="also write the measurements here")
    args = parser.parse_args(argv)
    report = asyncio.run(measure())
    print(render(report))
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
