"""FSRS memory model: how well he is likely to remember an item, and when to ask again.

FSRS (the Free Spaced Repetition Scheduler, the one Anki uses) keeps two numbers per item:
stability, the days until the chance of remembering falls to 90%, and difficulty, from 1 to
10. Each review updates both from the grade and from how long it had been, so a right answer
after a long gap counts for more than one after a short gap. The open benchmark of spaced
repetition algorithms finds FSRS predicts recall better than SM-2 for nearly every user, and
its default parameters work before any training on his own history.

This is FSRS-6 with whole days: one review a day is the unit here, so there are no learning
steps in minutes and no random fuzz. The same history always gives the same schedule.
Nothing is stored: `replay` rebuilds the memory from the review history each time, so items
reviewed under the old 1/3/7/21/60/120 ladder carry their history over unchanged.

Grades: 1 again (wrong), 2 hard (partly right, a hint, or not sure), 3 good, 4 easy (right,
sure of it, no hint).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

# FSRS-6 default parameters (py-fsrs 6.x DEFAULT_PARAMETERS).
W = (
    0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796,
    1.4835, 0.0614, 0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542,
)  # fmt: skip
DECAY = -W[20]
FACTOR = 0.9 ** (1 / DECAY) - 1
RETENTION = 0.9
STABILITY_MIN = 0.001
AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4


@dataclass(frozen=True)
class Memory:
    stability: float
    difficulty: float
    last: date

    def retrievability(self, on: date) -> float:
        """The chance of remembering it on that day, from 0 to 1."""
        return chance(self.stability, max(0, (on - self.last).days))


def chance(stability: float, days: float) -> float:
    return (1 + FACTOR * days / stability) ** DECAY


def grade(result: str, hints: int = 0, confidence: str = "ok") -> int:
    """How a recall answer went, as an FSRS grade."""
    if result == "wrong":
        return AGAIN
    if result == "partly" or hints or confidence == "low":
        return HARD
    return EASY if confidence == "high" else GOOD


def _clamp_d(d: float) -> float:
    return min(max(d, 1.0), 10.0)


def _initial_difficulty(g: int) -> float:
    return W[4] - math.exp(W[5] * (g - 1)) + 1


def first(g: int, on: date) -> Memory:
    return Memory(max(W[g - 1], STABILITY_MIN), _clamp_d(_initial_difficulty(g)), on)


def review(memory: Memory, g: int, on: date) -> Memory:
    """The memory after a review graded `g` on day `on`."""
    days = max(0, (on - memory.last).days)
    s, d = memory.stability, memory.difficulty
    if days < 1:
        # Again on the same day: short-term stability.
        up = math.exp(W[17] * (g - 3 + W[18])) * s ** -W[19]
        if g >= HARD:
            up = max(up, 1.0)
        stability = s * up
    else:
        r = chance(s, days)
        if g == AGAIN:
            long_term = W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * math.exp((1 - r) * W[14])
            stability = min(long_term, s / math.exp(W[17] * W[18]))
        else:
            hard = W[15] if g == HARD else 1
            easy = W[16] if g == EASY else 1
            stability = s * (
                1
                + math.exp(W[8]) * (11 - d) * s ** -W[9] * (math.exp((1 - r) * W[10]) - 1)
                * hard * easy
            )  # fmt: skip
    damped = d + (10.0 - d) * -(W[6] * (g - 3)) / 9.0
    difficulty = _clamp_d(W[7] * _initial_difficulty(EASY) + (1 - W[7]) * damped)
    return Memory(max(stability, STABILITY_MIN), difficulty, on)


def interval(memory: Memory, maximum: int, retention: float = RETENTION) -> int:
    """Whole days until the chance of remembering falls to `retention`."""
    days = round(memory.stability / FACTOR * (retention ** (1 / DECAY) - 1))
    return max(1, min(maximum, days))


def replay(reviews: Iterable[tuple[date, int]]) -> Memory | None:
    """The memory after a history of (day, grade) reviews, oldest first."""
    memory = None
    for on, g in reviews:
        memory = first(g, on) if memory is None else review(memory, g, on)
    return memory


def percent(value: float) -> int:
    """A chance as a whole percentage, rounded to the nearest 5 and kept between 5 and 95, so
    an estimate never reads as certain."""
    return min(95, max(5, int(round(value * 20) * 5)))
