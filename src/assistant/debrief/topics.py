"""One topic name per feedback record, so the same subject counts once across modes.

A source's own topic is used when it has one (a misconception's topic, an interview
question's topic or kind, a DSA problem's pattern or first tag); otherwise the workspace
title. When an active learning map has a topic the record names (debrief/evidence.py,
whole-app plan R3), the map's topic is used instead, so every mode counts the same subject
under one name. Names are compared by a key: lowercase, separators as spaces, and a small
fixed list of aliases for records no map covers. There is no model in this step.
"""

from __future__ import annotations

import re

KIND_TOPICS = {
    "dsa": "DSA",
    "java_spring": "Java and Spring",
    "lld": "Low-level design",
    "hld": "System design",
    "hr": "HR answers",
    "screening": "Screening answers",
}
# Different spellings of one topic, by key.
ALIASES = {
    "two pointer": "two pointers",
    "2 pointers": "two pointers",
    "sliding windows": "sliding window",
    "dp": "dynamic programming",
    "hash map": "hashmap",
    "hash table": "hashmap",
    "hashing": "hashmap",
    "bfs": "breadth first search",
    "dfs": "depth first search",
    "binary search on the answer": "binary search",
    "heap": "heaps",
    "priority queue": "heaps",
    "linked lists": "linked list",
    "arrays": "array",
    "strings": "string",
    "trees": "tree",
    "graphs": "graph",
    "system design": "hld",
}


def key(name: str) -> str:
    text = re.sub(r"[\s_\-/]+", " ", name.strip().lower())
    text = re.sub(r"[^a-z0-9 +#]", "", text).strip()
    return ALIASES.get(text, text)


def pick(*names: str | None) -> str:
    """The first non-empty name, as given (the key is for comparing, not for showing)."""
    for name in names:
        if name and name.strip():
            return name.strip()[:100]
    return "General"
