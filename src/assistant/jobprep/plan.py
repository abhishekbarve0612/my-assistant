"""A 1-3 week plan from a job's gap map (scope review item 21). Deterministic: the biggest
gaps on required skills come first, each gets the kind of work its level needs, and every
week ends with a mock interview on what it covered.
"""

from __future__ import annotations

from assistant.interview.sessions import TITLES

LEVEL_ORDER = {"none": 0, "some": 1, "strong": 2}
# At most this many items a week, the mock interview included.
WEEK_ITEMS = 6


def order(skills: list[dict]) -> list[dict]:
    """Required before optional, then least evidence first."""
    return sorted(skills, key=lambda s: (not s["must"], LEVEL_ORDER[s["evidence"]["level"]]))


def steps(skill: dict) -> list[dict]:
    """The work one skill needs, by how much evidence there is for it."""
    label, kind, level = skill["label"], skill["kind"], skill["evidence"]["level"]
    if level == "strong":
        return []
    items = []
    if kind == "dsa":
        if level == "none":
            how = "Ask for one in a study thread."
            items.append(_item("learn", f"Read a study guide on {label}", 40, skill, how,
                               "Explain the main patterns"))  # fmt: skip
        how = "DSA page: pick problems you haven't done."
        items.append(_item("dsa", "Solve 3 DSA problems, one a day", 45, skill, how,
                           "Three solved with notes"))  # fmt: skip
        return items
    if level == "none":
        items.append(_item("learn", f"Read a study guide on {label}", 40, skill,
                           "Ask for one in a study thread, or read your sources on it.",
                           "You can explain it in two minutes"))  # fmt: skip
    items.append(_item("practice", f"Answer 3 interview questions on {label} aloud", 30, skill,
                       "Live voice in a study thread, or the question bank.",
                       "Three answered, with the weakest written down"))  # fmt: skip
    return items


def make(skills: list[dict], weeks: int) -> list[dict]:
    """Plan items by week ({week, kind, title, minutes, skill, how, finish}). When the full
    steps don't fit, each skill gets one combined step; skills that still don't fit are left
    for `later` (the gap map still lists them)."""
    room = weeks * (WEEK_ITEMS - 1)
    ordered = [s for s in order(skills) if s["evidence"]["level"] != "strong"]
    work = [step for skill in ordered for step in steps(skill)]
    if len(work) > room:
        work = [_combined(skill) for skill in ordered][:room]
    if not work:
        work = [_item("practice", "Answer 3 questions aloud from the posting's topics", 30, None,
                      "Live voice in a study thread.", "Three answered")]  # fmt: skip
    per_week = -(-len(work) // weeks)  # spread evenly, front-loaded
    made = []
    for week in range(1, weeks + 1):
        chunk = work[(week - 1) * per_week : week * per_week]
        made += [{**item, "week": week} for item in chunk]
        made.append({**_mock(chunk, skills, week == weeks), "week": week})
    return made


def later(skills: list[dict], made: list[dict]) -> list[str]:
    """Gaps the plan had no room for."""
    planned = {item["skill"] for item in made}
    return [
        s["label"]
        for s in order(skills)
        if s["evidence"]["level"] != "strong" and s["key"] not in planned
    ]


def _combined(skill: dict) -> dict:
    label = skill["label"]
    if skill["kind"] == "dsa":
        return _item(
            "dsa",
            "Solve 3 DSA problems, one a day",
            45,
            skill,
            "DSA page: pick problems you haven't done.",
            "Three solved with notes",
        )
    if skill["evidence"]["level"] == "none":
        return _item("learn", f"Learn {label}, then answer 2 questions on it aloud", 50, skill,
                     "A study guide in a study thread, then live voice.",
                     "You can explain it in two minutes")  # fmt: skip
    return _item("practice", f"Answer 3 interview questions on {label} aloud", 30, skill,
                 "Live voice in a study thread, or the question bank.",
                 "Three answered, with the weakest written down")  # fmt: skip


def _mock(chunk: list[dict], skills: list[dict], last: bool) -> dict:
    kinds = [item["skill_kind"] for item in chunk if item["skill_kind"] in TITLES]
    if last or not kinds:
        # The last week rehearses the real thing: the round the posting leans on most.
        required = [s["kind"] for s in order(skills) if s["must"] and s["kind"] in TITLES]
        kinds = required or kinds or ["screening"]
    kind = max(set(kinds), key=kinds.count)
    title = f"Mock interview: {TITLES[kind]}" + (" (full length)" if last else "")
    return {
        "kind": "mock",
        "interview_kind": kind,
        "title": title,
        "minutes": 45 if last else 30,
        "skill": None,
        "skill_kind": kind,
        "how": "Interview page, live voice on.",
        "finish": "Finished, with its feedback read",
    }


def _item(kind: str, title: str, minutes: int, skill: dict | None, how: str, finish: str):
    return {
        "kind": kind,
        "title": title,
        "minutes": minutes,
        "skill": skill["key"] if skill else None,
        "skill_kind": skill["kind"] if skill else None,
        "how": how,
        "finish": finish,
    }
