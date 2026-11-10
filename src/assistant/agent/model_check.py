"""Model check (foundations step 0.4): measure each configured model instead of guessing.

    python -m assistant models check [--model NAME ...] [--max-context TOKENS] [--allow-paid]

For each model it asks, in order:

    context   Does the model still use the start of a long prompt? A secret code is placed at
              the very start of a prompt of growing length and the model is asked for it. The
              largest size it answers correctly is the usable context. A local model whose
              window is too small (Ollama's old ~2,000-token default) fails the first size.
    json      Does it return a valid object that matches a schema?
    tools     Does it call a tool, with valid arguments, when asked to look something up?
    speed     Time to the first word and words per second on a short answer.

The results are saved to `model-profiles.json` in the data folder, so a router can choose
from measurements: a model that fails the tool test is never given tools. Paid models are
only checked with --allow-paid, and only up to 4,000 tokens of context, since each size is a
paid call.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from assistant.agent.contracts import (
    ModelMessage,
    ModelPort,
    ModelRequest,
    SystemBlock,
    ToolDefinition,
)

CODE = "tangerine-4471"
CONTEXT_SIZES = (1_500, 4_000, 8_000)
PAID_MAX_CONTEXT = 4_000
CHARS_PER_TOKEN = 3
PROFILES_FILE = "model-profiles.json"

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}, "count": {"type": "integer"}},
    "required": ["answer", "count"],
}
LOOKUP = ToolDefinition(
    "lookup",
    "Look up a term in the owner's notes. Always use this to answer questions about a term.",
    {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "the term to look up"}},
        "required": ["query"],
    },
)
_ADJECTIVES = ("old", "grey", "tidy", "late", "small", "quiet", "bright", "plain", "dry", "slow")
_NOUNS = ("ledger", "folder", "report", "ticket", "draft", "memo", "invoice", "roster", "chart")


def filler(chars: int) -> str:
    """Distinct, dull sentences: text a model cannot compress or skim."""
    out, i = [], 0
    while sum(len(s) + 1 for s in out) < chars:
        out.append(
            f"Note {i}: the {_ADJECTIVES[i % 10]} {_NOUNS[i % 9]} was filed under section"
            f" {i * 7 % 97}."
        )
        i += 1
    return " ".join(out)


def request(
    text: str,
    *,
    system: str = "You are a careful assistant. Follow the instructions exactly.",
    max_tokens: int = 60,
    **kwargs,
) -> ModelRequest:
    return ModelRequest(
        system=[SystemBlock(system, "stable")],
        messages=[ModelMessage.text("user", text)],
        max_output_tokens=max_tokens,
        **kwargs,
    )


async def ask(model: ModelPort, req: ModelRequest) -> dict:
    out: dict = {"text": "", "tool_calls": [], "failure": None, "usage": None}
    started = time.monotonic()
    first = None
    async for event in model.stream(req):
        if event.type == "text_delta":
            if first is None:
                first = time.monotonic() - started
            out["text"] += event.payload.get("text", "")
        elif event.type == "tool_call":
            out["tool_calls"].append(event.payload)
        elif event.type == "usage":
            out["usage"] = event.payload
        elif event.type == "failed":
            out["failure"] = event.payload
    out["first_token_s"] = first
    out["total_s"] = time.monotonic() - started
    return out


def input_tokens(result: dict) -> int | None:
    parts = (result.get("usage") or {}).get("parts") or []
    return parts[-1].get("input_tokens") if parts else None


async def check_context(model: ModelPort, sizes: tuple[int, ...]) -> dict:
    tried = []
    best = 0
    for size in sizes:
        prompt = (
            f"The secret code is {CODE}. Remember it.\n\n"
            f"{filler(size * CHARS_PER_TOKEN)}\n\n"
            "What was the secret code at the start? Reply with only the code."
        )
        result = await ask(model, request(prompt, max_tokens=30))
        passed = CODE in result["text"].lower() and not result["failure"]
        tried.append(
            {
                "tokens": size,
                "passed": passed,
                "input_tokens": input_tokens(result),
                "seconds": round(result["total_s"], 1),
                "failure": (result["failure"] or {}).get("code"),
            }
        )
        if not passed:
            break
        best = size
    return {"usable_tokens": best, "tried": tried}


async def check_json(model: ModelPort) -> dict:
    result = await ask(
        model,
        request(
            "Give a one-word answer to: what colour is the sky on a clear day? Set count to the"
            " number of letters in your answer.",
            max_tokens=100,
            output_schema=SCHEMA,
        ),
    )
    if result["failure"]:
        return {"ok": False, "note": result["failure"].get("code", "failed")}
    try:
        data = json.loads(result["text"])
    except ValueError:
        return {"ok": False, "note": "not valid JSON"}
    ok = isinstance(data, dict) and isinstance(data.get("answer"), str)
    ok = ok and isinstance(data.get("count"), int) and not isinstance(data.get("count"), bool)
    return {"ok": ok, "note": "" if ok else "JSON did not match the schema"}


async def check_tools(model: ModelPort) -> dict:
    if not model.capabilities.native_tools:
        return {"ok": False, "note": "the model does not take tools"}
    result = await ask(
        model,
        request("What does the term 'mutex' mean in my notes?", max_tokens=100, tools=[LOOKUP]),
    )
    if result["failure"]:
        return {"ok": False, "note": result["failure"].get("code", "failed")}
    calls = result["tool_calls"]
    if not calls:
        return {"ok": False, "note": "answered without calling the tool"}
    call = calls[0]
    query = (call.get("arguments") or {}).get("query")
    ok = call.get("name") == "lookup" and isinstance(query, str) and bool(query.strip())
    return {"ok": ok, "note": "" if ok else f"bad call: {call.get('name')} {call.get('arguments')}"}


async def check_speed(model: ModelPort) -> dict:
    result = await ask(
        model,
        request("Explain in about 80 words what a hash map is.", max_tokens=160),
    )
    if result["failure"] or not result["text"]:
        return {"first_token_s": None, "words_per_second": None}
    first = result["first_token_s"] or 0.0
    generating = max(result["total_s"] - first, 0.001)
    words = len(result["text"].split())
    return {
        "first_token_s": round(first, 1),
        "words_per_second": round(words / generating, 1),
    }


async def check_model(model: ModelPort, *, sizes: tuple[int, ...] = CONTEXT_SIZES) -> dict:
    profile: dict = {"checked_at": datetime.now().astimezone().isoformat(timespec="seconds")}
    profile["context"] = await check_context(model, sizes)
    profile["json"] = await check_json(model)
    profile["tools"] = await check_tools(model)
    profile["speed"] = await check_speed(model)
    return profile


def load_profiles(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / PROFILES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_profile(data_dir: Path, name: str, profile: dict) -> None:
    profiles = load_profiles(data_dir)
    profiles[name] = profile
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / PROFILES_FILE).write_text(
        json.dumps(profiles, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def summary(name: str, profile: dict) -> str:
    context = profile["context"]
    tried = context["tried"]
    context_line = (
        f"uses {context['usable_tokens']:,} tokens of context"
        if context["usable_tokens"]
        else "lost the start of even a short prompt"
    )
    if tried and not tried[-1]["passed"]:
        context_line += f" (failed at {tried[-1]['tokens']:,})"
    speed = profile["speed"]
    pace = (
        f"first word {speed['first_token_s']} s, {speed['words_per_second']} words/s"
        if speed["first_token_s"] is not None
        else "no speed reading"
    )

    def mark(item: dict) -> str:
        return "yes" if item["ok"] else f"NO ({item['note']})"

    return (
        f"{name}\n"
        f"  context  {context_line}\n"
        f"  json     {mark(profile['json'])}\n"
        f"  tools    {mark(profile['tools'])}\n"
        f"  speed    {pace}"
    )


def chosen_names(settings, names: list[str] | None) -> list[str]:
    if names:
        return names
    seen: list[str] = []
    for name in (
        settings.primary_model,
        settings.background_model,
        settings.light_model,
        settings.fallback_model,
        *settings.policy_models.values(),
    ):
        if name and name not in seen:
            seen.append(name)
    return seen


async def run(
    settings,
    names: list[str] | None = None,
    *,
    allow_paid: bool = False,
    max_context: int = CONTEXT_SIZES[-1],
    say=print,
) -> dict:
    """Check the named models (default: those the settings use) and save their profiles."""
    from assistant.agent.catalog import Catalog
    from assistant.agent.providers import Ports

    catalog = Catalog.from_settings(settings)
    ports = Ports(catalog)
    wanted = chosen_names(settings, names)
    if not wanted:
        say("No models are configured: set ASSISTANT_PRIMARY_MODEL or name one with --model.")
        return {}
    profiles: dict = {}
    for name in wanted:
        try:
            entry = catalog.resolve(name)
        except ValueError as exc:
            say(f"{name}: {exc}")
            continue
        if reason := catalog.unavailable(entry):
            say(f"{entry.label}: skipped. {reason}")
            continue
        paid = not entry.free
        if paid and not allow_paid:
            say(f"{entry.label}: skipped, it is a paid model (add --allow-paid to check it).")
            continue
        top = PAID_MAX_CONTEXT if paid else max_context
        sizes = tuple(s for s in (*CONTEXT_SIZES, max_context) if s <= top)
        sizes = tuple(sorted(set(sizes))) or (CONTEXT_SIZES[0],)
        say(f"Checking {entry.label} ...")
        profile = await check_model(ports.get(entry, "conversation"), sizes=sizes)
        profiles[entry.usage_name] = profile
        save_profile(settings.data_dir, entry.usage_name, profile)
        say(summary(entry.usage_name, profile))
    if profiles:
        say(f"Saved to {settings.data_dir / PROFILES_FILE}")
    return profiles
