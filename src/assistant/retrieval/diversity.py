"""Picking chunks that add something: near-duplicates out, and varied picks (MMR).

A search for a topic often returns the same paragraph several times: the article saved twice,
a syndicated copy, or one source restating itself section after section. Shown to a model,
six paraphrases of one idea crowd out the five other ideas it needed.

Similarity here is the overlap of five-word shingles (Jaccard), which is exact, cheap and
needs no model. Two chunks sharing 80% of their shingles are the same text. Maximal
marginal relevance then picks, in turn, the chunk that is most relevant and least like the
ones already picked, and when several sources match, no one source takes more than its share.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Callable, Sequence
from math import ceil

SHINGLE_WORDS = 5
DUPLICATE = 0.8  # this much overlap means the same text
# How much relevance counts against novelty when picking (1.0 would be plain ranking).
RELEVANCE_WEIGHT = 0.7
_WORD = re.compile(r"\w+", re.UNICODE)


def shingles(text: str) -> frozenset[int]:
    """Stable hashes of every run of five words, so the sets compare across processes."""
    words = _WORD.findall(text.lower())
    if len(words) < SHINGLE_WORDS:
        return frozenset({zlib.crc32(" ".join(words).encode())}) if words else frozenset()
    return frozenset(
        zlib.crc32(" ".join(words[i : i + SHINGLE_WORDS]).encode())
        for i in range(len(words) - SHINGLE_WORDS + 1)
    )


def jaccard(a: frozenset[int], b: frozenset[int]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def containment(a: frozenset[int], b: frozenset[int]) -> float:
    """How much of `a` is inside `b`: a short excerpt of a longer text scores near 1."""
    return len(a & b) / len(a) if a else 0.0


def pick[T](
    items: Sequence[T],
    k: int,
    *,
    text: Callable[[T], str],
    source: Callable[[T], str],
    taken: Sequence[T] = (),
) -> list[T]:
    """Up to `k` of `items` (given best first), varied: near-duplicates of anything taken are
    skipped, each pick balances relevance against likeness to earlier picks, and when the
    items come from several sources no source gets more than half the picks unless nothing
    else is left."""
    if k <= 0 or not items:
        return []
    sets = [shingles(text(item)) for item in items]
    held = [shingles(text(item)) for item in taken]
    sources = {source(item) for item in items}
    share = max(2, ceil(k / 2)) if len(sources) > 1 else k
    counts: dict[str, int] = {}
    for item in taken:
        counts[source(item)] = counts.get(source(item), 0) + 1
    chosen: list[int] = []
    remaining = list(range(len(items)))
    n = len(items)
    while remaining and len(chosen) < k:
        best, best_score = None, None
        for strict in (True, False):
            for i in remaining:
                if strict and counts.get(source(items[i]), 0) >= share:
                    continue
                likeness = max((jaccard(sets[i], other) for other in held), default=0.0)
                relevance = 1.0 - i / n
                score = RELEVANCE_WEIGHT * relevance - (1 - RELEVANCE_WEIGHT) * likeness
                if best_score is None or score > best_score:
                    best, best_score = i, score
            if best is not None:
                break
        remaining.remove(best)
        if max((jaccard(sets[best], other) for other in held), default=0.0) >= DUPLICATE:
            continue
        chosen.append(best)
        held.append(sets[best])
        counts[source(items[best])] = counts.get(source(items[best]), 0) + 1
    return [items[i] for i in chosen]


def without_duplicates[T](items: Sequence[T], *, text: Callable[[T], str]) -> list[T]:
    """Items in their order, minus any that repeat an earlier one's text."""
    kept: list[T] = []
    held: list[frozenset[int]] = []
    for item in items:
        mine = shingles(text(item))
        if any(jaccard(mine, other) >= DUPLICATE for other in held):
            continue
        kept.append(item)
        held.append(mine)
    return kept
