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
MAX_NODES = 60  # one proposal: a whole map, or the first levels of a nested one
MAX_CHILDREN = 12
MAX_DEPTH = 6
MAX_TOTAL = 300  # a map after every breakdown


def ancestors(key: str, parent: dict[str, str | None]) -> list[str]:
    """The keys above a topic, nearest first (stops at a loop; check_graph reports it)."""
    out: list[str] = []
    up = parent.get(key)
    while up is not None and up not in out and up != key:
        out.append(up)
        up = parent.get(up)
    return out


def check_graph(nodes: list[dict], most: int = MAX_NODES) -> list[str]:
    """Problems with a map's nodes: unknown or repeated keys, unknown parents or prerequisites,
    a topic under itself, too many children or levels, a topic needing what it sits under,
    and cycles. A topic's parent is the key in its `parent` (None or "" at the top)."""
    problems: list[str] = []
    keys = [n["key"] for n in nodes]
    if len(set(keys)) != len(keys):
        problems.append("two topics share a key")
    known = set(keys)
    parent = {n["key"]: (n.get("parent") or None) for n in nodes}
    children: dict[str, int] = {}
    for n in nodes:
        up = parent[n["key"]]
        if up is None:
            continue
        if up not in known:
            problems.append(f"{n['key']} sits under {up}, which is not a topic in the map")
        elif up == n["key"]:
            problems.append(f"{n['key']} sits under itself")
        else:
            children[up] = children.get(up, 0) + 1
    for key in keys:
        chain = ancestors(key, parent)
        if chain and parent.get(chain[-1]) is not None and parent[chain[-1]] in known:
            problems.append(f"{key} sits under a topic that sits under it")
            break
        if len(chain) >= MAX_DEPTH:
            problems.append(f"{key} is more than {MAX_DEPTH} levels deep")
            break
    for key, count in children.items():
        if count > MAX_CHILDREN:
            problems.append(f"{key} has {count} topics under it, more than {MAX_CHILDREN}")
    for n in nodes:
        above = set(ancestors(n["key"], parent))
        for need in n.get("needs", []):
            if need not in known:
                problems.append(f"{n['key']} needs {need}, which is not a topic in the map")
            elif need == n["key"]:
                problems.append(f"{n['key']} needs itself")
            elif need in above:
                problems.append(f"{n['key']} needs {need}, which it sits under")
    if not problems and topological(nodes) is None:
        problems.append("the prerequisites go round in a circle")
    if not MIN_NODES <= len(nodes) <= most:
        problems.append(f"a map has {MIN_NODES} to {most} topics, not {len(nodes)}")
    return problems


def topological(nodes: list[dict]) -> list[str] | None:
    """Keys in an order where every topic comes after what it needs and after the topic it
    sits under (stable by position), or None when the prerequisites have a cycle."""
    order = {n["key"]: i for i, n in enumerate(nodes)}
    needs = {
        n["key"]: (set(n.get("needs", [])) | ({n["parent"]} if n.get("parent") else set()))
        & set(order)
        for n in nodes
    }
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


def tree_order(nodes: list[dict]) -> list[str]:
    """Keys the way the map reads: each topic, then the topics under it, siblings in teaching
    order (the nodes' order, which `topological` fixed)."""
    keys = [n["key"] for n in nodes]
    known = set(keys)
    under: dict[str | None, list[str]] = {}
    for n in nodes:
        up = n.get("parent") or None
        under.setdefault(up if up in known else None, []).append(n["key"])
    out: list[str] = []

    def walk(key: str | None) -> None:
        for child in under.get(key, []):
            if child not in out:
                out.append(child)
                walk(child)

    walk(None)
    return out + [k for k in keys if k not in out]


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
