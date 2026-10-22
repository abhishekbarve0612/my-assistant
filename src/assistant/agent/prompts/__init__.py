"""Prompt text, one Markdown file per behavior, plus the owner's style lines.

Everything here goes in a policy's stable layer, so it must not depend on per-turn data:
it may depend only on the policy and the owner's delivery settings.
"""

from __future__ import annotations

from datetime import datetime
from functools import cache
from importlib import resources

DIRECTNESS = {
    "gentle": "Be warm and gentle when pointing out problems.",
    "direct": "Be direct: name problems plainly and kindly.",
    "blunt": "Be blunt: name problems plainly, without softening. Blunt about choices, never"
    " about the person.",
}
DETAIL = {
    "brief": "Keep answers short unless asked for more.",
    "balanced": "Give moderately detailed answers.",
    "deep": "Give thorough, detailed answers.",
}
LANGUAGE = {
    "english": "Language: English.",
    "hinglish": "Language: Hinglish. Mix Hindi and English the way people text, written only"
    " in Latin letters (never Devanagari). Keep technical terms in English.",
}


@cache
def prompt(name: str) -> str:
    return resources.files(__package__).joinpath(f"{name}.md").read_text("utf-8").strip()


def style(settings: dict) -> str:
    return " ".join(
        [
            DIRECTNESS[settings.get("directness", "direct")],
            DETAIL[settings.get("detail", "brief")],
            LANGUAGE[settings.get("language", "english")],
        ]
    )


def volatile_text(local_now: datetime) -> str:
    return f"Current local time: {local_now.strftime('%A %d %B %Y, %H:%M')} ({local_now.tzname()})."
