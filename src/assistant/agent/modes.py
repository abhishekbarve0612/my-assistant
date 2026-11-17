"""Study modes: what a chat is for, which tools it gets, and what its prompt says.

The app, not the model, holds how a session runs. Each mode names the tools a study chat is
offered, the short capability text that goes with them, and the blocks of context that would
only invite an unprompted lesson. Modes apply to the study and tutor roles; every other role
keeps its own tools.

Mode suggestions (`suggest`) never switch anything: a message such as "interview me" returns
a hint the app shows as a one-tap chip.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from assistant.agent.prompts import prompt

STUDY_ROLES = frozenset({"study", "tutor"})
DEFAULT_MODE = "chat"

# The web and editor tools are gated elsewhere (settings, a linked folder); a mode that
# offers them only decides whether they may be shown at all.
EXTRAS = frozenset({"search_web", "read_web_page", "ide_files", "ide_read_file", "ide_diff"})


@dataclass(frozen=True)
class Mode:
    name: str
    label: str
    hint: str
    # Tool groups and tools (agent/tools.py GROUPS) a chat in this mode is offered.
    tools: frozenset[str]
    # Context blocks left out because they invite lessons nobody asked for.
    drops: frozenset[str] = frozenset()
    extras: bool = True


MODES: dict[str, Mode] = {
    "chat": Mode(
        "chat",
        "Chat",
        "Talk it through: your material, plans and memory are at hand.",
        frozenset({"material", "plan", "write", "practice"}),
    ),
    "ask": Mode(
        "ask",
        "Ask",
        "Answer only my doubts. No unprompted lessons.",
        frozenset({"material"}),
        drops=frozenset({"bookmark", "follow_ups", "evidence", "task", "today", "recall_due"}),
    ),
    "teach": Mode(
        "teach",
        "Teach me",
        "Teach a topic step by step, one step at a time.",
        frozenset({"material", "learning_map", "learn_step"}),
        drops=frozenset({"follow_ups", "task", "today"}),
    ),
    "drill": Mode(
        "drill",
        "Drill me",
        "Questions one at a time from your material, marked as you go.",
        # The server runs a drill (drill/service.py); the chat model is not asked.
        frozenset(),
        extras=False,
    ),
}
AVAILABLE = tuple(MODES)


def valid(mode: str) -> bool:
    return mode in MODES


def applies(role: str | None) -> bool:
    return role in STUDY_ROLES


def mode_of(role: str | None, mode: str | None) -> Mode | None:
    """The mode a turn runs in, or None when the role has no modes."""
    if not applies(role):
        return None
    return MODES.get(mode or DEFAULT_MODE, MODES[DEFAULT_MODE])


def offers(mode: Mode, name: str, group: str | None) -> bool:
    """Whether a mode offers a tool, given its name and the group it belongs to."""
    if name in mode.tools or (group is not None and group in mode.tools):
        return True
    return mode.extras and name in EXTRAS


# One line per tool group or tool: what it is for. The tool definitions carry the detail, so
# the prompt only names the capability and says when to reach for it.
CAPABILITIES: dict[str, str] = {
    "material": (
        "Their material: search_sources and read_source for their sources and library,"
        " list_library and read_library_page, search_conversations for earlier threads."
        " Cite material shown as a numbered reference by its number, like [1]; cite what a"
        " tool returned by the source's title and section, never by an id."
    ),
    "write": (
        "Writing for them to keep: start_study_guide when they ask for a guide (written in the"
        " background, section by section, from their material), write_study_guide for a short"
        " write-up or to revise one, make_notes for notes from a source."
    ),
    "plan": (
        "Their day and what lasts: today, set_reminder when they ask to be reminded,"
        " propose_action for a next step (it waits for their OK), accept_suggestion when they"
        " clearly say yes, propose_memory for a lasting fact or preference they state,"
        " save_bookmark at a natural stopping point."
    ),
    "practice": (
        "Practice: quiz_me runs their due recall questions, record_attempt keeps an answer"
        " they gave (quoted exactly), run_lab computes a what-if exactly (let them guess first"
        " when practising)."
    ),
    "learning_map": (
        "learning_map shows the workspace's map (topics in teaching order, where they stand)."
        " Open a topic before teaching it."
    ),
    "learn_step": (
        "Teaching steps: follow the Learn mode block, one step at a time, and call learn_step"
        " when a step is done. The server keeps the order."
    ),
    "search_web": (
        "The web, when offered: search_web and read_web_page for facts their material lacks or"
        " that must be current. Cite the pages."
    ),
}
NOT_FROM_CHAT = (
    "Not from chat: deleting, marking work done, editing their own notes and changing"
    " settings are theirs to do in the app. Point to the place in one line."
)
_CAPABILITY_MARK = "What you can do here"


def capabilities(mode: Mode) -> str:
    lines = []
    for key in ("material", "write", "plan", "practice", "learning_map", "learn_step"):
        if key in mode.tools:
            lines.append("- " + CAPABILITIES[key])
    if mode.extras:
        lines.append("- " + CAPABILITIES["search_web"])
    if not lines:
        return ""
    return (
        "What you can do here (use a tool when it helps; for general knowledge, just answer):\n"
        + "\n".join([*lines, "- " + NOT_FROM_CHAT])
    )


def behavior_text(behavior: str, mode: Mode | None) -> str:
    """A study role's prompt for a mode: its explaining and planning rules, then only the
    capabilities the mode offers, then the mode's own page. Without a mode, the prompt as
    written."""
    if mode is None:
        return behavior
    head, mark, _ = behavior.partition(_CAPABILITY_MARK)
    if not mark:
        head = behavior
    parts = [head.strip(), capabilities(mode)]
    page = prompt(f"mode_{mode.name}")
    return "\n\n".join(p for p in (*parts, page) if p)


# What a message is, for deciding what to fetch before the model answers (plan item 2.9).
_SESSION = re.compile(
    r"^\s*(next( one| question)?|go on|go ahead|continue|carry on|keep going|proceed|start|begin"
    r"|ready|skip( it| this)?|pass|hint( please)?|a hint|i (don'?t|do not) know|idk|no idea"
    r"|repeat( that| it)?|say that again|yes|yeah|yep|yup|no|nope|nah|sure|ok(ay)?"
    r"|ok(ay)? (next|go on|continue|start)|done|got it|i see|makes sense|stop|finish|end"
    r"|that'?s all|thanks?( you)?|thx|(let'?s|lets) (start|begin|go|continue)"
    r"|(interview|quiz|test|drill|teach) me|i'?ll ask( my doubts)?)\W*$",
    re.IGNORECASE,
)


def is_session_talk(message: str) -> bool:
    """A short procedural message ("next", "I don't know", "interview me") that is about how
    the session runs, not about a topic: nothing is looked up for it."""
    return len(message) <= 60 and bool(_SESSION.match(message))


# Mode and rule suggestions: patterns, never an automatic switch.
_SUGGEST_MODE = [
    ("interview", re.compile(r"\b(interview me|mock interview|take my interview)\b", re.I)),
    ("drill", re.compile(r"\b(quiz me|drill me|test me|ask me (some )?questions)\b", re.I)),
    ("teach", re.compile(r"\b(teach me|walk me through|step by step|from scratch)\b", re.I)),
    (
        "ask",
        re.compile(
            r"\b(i'?ll ask( you)?|let me ask|(only|just) answer|my doubts?|clear my doubts?)\b",
            re.I,
        ),
    ),
]
_SUGGEST_RULE = [
    (
        re.compile(
            r"\b(don'?t|do not|no|stop)\b[^.!?]{0,30}\b(explain|teach|lecture|pre-?explain)\b"
            r"[^.!?]{0,40}\b(up ?front|first|before|unprompted|on your own)\b",
            re.I,
        ),
        "Do not explain a topic before I ask; wait for my question.",
    ),
    (
        re.compile(r"\bfeedback\b[^.!?]{0,20}\b(after|on|for)\b[^.!?]{0,10}\b(every|each)\b", re.I),
        "After each answer I give, give feedback on it before asking the next question.",
    ),
    (
        re.compile(r"\bone question at a time\b", re.I),
        "Ask one question at a time and wait for my answer.",
    ),
    (
        re.compile(
            r"\b(no|don'?t give|without)\b[^.!?]{0,10}\bhints?\b[^.!?]{0,20}\b(unless|until)\b",
            re.I,
        ),
        "Do not give hints unless I ask for one.",
    ),
]


def suggest(message: str, current: str = DEFAULT_MODE) -> dict:
    """What the message hints at: {"mode": name} and/or {"rule": text}. Empty when nothing."""
    found: dict = {}
    for name, pattern in _SUGGEST_MODE:
        if (
            pattern.search(message)
            and name != current
            and (name in AVAILABLE or name == "interview")
        ):
            found["mode"] = name
            break
    for pattern, text in _SUGGEST_RULE:
        if pattern.search(message):
            found["rule"] = text
            break
    return found
