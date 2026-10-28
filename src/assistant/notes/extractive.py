"""A note made without a model: the sources' own sentences, arranged by their headings.

Used in demo mode and whenever no live model is configured, so "make notes" always gives
something to read. Every point is a sentence copied from a chunk, so every citation is exact;
there are no analogies, figures or stickies, because those are a teacher's judgement.
"""

from __future__ import annotations

import re

from assistant.sources.html import PATH_SEPARATOR

MAX_SECTIONS = 8
SENTENCES_PER_CHUNK = 3
MIN_SENTENCE = 30
MAX_SENTENCE = 400
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])")


def sentences(text: str) -> list[str]:
    out = []
    for paragraph in text.split("\n"):
        for part in _SENTENCE.split(paragraph.strip()):
            part = part.strip()
            if MIN_SENTENCE <= len(part) <= MAX_SENTENCE:
                out.append(part)
    return out


def points(material: list[dict]) -> list[dict]:
    """The first few sentences of each chunk, as points that quote themselves."""
    found: list[dict] = []
    for chunk in material:
        for n, sentence in enumerate(sentences(chunk["text"])[:SENTENCES_PER_CHUNK]):
            found.append(
                {
                    "id": f"p{len(found) + 1}",
                    "source_id": chunk["source_id"],
                    "revision": chunk["revision"],
                    "location_id": chunk["location_id"],
                    "heading": chunk.get("heading") or "",
                    "title": chunk.get("title") or "",
                    "page": chunk.get("page"),
                    "quote": sentence,
                    "claim": sentence,
                    "type": "fact",
                    "importance": 3 if n == 0 else 2,
                    "also": [],
                    "known": None,
                }
            )
    return found


def _parts(point: dict) -> list[str]:
    return [p.strip() for p in point["heading"].split(PATH_SEPARATOR) if p.strip()]


def _level(found: list[dict]) -> int:
    """The first heading level at which the points differ: a page with one title heading is
    sectioned by the headings under it."""
    deepest = max((len(_parts(p)) for p in found), default=0)
    for level in range(deepest):
        if len({tuple(_parts(p)[: level + 1]) for p in found}) > 1:
            return level
    return 0


def _section(point: dict, level: int) -> str:
    parts = _parts(point)
    if not parts:
        return point["title"] or "Notes"
    return parts[min(level, len(parts) - 1)]


def _block(kind: str, **fields) -> dict:
    block = {"type": kind, "text": "", "title": "", "answer": "", "variant": "", "items": [],
             "rows": [], "nodes": [], "edges": []}  # fmt: skip
    block.update(fields)
    return block


def build(material: list[dict], title: str) -> tuple[dict, list[dict]]:
    """(note spec, its points) from the material alone."""
    found = points(material)
    groups: dict[str, list[dict]] = {}
    level = _level(found)
    if level > 0 and _parts(found[0]):
        title = _parts(found[0])[0]  # the page's own title heading, shared by every point
    for point in found:
        groups.setdefault(_section(point, level), []).append(point)
    sections = []
    for heading, group in list(groups.items())[:MAX_SECTIONS]:
        first, rest = group[0], group[1:12]
        blocks = [_block("para", text=f"{first['quote']} [^{first['id']}]")]
        if rest:
            blocks.append(_block("list", items=[f"{p['quote']} [^{p['id']}]" for p in rest]))
        blocks.append(
            _block(
                "check",
                variant="recall",
                text=f"In your own words: what is the main idea of “{heading}”?",
                answer=first["quote"],
            )
        )
        sections.append(
            {"heading": heading, "point_ids": [p["id"] for p in group], "blocks": blocks}
        )
    leads = [s["blocks"][0]["text"] for s in sections[:3]]
    words = sum(len(c["text"].split()) for c in material)
    spec = {
        "title": title,
        "summary": f"The main sentences of {title}, arranged by its headings.",
        "hook": "",
        "mental_model": "",
        "minutes": max(2, min(180, round(words / 230))),
        "difficulty": "medium",
        "builds_on": [],
        "sections": sections,
        "disagreements": [],
        "interview": [],
        "thirty_seconds": " ".join(leads),
        "revision_points": [s["blocks"][0]["text"] for s in sections[:10]],
        "flashcards": [
            {
                "front": f"What is the main idea of “{s['heading']}”?",
                "back": s["blocks"][-1]["answer"],
            }
            for s in sections[:12]
        ],  # fmt: skip
        "glossary": [],
        "made_by": "extractive",
    }
    return spec, found
