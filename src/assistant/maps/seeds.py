"""Seed maps: hand-checked learning maps for the subjects he is preparing for.

Each seed is a JSON file in `maps/seeds/`: the subject's topics in teaching order, what each
topic needs first, the words that link records to it (`match`), and the labs that practise it.
A seed is a starting point. Adopting one makes a proposed map in a workspace; nothing is kept
until he accepts it, and he can skip or reorder what doesn't fit.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from assistant.core.contracts import DomainError

SEEDS_DIR = Path(__file__).parent / "seeds"
MIN_NODES = 3
MAX_NODES = 40


def check_graph(nodes: list[dict]) -> list[str]:
    """Problems with a map's nodes: unknown or repeated keys, unknown prerequisites, cycles."""
    problems: list[str] = []
    keys = [n["key"] for n in nodes]
    if len(set(keys)) != len(keys):
        problems.append("two topics share a key")
    known = set(keys)
    for n in nodes:
        for need in n.get("needs", []):
            if need not in known:
                problems.append(f"{n['key']} needs {need}, which is not a topic in the map")
            elif need == n["key"]:
                problems.append(f"{n['key']} needs itself")
    if not problems and topological(nodes) is None:
        problems.append("the prerequisites go round in a circle")
    if not MIN_NODES <= len(nodes) <= MAX_NODES:
        problems.append(f"a map has {MIN_NODES} to {MAX_NODES} topics, not {len(nodes)}")
    return problems


def topological(nodes: list[dict]) -> list[str] | None:
    """Keys in an order where every topic comes after what it needs (stable by position), or
    None when the prerequisites have a cycle."""
    order = {n["key"]: i for i, n in enumerate(nodes)}
    needs = {n["key"]: set(n.get("needs", [])) & set(order) for n in nodes}
    done: list[str] = []
    while needs:
        ready = sorted((k for k, v in needs.items() if not v), key=order.__getitem__)
        if not ready:
            return None
        key = ready[0]
        done.append(key)
        del needs[key]
        for v in needs.values():
            v.discard(key)
    return done


@cache
def seeds() -> dict[str, dict]:
    found = {}
    for path in sorted(SEEDS_DIR.glob("*.json")):
        seed = json.loads(path.read_text(encoding="utf-8"))
        problems = check_graph(seed["nodes"])
        if problems:
            raise ValueError(f"seed {path.name}: {'; '.join(problems)}")
        found[seed["id"]] = seed
    return found


def seed(seed_id: str) -> dict:
    found = seeds().get(seed_id)
    if found is None:
        raise DomainError("not_found", f"There is no starter map called {seed_id}.")
    return found


def catalogue() -> list[dict]:
    return [
        {"id": s["id"], "title": s["title"], "summary": s["summary"], "topics": len(s["nodes"])}
        for s in seeds().values()
    ]
