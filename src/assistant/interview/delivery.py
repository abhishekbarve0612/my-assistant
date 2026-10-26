"""Delivery notes for spoken interviews (scope review item 20): pace, filler words and
answer length, counted from live voice turns. No model, so demo mode has them too.

Each spoken turn keeps how long it was said for (turns.spoken_seconds, migration 1140) and
its transcript. Whisper leaves out many "um"s and "uh"s, so filler counts are a floor; the
words it keeps ("basically", "you know", "like,") are counted as heard.
"""

from __future__ import annotations

import re
from collections import Counter

# Words a minute: below SLOW sounds hesitant, above FAST is hard to follow on a call.
SLOW, FAST = 105, 175
# Filler words per hundred spoken words worth a note.
FILLER_RATE = 4.0
# One uninterrupted turn longer than this, in seconds, is a monologue on a call.
MONOLOGUE = 180
# Story answers (STAR) land best between these lengths, in seconds.
STORY = (45, 150)
STORY_KINDS = {"hr", "screening"}
# Too little speech to judge pace from.
MIN_SECONDS = 15

FILLERS = {
    "um": r"\bu+m+\b",
    "uh": r"\bu+h+\b",
    "er": r"\berm*\b",
    "like": r"\blike,",
    "you know": r"\byou know\b",
    "basically": r"\bbasically\b",
    "actually": r"\bactually\b",
    "I mean": r"\bi mean\b",
    "kind of": r"\bkind of\b",
    "sort of": r"\bsort of\b",
    "so yeah": r"\bso yeah\b",
}
FILLER_PATTERNS = {word: re.compile(pattern, re.IGNORECASE) for word, pattern in FILLERS.items()}


def fillers(text: str) -> Counter:
    return Counter({word: n for word, p in FILLER_PATTERNS.items() if (n := len(p.findall(text)))})


def words(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", text))


def for_question(kind: str, number: int, item: dict) -> dict | None:
    """Delivery for one question's spoken turns, or None when nothing was said aloud."""
    turns = [t for t in item.get("spoken_turns", []) if t["text"].strip()]
    if not turns:
        return None
    text = "\n".join(t["text"] for t in turns)
    count = words(text)
    timed = [t for t in turns if t["seconds"]]
    seconds = sum(t["seconds"] for t in timed)
    timed_words = sum(words(t["text"]) for t in timed)
    pace = round(timed_words / seconds * 60) if seconds >= MIN_SECONDS else None
    found = fillers(text)
    rate = sum(found.values()) / count * 100 if count else 0.0
    longest = max((t["seconds"] for t in timed), default=0)
    notes = []
    if pace is not None and pace > FAST:
        notes.append(f"Fast: about {pace} words a minute. Slow down at the key point.")
    elif pace is not None and pace < SLOW:
        notes.append(
            f"Slow: about {pace} words a minute. Say your plan in one line first, then fill in."
        )
    if rate >= FILLER_RATE:
        top = ", ".join(f'"{w}" ×{n}' for w, n in found.most_common(3))
        notes.append(f"Filler words: {top}. A short pause sounds better than a filler.")
    if longest > MONOLOGUE:
        notes.append(
            f"One stretch ran {_minutes(longest)} without a break. On a call, stop after the"
            " main idea and check they're following."
        )
    if kind in STORY_KINDS and seconds:
        if seconds < STORY[0]:
            notes.append(
                f"Short for a story answer ({_minutes(seconds)}): add the result, with a number."
            )
        elif seconds > STORY[1]:
            notes.append(
                f"Long for a story answer ({_minutes(seconds)}): aim for under two and a half"
                " minutes. Situation and task in two sentences."
            )
    return {
        "question_id": item["question_id"],
        "number": number,
        "seconds": round(seconds) if seconds else None,
        "words": count,
        "pace": pace,
        "fillers": dict(found.most_common()),
        "filler_rate": round(rate, 1),
        "longest_seconds": round(longest) if longest else None,
        "notes": notes,
    }


def summary(kind: str, items: list[dict]) -> dict | None:
    """Delivery for every spoken question, with the one or two things to work on first."""
    found = [d for number, item in enumerate(items, 1) if (d := for_question(kind, number, item))]
    if not found:
        return None
    seconds = sum(d["seconds"] or 0 for d in found)
    timed = [d for d in found if d["pace"] is not None]
    pace = None
    if timed:  # weighted by how long each answer was
        spoken = sum(d["seconds"] for d in timed)
        pace = round(sum(d["pace"] * d["seconds"] for d in timed) / spoken)
    total_words = sum(d["words"] for d in found)
    total_fillers = Counter()
    for d in found:
        total_fillers.update(d["fillers"])
    rate = round(sum(total_fillers.values()) / total_words * 100, 1) if total_words else 0.0
    focus = []
    if pace is not None and (pace > FAST or pace < SLOW):
        focus.append("pace")
    if rate >= FILLER_RATE:
        focus.append("filler words")
    if any(d["longest_seconds"] and d["longest_seconds"] > MONOLOGUE for d in found):
        focus.append("long stretches without a break")
    if kind in STORY_KINDS and any(
        d["seconds"] and not STORY[0] <= d["seconds"] <= STORY[1] for d in found
    ):
        focus.append("story length")
    return {
        "questions": found,
        "seconds": seconds,
        "pace": pace,
        "filler_rate": rate,
        "fillers": dict(total_fillers.most_common(5)),
        "focus": focus[:2],
        "caveat": "Counted from the transcript, which leaves out many ums and uhs.",
    }


def _minutes(seconds: float) -> str:
    whole = round(seconds)
    return f"{whole // 60} min {whole % 60:02d} s" if whole >= 60 else f"{whole} s"
