"""Numbered references in a reply: the material shown as [1], [2]… and the ones it cited.

The tutor sees each piece of material with a number and cites it as [n]. After the reply, the
numbers it actually used become links the owner can open, so no id ever reaches the text.
"""

from __future__ import annotations

import re

_MARK = re.compile(r"\[(\d{1,2})\]")
_NOTE_KINDS = {"study_guide", "my_note", "note"}


def cited_numbers(text: str, count: int) -> list[int]:
    """The reference numbers a reply used, in first-use order, within 1..count."""
    seen: list[int] = []
    for match in _MARK.finditer(text):
        n = int(match.group(1))
        if 1 <= n <= count and n not in seen:
            seen.append(n)
    return seen


def as_ref(n: int, chunk: dict) -> dict:
    """A MaterialRef for the web app: one source location, or one place in a library note."""
    title = chunk.get("title") or "Your material"
    heading = chunk.get("heading")
    label = f"{title} · {heading}" if heading and heading != title else title
    kind = chunk.get("kind")
    ref = {
        "n": n,
        "kind": kind if kind in _NOTE_KINDS else "source_location",
        "id": chunk.get("source_id"),
        "revision": chunk.get("revision"),
        "location_id": chunk.get("location_id"),
        "label": label,
    }
    return ref


def cited_refs(text: str, material: list[dict]) -> list[dict]:
    return [as_ref(n, material[n - 1]) for n in cited_numbers(text, len(material))]
