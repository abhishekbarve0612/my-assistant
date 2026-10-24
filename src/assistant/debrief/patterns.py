"""The pattern check: fixed rules over the feedback log, no model.

A pattern means the same thing every day, and every finding carries the records behind it.

    repeat    the same category at least twice, on at least two different problems or
              questions, within 21 days, the latest within the last 7
    weak      a topic with at least 3 different items in 21 days, at least half of them with
              a mistake; fewer than 3 is "not enough practice to say", never weak
    better    a category whose share of items fell by half or more against the 21 days
              before, with at least 3 items in each period
    went well strengths from the day looked at, the ones that beat an earlier mistake first
    slipping  an accepted misconception with no practice for 7 days, or recall a week overdue

Not practising a topic is never read as being weak at it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from assistant.core.contracts import OwnerContext
from assistant.debrief.evidence import CHECK_TEXT, FLAG_TEXT, HABITS, SKIP_TEXT

WINDOW = 21
RECENT = 7
MIN_ITEMS_WEAK = 3
MIN_ITEMS_BETTER = 3
SLIP_DAYS = 7
MAX_STRENGTHS = 4
# Which findings come first when there are more than fit.
ORDER = {"repeat": 0, "weak": 1, "slipping": 2}
# How strong a strength is, when several compete for the two places.
SOURCE_WEIGHT = {
    "dsa": 0, "interview": 1, "exercise": 2, "misconception": 2, "note_review": 3,
    "workshop": 4, "lab": 4, "recall": 5, "practice": 6,
}  # fmt: skip


def analyse(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    entries: list[dict],
    day: date,
) -> dict:
    """Findings for the debrief that looks at local date `day`, from entries up to it."""
    start = day - timedelta(days=WINDOW - 1)
    recent = (day - timedelta(days=RECENT - 1)).isoformat()
    window = [e for e in entries if start.isoformat() <= e["day"] <= day.isoformat()]
    before_start = start - timedelta(days=WINDOW)
    before = [
        e for e in entries if before_start.isoformat() <= e["day"] < start.isoformat()
    ]  # fmt: skip
    today = [e for e in window if e["day"] == day.isoformat()]
    weak = _weak(window)
    findings = (
        _within_topic(_repeats(window, recent, day.isoformat()), weak)
        + weak
        + _slipping(conn, ctx, entries, day)
    )
    for f in findings:
        if f["category"].startswith("misconception:"):
            row = conn.execute(
                "SELECT statement FROM misconceptions WHERE id = ? AND owner_id = ?",
                (f["category"].split(":", 1)[1], ctx.owner_id),
            ).fetchone()
            if row is not None:
                f["label"] = row["statement"]
    findings.sort(key=lambda f: (ORDER[f["kind"]], -f["touched_today"], -f["count"]))
    for f in findings:
        f.pop("touched_today", None)
    return {
        "day": day.isoformat(),
        "entries": len(today),
        "findings": findings,
        "better": _better(window, before),
        "strengths": _strengths(today, window, day.isoformat()),
        "hard_day": _hard(today),
        "thin_topics": _thin(window),
    }


def _repeats(window: list[dict], recent: str, day: str) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for e in window:
        if e["polarity"] == "mistake":
            for c in e["categories"]:
                by.setdefault(c, []).append(e)
    found = []
    for category, group in by.items():
        items = {e["item"] for e in group}
        if len(group) < 2 or len(items) < 2 or max(e["day"] for e in group) < recent:
            continue
        found.append(
            {
                "key": f"repeat:{category}",
                "kind": "repeat",
                "category": category,
                "count": len(group),
                "items": len(items),
                "label": category_label(category, group),
                "topic": _most(group, "topic"),
                "workspace_id": _most(group, "workspace_id"),
                "since": min(e["day"] for e in group),
                "refs": [e["ref"] for e in group],
                "item_ids": _by_count(group),
                "first_label": group[-1]["label"],
                "latest": max(e["at"] for e in group),
                "quotes": [e["quote"] for e in group if e["quote"]][:3],
                "sources": sorted({e["source"] for e in group}),
                "touched_today": int(any(e["day"] == day for e in group)),
            }
        )
    # A habit key and a source key can rest on the same records; keep the wider one.
    found.sort(key=lambda f: (-len(f["refs"]), not f["category"].startswith("habit:")))
    kept: list[dict] = []
    for f in found:
        refs = {(r["kind"], r["id"]) for r in f["refs"]}
        if any(refs <= {(r["kind"], r["id"]) for r in k["refs"]} for k in kept):
            continue
        kept.append(f)
    return kept


def _within_topic(repeats: list[dict], weak: list[dict]) -> list[dict]:
    """A repeat whose records all sit inside one weak topic says less than the topic does,
    so the topic stands for both. A repeat across topics is a habit and stays."""
    kept = []
    for f in repeats:
        refs = {(r["kind"], r["id"]) for r in f["refs"]}
        inside = any(refs <= {(r["kind"], r["id"]) for r in w["refs"]} for w in weak)
        if inside and not f["category"].startswith(("habit:", "misconception:")):
            continue
        kept.append(f)
    return kept


def _weak(window: list[dict]) -> list[dict]:
    by: dict[str, dict[str, list[dict]]] = {}
    for e in window:
        by.setdefault(e["topic_key"], {}).setdefault(e["item"], []).append(e)
    found = []
    for topic_key, items in by.items():
        if len(items) < MIN_ITEMS_WEAK:
            continue
        missed = [i for i, es in items.items() if any(e["polarity"] == "mistake" for e in es)]
        if len(missed) * 2 < len(items):
            continue
        group = [e for es in items.values() for e in es if e["polarity"] == "mistake"]
        found.append(
            {
                "key": f"weak:{topic_key}",
                "kind": "weak",
                "category": f"topic:{topic_key}",
                "topic": _most(group, "topic"),
                "count": len(missed),
                "items": len(items),
                "label": f"{len(missed)} of the last {len(items)} times you practised it had a"
                " mistake or needed real help",
                "workspace_id": _most(group, "workspace_id"),
                "since": min(e["day"] for e in group),
                "refs": [e["ref"] for e in group],
                "item_ids": _by_count(group),
                "latest": max(e["at"] for e in group),
                "quotes": [e["quote"] for e in group if e["quote"]][:3],
                "sources": sorted({e["source"] for e in group}),
                "touched_today": 0,
            }
        )
    return found


def _by_count(group: list[dict]) -> list[str]:
    """Items, the one with the most records first (the latest breaks ties)."""
    counts: dict[str, list] = {}
    for e in group:
        c = counts.setdefault(e["item"], [0, ""])
        c[0] += 1
        c[1] = max(c[1], e["at"])
    return sorted(counts, key=lambda i: (counts[i][0], counts[i][1]), reverse=True)


def _thin(window: list[dict]) -> list[str]:
    """Topics practised, but too little to call anything."""
    by: dict[str, set] = {}
    names: dict[str, str] = {}
    for e in window:
        by.setdefault(e["topic_key"], set()).add(e["item"])
        names[e["topic_key"]] = e["topic"]
    return sorted(names[k] for k, items in by.items() if len(items) < MIN_ITEMS_WEAK)


def _better(window: list[dict], before: list[dict]) -> dict | None:
    """The clearest drop in a repeated mistake, or None."""
    best = None
    for category in {c for e in before if e["polarity"] == "mistake" for c in e["categories"]}:
        then = _share(before, category)
        now = _share(window, category)
        if then is None or now is None:
            continue
        (then_hit, then_of), (now_hit, now_of) = then, now
        if then_hit < 2 or now_hit * then_of * 2 > then_hit * now_of:
            continue  # the share has to fall by half or more
        drop = then_hit / then_of - now_hit / now_of
        if best is None or drop > best["drop"]:
            group = [e for e in before + window if category in e["categories"]]
            best = {
                "key": f"better:{category}",
                "kind": "better",
                "category": category,
                "label": category_label(category, group),
                "before": [then_hit, then_of],
                "now": [now_hit, now_of],
                "drop": drop,
                "refs": [e["ref"] for e in group if e["polarity"] == "mistake"][-12:],
                "workspace_id": _most(group, "workspace_id"),
            }
    if best is not None:
        best.pop("drop")
    return best


def _share(entries: list[dict], category: str) -> tuple[int, int] | None:
    """(items with the mistake, items of the same kind practised) or None when too few."""
    sources = {e["source"] for e in entries if category in e["categories"]}
    if not sources:
        sources = _sources_for(category)
    practised = {e["item"] for e in entries if e["source"] in sources}
    if len(practised) < MIN_ITEMS_BETTER:
        return None
    hit = {e["item"] for e in entries if e["polarity"] == "mistake" and category in e["categories"]}
    return len(hit), len(practised)


def _sources_for(category: str) -> set[str]:
    head = category.split(":", 1)[0]
    return {
        "dsa": {"dsa"}, "interview": {"interview"}, "recall": {"recall"}, "lab": {"lab"},
        "habit": {"dsa", "interview"},
        "misconception": {"exercise", "note_review", "practice", "interview"},
    }.get(head, set())  # fmt: skip


def _strengths(today: list[dict], window: list[dict], day: str) -> list[dict]:
    earlier = {
        c for e in window if e["polarity"] == "mistake" and e["day"] < day for c in e["categories"]
    }  # fmt: skip
    picked = []
    for e in today:
        if e["polarity"] != "strength":
            continue
        beat = sorted(set(e["categories"]) & earlier)
        picked.append({**e, "beat": beat})
    picked.sort(
        key=lambda e: (not e["beat"], not e["quote"], SOURCE_WEIGHT.get(e["source"], 9), e["at"])
    )
    # One per item, so a single good session doesn't fill every place.
    seen, out = set(), []
    for e in picked:
        if e["item"] in seen:
            continue
        seen.add(e["item"])
        out.append(e)
    return out[:MAX_STRENGTHS]


def _hard(today: list[dict]) -> bool:
    """A day with no strengths and mistakes on at least two items."""
    if any(e["polarity"] == "strength" for e in today):
        return False
    return len({e["item"] for e in today if e["polarity"] == "mistake"}) >= 2


def _slipping(
    conn: sqlite3.Connection, ctx: OwnerContext, entries: list[dict], day: date
) -> list[dict]:
    cutoff = (day - timedelta(days=SLIP_DAYS)).isoformat()
    touched = {
        c for e in entries if e["day"] > cutoff for c in e["categories"]
    }  # fmt: skip
    found = []
    for row in conn.execute(
        "SELECT m.id, m.statement, m.topic, m.workspace_id, m.opened_at, m.updated_at"
        " FROM misconceptions m JOIN workspaces w ON w.id = m.workspace_id"
        " WHERE m.owner_id = ? AND m.state IN ('open', 'repairing') AND w.personal = 0"
        " AND w.archived_at IS NULL ORDER BY m.opened_at",
        (ctx.owner_id,),
    ):
        opened = (row["opened_at"] or row["updated_at"])[:10]
        if opened > cutoff or f"misconception:{row['id']}" in touched:
            continue
        found.append(
            {
                "key": f"slipping:misconception:{row['id']}",
                "kind": "slipping",
                "category": f"misconception:{row['id']}",
                "count": 1,
                "items": 1,
                "label": row["statement"],
                "topic": row["topic"] or "",
                "workspace_id": row["workspace_id"],
                "since": opened,
                "refs": [{"kind": "misconception", "id": row["id"]}],
                "item_ids": [],
                "latest": "",
                "quotes": [],
                "sources": ["misconception"],
                "touched_today": 0,
            }
        )
    overdue = conn.execute(
        "SELECT i.id, i.workspace_id FROM recall_items i JOIN workspaces w ON w.id = i.workspace_id"
        " WHERE i.owner_id = ? AND i.state = 'active' AND i.personal = 0 AND w.personal = 0"
        " AND w.archived_at IS NULL AND i.retired_at IS NULL AND i.due_on IS NOT NULL"
        " AND i.due_on <= ? ORDER BY i.due_on",
        (ctx.owner_id, cutoff),
    ).fetchall()
    if overdue:
        found.append(
            {
                "key": "slipping:recall",
                "kind": "slipping",
                "category": "recall:overdue",
                "count": len(overdue),
                "items": len(overdue),
                "label": f"{len(overdue)} recall question{'s' * (len(overdue) > 1)} more than"
                " a week overdue",
                "topic": "",
                "workspace_id": _most([dict(r) for r in overdue], "workspace_id"),
                "since": cutoff,
                "refs": [{"kind": "recall_item", "id": r["id"]} for r in overdue[:12]],
                "item_ids": [],
                "latest": "",
                "quotes": [],
                "sources": ["recall"],
                "touched_today": 0,
            }
        )
    return found


def category_label(category: str, group: list[dict]) -> str:
    """What the category means, in words for the owner."""
    if category in HABITS:
        return HABITS[category]
    head, _, rest = category.partition(":")
    if head == "dsa":
        kind, _, name = rest.partition(":")
        if kind == "flag":
            return FLAG_TEXT.get(name, name.replace("_", " "))
        if kind == "check":
            return CHECK_TEXT.get(name, name)
        if kind == "skip":
            return SKIP_TEXT.get(name, "skipped a step")
        if kind == "help":
            return (
                "needed a pointer or more for the approach"
                if name == "approach"
                else ("needed to be shown where the code goes wrong")
            )
    if head == "interview":
        return f"scored 1 or 2 for {rest.replace('_', ' ')} in interviews"
    if head == "recall":
        return f"forgot {group[0]['label'].removeprefix('the recall question ')} twice running"
    if head == "lab":
        return f"predictions in the {group[0]['topic']} lab were off"
    if head == "misconception":
        return _statement(group)
    return category


def _statement(group: list[dict]) -> str:
    for e in group:
        if e["source"] in ("exercise", "misconception"):
            return e["label"].removeprefix("the exercise on ").removeprefix("the mistake ")
    return "the same mistake you confirmed earlier"


def _most(group: list[dict], field: str):
    counts: dict = {}
    for e in group:
        counts[e[field]] = counts.get(e[field], 0) + 1
    return max(counts, key=lambda k: (counts[k], str(k))) if counts else None
