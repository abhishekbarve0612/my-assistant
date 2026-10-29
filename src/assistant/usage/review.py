"""Trace review (whole-app plan, phase 0): the last chat turns laid out for him to read.

Enterprise agent teams improve a loop by reading real traces, not by adding features: what
was asked, which tools ran, how long it took, what came back. `python -m assistant
trace-review` writes the most recent turns to a Markdown file with fixed-rule flags (a failed
turn or tool, a slow or long-winded reply, many rounds, a model fallback, a cut-off answer)
and a line per turn to mark: good, wrong tool, missed his material, too long, wrong tone. The
file stays on the Mac; nothing is sent anywhere.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

SLOW_SECONDS = 20
LONG_REPLY = 2_500
MANY_ROUNDS = 4
QUOTE = 300
MARKS = "good / wrong tool / missed my material / too long / wrong tone / other: ..."


def recent_turns(conn: sqlite3.Connection, owner_id: str, limit: int, since: str) -> list[dict]:
    rows = conn.execute(
        "SELECT t.id, t.role, t.state, t.created_at, t.finished_at, t.error_json, th.title,"
        " w.title AS workspace, u.text AS asked, a.text AS answer FROM turns t"
        " JOIN threads th ON th.id = t.thread_id JOIN workspaces w ON w.id = t.workspace_id"
        " JOIN messages u ON u.id = t.user_message_id"
        " LEFT JOIN messages a ON a.id = t.assistant_message_id"
        " WHERE t.owner_id = ? AND t.created_at >= ? AND t.state != 'running'"
        " ORDER BY t.created_at DESC LIMIT ?",
        (owner_id, since, limit),
    ).fetchall()
    out = []
    for r in rows:
        tools: dict[str, dict] = {}
        limited = None
        for e in conn.execute(
            "SELECT type, payload_json FROM turn_events WHERE turn_id = ? ORDER BY seq", (r["id"],)
        ):
            payload = json.loads(e["payload_json"])
            if e["type"] == "tool_activity":
                tools[payload.get("call_id") or payload["name"]] = payload
            elif e["type"] == "completed":
                limited = payload.get("limited_by")
        calls = conn.execute(
            "SELECT model, round, input_tokens, output_tokens, cache_read_tokens, duration_ms,"
            " outcome FROM model_calls WHERE turn_id = ? ORDER BY started_at",
            (r["id"],),
        ).fetchall()
        seconds = None
        if r["finished_at"]:
            started = datetime.fromisoformat(r["created_at"])
            seconds = (datetime.fromisoformat(r["finished_at"]) - started).total_seconds()
        out.append(
            {
                "id": r["id"],
                "at": r["created_at"],
                "role": r["role"],
                "state": r["state"],
                "thread": r["title"],
                "workspace": r["workspace"],
                "asked": r["asked"] or "",
                "answer": r["answer"] or "",
                "error": json.loads(r["error_json"]) if r["error_json"] else None,
                "tools": list(tools.values()),
                "limited_by": limited,
                "models": sorted({c["model"] for c in calls}),
                "rounds": len(calls),
                "input_tokens": sum(c["input_tokens"] or 0 for c in calls),
                "output_tokens": sum(c["output_tokens"] or 0 for c in calls),
                "cached_tokens": sum(c["cache_read_tokens"] or 0 for c in calls),
                "seconds": seconds,
            }
        )
    return out


def flags(turn: dict) -> list[str]:
    found = []
    if turn["state"] != "completed":
        found.append(f"turn {turn['state']}")
    failed = [t["name"] for t in turn["tools"] if t.get("state") == "failed"]
    if failed:
        found.append("tool failed: " + ", ".join(failed))
    if any(t["name"] == "model_fallback" for t in turn["tools"]):
        found.append("fell back to another model")
    if turn["limited_by"]:
        found.append(f"cut off by {turn['limited_by']}")
    if turn["seconds"] is not None and turn["seconds"] > SLOW_SECONDS:
        found.append(f"slow ({turn['seconds']:.0f}s)")
    if turn["rounds"] >= MANY_ROUNDS:
        found.append(f"{turn['rounds']} model rounds")
    if len(turn["answer"]) > LONG_REPLY:
        found.append(f"long reply ({len(turn['answer'])} characters)")
    return found


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= QUOTE else text[:QUOTE] + "…"


def render(turns: list[dict], days: int) -> str:
    flagged = sum(1 for t in turns if flags(t))
    lines = [
        "# Trace review",
        "",
        f"The last {len(turns)} chat turn{'' if len(turns) == 1 else 's'} from the past"
        f" {days} days, newest first; {flagged} {'has' if flagged == 1 else 'have'} a flag."
        " Read each one and mark it on its Mark line"
        f" ({MARKS}). Twenty marked turns are enough to see what to fix first.",
        "",
    ]
    if not turns:
        lines.append("No chat turns yet. Use the app for a few days, then run this again.")
    for n, t in enumerate(turns, 1):
        tools = ", ".join(
            f"{x['name']}{' (failed)' if x.get('state') == 'failed' else ''}"
            for x in t["tools"]
            if x["name"] != "model_fallback"
        )
        took = f"{t['seconds']:.1f}s" if t["seconds"] is not None else "unfinished"
        lines += [
            f"## {n}. {t['workspace']} / {t['thread']} ({t['role']})",
            "",
            f"- When: {t['at'][:16].replace('T', ' ')} UTC; took {took}; {t['rounds']} model"
            f" round(s) on {', '.join(t['models']) or 'no model'}; tokens in {t['input_tokens']}"
            f" (cached {t['cached_tokens']}), out {t['output_tokens']}",
            f"- Tools: {tools or 'none'}",
        ]
        found = flags(t)
        if found:
            lines.append(f"- Flags: {'; '.join(found)}")
        if t["error"]:
            lines.append(f"- Error: {t['error'].get('message', t['error'])}")
        lines += [
            f"- He asked: {_quote(t['asked'])}",
            f"- It answered: {_quote(t['answer']) or '(nothing)'}",
            "- Mark: ",
            "",
        ]
    return "\n".join(lines) + "\n"


def review(conn: sqlite3.Connection, owner_id: str, now: datetime, limit: int = 20,
           days: int = 14) -> str:  # fmt: skip
    since = (now - timedelta(days=days)).isoformat()
    return render(recent_turns(conn, owner_id, limit, since), days)
