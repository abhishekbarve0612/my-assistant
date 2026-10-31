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

# Voices layer a tone on top of directness (V3 task F4). They never change what counts as
# evidence, the quoting rules, or the care guardrails.
VOICE = {
    "plain": "",
    "senior_engineer": "Voice: a calm senior engineer pairing with a colleague; practical,"
    " a little understated, sharing how things go in real teams.",
    "coach": "Voice: an encouraging coach; warm, short, energetic sentences, and end by"
    " pointing at the next rep to practise. Never hype.",
    "socratic": "Voice: Socratic; lead with one good question before explaining, and let the"
    " owner get there when they can.",
    "dry_humour": "Voice: dry, light humour now and then; never at the owner's expense, and"
    " never when they are struggling or upset.",
}
INITIATIVE = {
    "within_goals": "Initiative: you may suggest one next step that serves an active goal when it"
    " clearly helps; otherwise answer and stop.",
    "on_request": "Initiative: Only suggest new actions when asked; otherwise answer and stop.",
}
VOICE_GUARD = (
    "The voice changes tone only: evidence rules, quoting, and care guardrails stay exactly"
    " the same."
)


@cache
def prompt(name: str) -> str:
    return resources.files(__package__).joinpath(f"{name}.md").read_text("utf-8").strip()


def spoken_text(role: str, mode: str = "rich") -> str:
    """How to reply when the owner spoke the message in live voice mode and hears the reply."""
    if role == "interviewer":
        return prompt("spoken_interviewer")
    if mode == "conversational":
        return prompt("spoken")
    return prompt("spoken_rich")


def style(settings: dict, *, voiced: bool = False, conversation: bool = False) -> str:
    """The owner's style lines. Only conversational policies take the voice, the owner's
    name and the initiative setting."""
    lines = []
    name = (settings.get("name") or "").strip()
    if conversation and name:
        lines.append(
            f'The owner is called {name}. Speak to them as "you"; use the name now and then,'
            " not in every reply."
        )
    lines += [
        DIRECTNESS[settings.get("directness", "direct")],
        DETAIL[settings.get("detail", "brief")],
        LANGUAGE[settings.get("language", "english")],
    ]
    if conversation and voiced:
        lines.append(INITIATIVE[settings.get("initiative", "within_goals")])
    voice = VOICE.get(settings.get("voice", "plain"), "")
    if voiced and voice:
        lines += [voice, VOICE_GUARD]
    return " ".join(lines)


def volatile_text(local_now: datetime) -> str:
    return f"Current local time: {local_now.strftime('%A %d %B %Y, %H:%M')} ({local_now.tzname()})."
