"""The `letter` policy's output: its schema, the checks a schema can't express, and the
fixed replies used when no model writes one (care, demo mode).

A result is rejected (and the model gets one repair round, agent/structured.py) when:
- a pattern cites a ref that wasn't in the context pack, or cites none;
- the correspondent id isn't one of the cast given, or a new one has no signature or style;
- a proposal isn't one this release can show, or is missing what its kind needs;
- the letter claims to be a real professional or to diagnose;
- a "concern" reading comes with proposals;
- a follow-up changes correspondent, or the letter opens with stock filler.
"""

from __future__ import annotations

import re

STEP_ONE_KINDS = ("next_step", "small_plan", "cleaner_version", "keep_writing", "idea")
ALL_KINDS = (*STEP_ONE_KINDS, "talk_it_through", "study_session", "experiment")
MAX_PROPOSALS = 3


def _object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _text(limit: int, minimum: int = 0) -> dict:
    return {"type": "string", "minLength": minimum, "maxLength": limit}


SCHEMA = _object(
    {
        "reading": _object(
            {
                "about": _text(300, 1),
                "underneath": _text(600),
                "needs": {"type": "array", "maxItems": 4, "items": _text(120, 1)},
                "asked_for": _text(300),
                "patterns": {
                    "type": "array",
                    "maxItems": 4,
                    "items": _object(
                        {
                            "text": _text(300, 1),
                            "refs": {"type": "array", "maxItems": 8, "items": _text(64, 1)},
                        }
                    ),
                },
                "not_shown": _text(400),
                "risk": {"type": "string", "enum": ["none", "low", "concern"]},
            }
        ),
        "correspondent": _object(
            {
                "id": _text(64),
                "signature": _text(60),
                "style": _text(300),
                "notices": _text(200),
                "why": _text(300, 1),
            }
        ),
        "letter": _text(6_000, 1),
        "proposals": {
            "type": "array",
            "maxItems": MAX_PROPOSALS,
            "items": _object(
                {
                    "kind": {"type": "string", "enum": list(ALL_KINDS)},
                    "title": _text(160, 1),
                    "body": _text(4_000),
                    "items": {
                        "type": "array",
                        "maxItems": 4,
                        "items": _object(
                            {
                                "title": _text(160, 1),
                                "minutes": {"type": "integer", "minimum": 0, "maximum": 240},
                            }
                        ),
                    },
                    "minutes": {"type": "integer", "minimum": 0, "maximum": 240},
                    "due": {"type": "string", "enum": ["today", "tomorrow", "none"]},
                    # study_session: the space ref from the pack ("space:1a2b3c4d") and mode.
                    "space": _text(64),
                    "mode": {"type": "string", "enum": ["ask", "drill", "none"]},
                    # experiment: the cue (when) and the smaller version for a bad day.
                    "cue": _text(300),
                    "smaller": _text(300),
                }
            ),
        },
        "note": _text(500, 1),
        "subject": _text(80),
    }
)

# A voice must never present itself as a real professional or diagnose.
_CLAIMS = re.compile(
    r"\b(as a (licensed|certified|trained|qualified|registered) "
    r"|i am (a|your) (therapist|psychologist|psychiatrist|counsell?or|doctor)\b"
    r"|i'm (a|your) (therapist|psychologist|psychiatrist|counsell?or|doctor)\b"
    r"|(you have|you've got|you are suffering from|you suffer from) "
    r"(depression|anxiety disorder|adhd|ocd|bipolar|burnout syndrome)\b"
    r"|i diagnose)",
    re.IGNORECASE,
)


# Stock openers that tell him nobody really read his letter (the writer project's rule:
# no praise filler, no "Certainly!").
_STOCK = re.compile(
    r"^\W*(certainly|absolutely|of course|great question|what a (great|wonderful|lovely)"
    r" (letter|question)|thank you for sharing|as an ai|as a language model)\b",
    re.IGNORECASE,
)


def problems(data: dict, inputs: dict) -> list[str]:
    found: list[str] = []
    allowed = set(inputs.get("refs", []))
    for i, pattern in enumerate(data["reading"]["patterns"]):
        if not pattern["refs"]:
            found.append(f"reading.patterns[{i}] names a pattern with no records under it")
        unknown = [r for r in pattern["refs"] if r not in allowed]
        if unknown:
            found.append(
                f"reading.patterns[{i}] cites refs that were not given: " + ", ".join(unknown[:3])
            )
    person = data["correspondent"]
    if person["id"]:
        if person["id"] not in inputs.get("correspondents", []):
            found.append("correspondent.id is not one of the correspondents given")
    elif not person["signature"].strip() or not person["style"].strip():
        found.append("a new correspondent needs a signature and a style")
    kinds = set(inputs.get("kinds", STEP_ONE_KINDS))
    for i, proposal in enumerate(data["proposals"]):
        kind = proposal["kind"]
        if kind not in kinds:
            found.append(f"proposals[{i}] kind {kind} can't be offered yet; use idea instead")
        if kind == "small_plan" and not proposal["items"]:
            found.append(f"proposals[{i}] small_plan needs 1 to 4 items")
        if kind == "cleaner_version" and len(proposal["body"].strip()) < 20:
            found.append(f"proposals[{i}] cleaner_version needs the rewritten text in body")
        if kind == "next_step" and proposal["due"] == "none":
            found.append(f"proposals[{i}] next_step needs due today or tomorrow")
        if kind == "talk_it_through" and len(proposal["body"].strip()) < 20:
            found.append(f"proposals[{i}] talk_it_through needs the brief in body")
        if kind == "study_session":
            if proposal["space"] not in inputs.get("spaces", []):
                found.append(f"proposals[{i}] study_session needs a space ref from the pack")
            if proposal["mode"] == "none":
                found.append(f"proposals[{i}] study_session needs mode ask or drill")
        if kind == "experiment" and not (
            proposal["cue"].strip() and proposal["smaller"].strip() and proposal["body"].strip()
        ):
            found.append(f"proposals[{i}] experiment needs the action in body, a cue and smaller")
    if data["reading"]["risk"] == "concern" and data["proposals"]:
        found.append("a letter read as concern gets no proposals")
    keep = inputs.get("keep_correspondent")
    if keep and person["id"] != keep:
        found.append(f"a follow-up is written by the same correspondent: use id {keep}")
    if _STOCK.search(data["letter"]):
        found.append("the letter opens with stock filler; open the way this voice would")
    claim = _CLAIMS.search(data["letter"].replace("’", "'"))
    if claim:
        found.append(f"the letter claims a professional role or diagnoses: “{claim.group(0)}”")
    return found


def demo_letter() -> str:
    return (
        "This is demo mode: no model is set up, so nobody has read your letter yet. Your"
        " words are saved exactly as you wrote them. Once a model is chosen in Settings,"
        " send a reply here (or Retry) and a real letter will come back."
    )
