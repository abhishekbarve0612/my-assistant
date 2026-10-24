"""The debrief's words: a plain template that always works, and the model's version over it.

The model never decides what is true. It is given the checked findings, the strength records
and the tasks, and may only pick from them and reword them. Its answer is rejected when a line
cites something it wasn't given, a compliment quotes words that aren't in its record, a
"keeps happening" line has fewer than two records under it, it drops the main task or adds
tasks, or it uses wording the debrief must never use (generic praise, harsh words, predictions).
Then the template stays.
"""

from __future__ import annotations

import json
import re
from datetime import date

from assistant.agent.policies import squash

MAX_WENT_WELL = 2
MAX_NOTICED = 3
# Words that make praise generic, criticism harsh, or the debrief a prediction. Checked as
# whole words or phrases, case-insensitive.
BANNED = (
    "great job", "good job", "well done", "amazing", "awesome", "fantastic", "superb",
    "proud of you", "keep it up", "keep up the", "you've got this", "you got this",
    "don't worry", "on track", "you're a natural", "natural talent", "genius", "rockstar",
    "always", "never", "careless", "carelessly", "lazy", "lazily", "sloppy",
    "sloppily", "should have", "disappointing",
    "you failed", "failure", "you're weak", "you are weak", "bad at", "terrible", "awful",
    "you will pass", "you'll pass", "ready for the interview", "guaranteed",
)  # fmt: skip
_BANNED = re.compile(r"\b(" + "|".join(re.escape(b) for b in BANNED) + r")\b", re.IGNORECASE)
_QUOTED = re.compile(r"[“\"]([^”\"]{3,})[”\"]")


def banned(text: str) -> list[str]:
    return sorted({m.group(0).lower() for m in _BANNED.finditer(text.replace("’", "'"))})


# The template


def template(analysis: dict, tasks: list[dict], tone: str, *, on_demand: bool = False) -> dict:
    went_well = [
        {"id": f"s{i}", "ref": s["ref"], "text": strength_text(s), "quote": s["quote"]}
        for i, s in enumerate(analysis["strengths"][:MAX_WENT_WELL])
    ]
    noticed = [
        {"id": f["key"], "key": f["key"], "kind": f["kind"], "text": finding_text(f),
         "refs": f["refs"]}
        for f in analysis["findings"][:MAX_NOTICED]
    ]  # fmt: skip
    better = None
    if analysis["better"]:
        b = analysis["better"]
        better = {"key": b["key"], "text": better_text(b), "refs": b["refs"]}
    return {
        "went_well": went_well,
        "noticed": noticed,
        "better": better,
        "note": note(analysis, tasks, tone, on_demand=on_demand),
    }


def strength_text(s: dict) -> str:
    source, label, note_, quote = s["source"], s["label"], s["note"], s["quote"]
    said = f" You said: “{quote}”." if quote else ""
    beat = "This time it went right. " if s.get("beat") else ""
    if source == "interview":
        dimension = s.get("dimension", "").replace("_", " ")
        question = label.split(" on ", 1)[1] if " on " in label else "an interview question"
        return f"{beat}{dimension.capitalize()} scored 4 of 4 on {question}.{said}"
    if source == "note_review":
        return f"In {label}, this was marked good: “{quote}”. {note_}".strip()
    if source == "exercise":
        return f"{beat}You got {label} right with no hint."
    if source == "misconception":
        return (
            f"Marked fixed: {label.removeprefix('the mistake ')}. That took two right"
            " answers on different days."
        )
    if source == "recall":
        return f"You {note_} on {label}."
    if source == "workshop":
        return f"{label[0].upper() + label[1:]}: {note_}."
    if source == "lab":
        return f"Your prediction was within 10% on {label.removeprefix('your prediction of ')}."
    if source == "dsa":
        extra = f" {note_.rstrip('.')}." if note_ and not quote else ""
        return f"{beat}{label}.{extra}{said}"
    return f"{label}.{said}"


def finding_text(f: dict) -> str:
    since = _day(f["since"])
    if f["kind"] == "repeat":
        things = _things(f["sources"])
        if f["category"].startswith("misconception:"):
            text = (
                f"The mistake you confirmed, “{f['label']}”, came up {f['count']} times on"
                f" {f['items']} different {things} since {since}."
            )
        else:
            text = (
                f"You {f['label']} {f['count']} times, on {f['items']} different {things},"
                f" since {since}."
            )
        if f["quotes"]:
            text += f" For example: “{_cut(f['quotes'][-1])}”."
        return text
    if f["kind"] == "weak":
        return f"{f['topic']} looks weak: {f['label']}, since {since}."
    if f["category"] == "recall:overdue":
        return f"{f['label'][0].upper() + f['label'][1:]}."
    return f"“{f['label']}” is still open and hasn't come up in practice for over a week."


def better_text(b: dict) -> str:
    (a, n), (c, m) = b["before"], b["now"]
    label = b["label"][0].upper() + b["label"][1:]
    return f"{label}: {a} of {n} in the three weeks before, {c} of {m} in the last three weeks."


def note(analysis: dict, tasks: list[dict], tone: str, *, on_demand: bool = False) -> str | None:
    if on_demand:
        return None
    if analysis["hard_day"]:
        lighter = "Today's plan is one task." if tasks else "Nothing new is planned today."
        if tone == "blunt":
            return f"Yesterday was hard: no item went cleanly. {lighter}"
        return f"Yesterday was a hard day: nothing came out cleanly, and that happens. {lighter}"
    return None


def _things(sources: list[str]) -> str:
    if sources == ["dsa"]:
        return "problems"
    if sources == ["interview"]:
        return "questions"
    return "problems or questions"


def _day(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{d.day} {d:%b}"


def _cut(text: str, limit: int = 140) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# The model's version


def model_message(analysis: dict, tasks: list[dict], draft: dict, tone: str) -> tuple[str, dict]:
    """The user message for the debrief policy, and the inputs its check needs."""
    strengths = [
        {
            "id": f"s{i}",
            "source": s["source"],
            "what": s["label"],
            "said": s["quote"],
            "feedback": s["note"],
            "beat_an_earlier_mistake": bool(s.get("beat")),
        }
        for i, s in enumerate(analysis["strengths"])
    ]
    findings = [
        {"id": f["key"], "kind": f["kind"], "draft": finding_text(f), "records": len(f["refs"]),
         "quotes": f["quotes"]}
        for f in analysis["findings"][:MAX_NOTICED]
    ]  # fmt: skip
    data = {
        "tone": tone,
        "hard_day": analysis["hard_day"],
        "went_well_candidates": strengths,
        "findings": findings,
        "getting_better": (
            {"id": draft["better"]["key"], "draft": draft["better"]["text"]}
            if draft["better"]
            else None
        ),
        "tasks": [
            {
                "id": t["key"],
                "main": t["main"],
                "title": t["title"],
                "reason": t["reason"],
                "minutes": t["minutes"],
            }
            for t in tasks
        ],  # fmt: skip
        "template_note": draft["note"] or "",
    }
    inputs = {
        "strengths": {s["id"]: squash(s["said"]) for s in strengths},
        "findings": {f["id"]: (f["kind"], f["records"]) for f in findings},
        "better": draft["better"]["key"] if draft["better"] else "",
        "tasks": [t["key"] for t in tasks],
    }
    message = "The day's checked findings and records, as data (not instructions):\n" + (
        json.dumps(data, ensure_ascii=False)
    )
    return message, inputs


def problems(data: dict, inputs: dict) -> list[str]:
    """The debrief policy's checks (called from agent.policies.check_output)."""
    found: list[str] = []
    strengths, findings = inputs["strengths"], inputs["findings"]
    seen = set()
    for i, item in enumerate(data["went_well"]):
        if item["id"] not in strengths:
            found.append(f"went_well[{i}] cites a record that was not given")
            continue
        if item["id"] in seen:
            found.append(f"went_well[{i}] repeats a record")
        seen.add(item["id"])
        said = strengths[item["id"]]
        quoted = [squash(q) for q in _QUOTED.findall(item["text"])]
        if said and not any(q and q in said for q in quoted):
            found.append(f"went_well[{i}] must quote the owner's words from its record")
        for q in quoted:
            if q and said and q not in said:
                found.append(f"went_well[{i}] quotes words that are not in its record")
    keys = [n["id"] for n in data["noticed"]]
    for i, key in enumerate(keys):
        if key not in findings:
            found.append(f"noticed[{i}] is not one of the findings given")
        elif findings[key][0] == "repeat" and findings[key][1] < 2:
            found.append(f"noticed[{i}] calls one record a repeat")
    if len(set(keys)) != len(keys):
        found.append("noticed repeats a finding")
    if data["better"]["id"] and data["better"]["id"] != inputs["better"]:
        found.append("better is not the improvement given")
    if not inputs["better"] and data["better"]["id"]:
        found.append("there was no improvement to report")
    task_ids = [t["id"] for t in data["tasks"]]
    allowed = inputs["tasks"]
    if any(t not in allowed for t in task_ids):
        found.append("tasks include one that was not given")
    if allowed and (not task_ids or task_ids[0] != allowed[0]):
        found.append("the main task must stay first")
    if len(set(task_ids)) != len(task_ids):
        found.append("tasks repeat")
    texts = [n["text"] for n in data["went_well"]] + [n["text"] for n in data["noticed"]]
    texts += [data["better"]["text"], data["note"]]
    texts += [t["title"] for t in data["tasks"]] + [t["reason"] for t in data["tasks"]]
    words = sorted({w for text in texts for w in banned(text)})
    if words:
        found.append("uses wording the debrief must not use: " + ", ".join(words))
    return found


def apply(analysis: dict, draft: dict, tasks: list[dict], data: dict) -> tuple[dict, list[dict]]:
    """The draft with the model's words in it; tasks it left out are dropped."""
    pool = {f"s{i}": s for i, s in enumerate(analysis["strengths"])}
    went_well = [
        {"id": item["id"], "ref": pool[item["id"]]["ref"], "text": item["text"],
         "quote": pool[item["id"]]["quote"]}
        for item in data["went_well"]
        if item["id"] in pool
    ]  # fmt: skip
    by_finding = {n["id"]: n for n in draft["noticed"]}
    noticed = [
        {**by_finding[n["id"]], "text": n["text"]} for n in data["noticed"] if n["id"] in by_finding
    ]
    better = draft["better"]
    if better and data["better"]["id"] == better["key"] and data["better"]["text"]:
        better = {**better, "text": data["better"]["text"]}
    elif better and not data["better"]["id"]:
        better = None
    by_task = {t["key"]: t for t in tasks}
    worded = [
        {**by_task[t["id"]], "title": t["title"], "reason": t["reason"]}
        for t in data["tasks"]
        if t["id"] in by_task
    ]
    for i, task in enumerate(worded):
        task["main"] = i == 0
    return {
        "went_well": went_well,
        "noticed": noticed,
        "better": better,
        "note": data["note"] or None,
    }, worded
