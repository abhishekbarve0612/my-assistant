"""Explicit owner requests supported in study chat and verified email."""

import re
from dataclasses import dataclass
from datetime import date


def instructions(text: str) -> dict | None:
    """Parse explicit settings statements. A question or uncertain change stays a discussion."""
    if "?" in text:
        return None
    changes = {}
    for clause in re.split(r"\.(?=\s|$)|\n+|;", text.strip()):
        clause = re.sub(r"^(?:please |for [^,]+,\s*)", "", clause.strip(), flags=re.I)
        if not clause:
            continue
        lowered = clause.casefold()
        if lowered in {"pause", "pause for now", "pause my track", "pause study emails"}:
            changes["status"] = "paused"
        elif lowered in {"resume", "let's resume", "resume my track", "resume study emails"}:
            changes["status"] = "active"
        elif lowered in {"be direct", "be warm"}:
            changes["tone"] = lowered.split()[-1]
        elif match := re.fullmatch(r"use (?:a|an) (sustainable|balanced|intensive) pace", lowered):
            changes["pace"] = match[1]
        elif match := re.fullmatch(
            r"(?:move my deadline to|my deadline is) (\d{4}-\d\d-\d\d)", lowered
        ):
            try:
                changes["target_date"] = date.fromisoformat(match[1]).isoformat()
            except ValueError:
                return None
        elif match := re.fullmatch(r"i can study (\d{1,4}) minutes a week", lowered):
            if not 1 <= int(match[1]) <= 4200:
                return None
            changes["weekly_minutes"] = int(match[1])
        elif match := re.fullmatch(r"i prefer (.{1,1000})", clause, re.I):
            changes["study_preferences"] = match[1]
        elif match := re.fullmatch(r"i want to study (.{1,160})", clause, re.I):
            changes.update(title=match[1], goal=match[1])
        else:
            return None
    return changes or None


def checkin_state(text: str) -> str | None:
    phrase = " ".join(text.casefold().strip().split()).strip(".!")
    patterns = {
        "too_much": (
            r"too[_ ]much|(?:it |that |today's session )?was too much"
            r"|(?:please )?make it (?:easier|lighter)"
        ),
        "blocked": r"blocked|(?:i(?: am|'m| was) )?(?:stuck|blocked)(?: on .+)?",
        "completed": r"completed|done|i (?:finished|completed) (?:it|the task|today's work)",
        "partial": r"partial|partly done|i (?:only )?(?:finished|completed) (?:part of it|half)",
        "not_today": r"not[_ ]today|i (?:couldn't|didn't) study today",
    }
    return next(
        (
            state
            for state, pattern in patterns.items()
            if re.fullmatch(rf"(?:{pattern})(?:,? please)?", phrase)
        ),
        None,
    )


@dataclass(frozen=True)
class SessionRequest:
    max_minutes: int | None = None  # No numeric limit means the owner asked for a smaller step.


@dataclass(frozen=True)
class StudyReply:
    state: str | None = None
    note: str | None = None
    blocker: str | None = None
    progress: str | None = None
    command: dict | None = None
    session: SessionRequest | None = None
    clarify_session: bool = False


_SESSION = r"(?:tomorrow|(?:my |the )?next (?:study )?session)"
_MINUTES = r"([1-9]\d{0,2})\s*(?:minutes?|mins?)"
_TIME_REQUEST = re.compile(
    rf"(?:keep|limit|set) {_SESSION} to {_MINUTES}"
    rf"|(?:i (?:only )?(?:have|can study) )?{_MINUTES} (?:for )?{_SESSION}",
    re.IGNORECASE,
)
_SMALLER_REQUEST = re.compile(
    rf"(?:less|lighter|shorter) {_SESSION}|make {_SESSION} (?:easier|lighter|shorter)",
    re.IGNORECASE,
)
_STUDY_DETAIL = r"[^\W_][\w ()+#'’/-]{0,79}"
_BLOCKER = re.compile(
    rf"(?:i (?P<progress>(?:finished|completed|solved|worked through|got through) {_STUDY_DETAIL}?)"
    r"[,]? (?:but|and) )?(?:i )?(?:(?:got|was|am) |i'm )?(?:stuck|blocked) on "
    rf"(?P<topic>{_STUDY_DETAIL})",
    re.IGNORECASE,
)


def _session_request(text: str) -> SessionRequest | None:
    phrase = " ".join(text.casefold().split()).rstrip(".!?").strip()
    phrase = re.sub(r"^(?:(?:can|could|would) (?:we|you) )?(?:please )?", "", phrase)
    phrase = re.sub(r"\s*,?\s+please$", "", phrase)
    if match := _TIME_REQUEST.fullmatch(phrase):
        return SessionRequest(max_minutes=int(match[1] or match[2]))
    if _SMALLER_REQUEST.fullmatch(phrase):
        return SessionRequest()
    return None


def interpret_reply(text: str) -> StudyReply:
    text = re.sub(
        r"(?:(?<=[.!?])\s+|\n+)\s*(?:thanks|thank you)[.!]?$", "", text.strip(), flags=re.I
    )
    first, *tail = re.split(r"(?<=[.!?])\s+|\n+", text, maxsplit=1)
    rest = tail[0] if tail else ""
    if session := _session_request(first):
        command = instructions(rest) if rest else None
        if not rest or command is not None:
            return StudyReply(command=command, session=session)
        first, rest = rest, first

    blocker = _BLOCKER.fullmatch(" ".join(first.split()).rstrip(".!"))
    state = ("partial" if blocker["progress"] else "blocked") if blocker else checkin_state(first)
    if state is None:
        command = instructions(text)
        return StudyReply(
            command=command,
            clarify_session=command is None and bool(re.search(rf"\b{_SESSION}\b", text, re.I)),
        )

    session = _session_request(rest)
    command = instructions(rest) if rest and session is None else None
    note = first if blocker else None
    unclear_tail = bool(rest and session is None and command is None)
    if unclear_tail:
        note = text.strip()
    return StudyReply(
        state=state,
        note=note,
        blocker=blocker["topic"].strip() if blocker else None,
        progress=blocker["progress"] if blocker else None,
        command=command,
        session=session,
        clarify_session=unclear_tail and bool(re.search(rf"\b{_SESSION}\b", rest, re.I)),
    )
