"""The shape of a note made from sources, and the checks a model's answer must pass.

A note is structured data, not free HTML, so the app draws it (notes/render.py) and every
teacher's mark in it is something the app can check. Shared fields support a hook, a mental
model, sections and optional learning aids. Article mode follows its editorial brief and can
omit the hook, mental model, interview material, revision text, flashcards and glossary.

A section is a list of blocks. Each block has every field (the providers' structured output
wants them all), and its `type` says which ones mean something:

    para      text                          a paragraph
    list      items                         bullet points
    code      text, variant=language        a code block
    table     rows (first row is the header)
    compare   title, rows                   "often confused with": concepts side by side
    figure    title, variant=kind, nodes, edges, text=caption
              kind: flow | tree | layers | cycle | timeline
    chart     title, variant=kind, items or rows, text=caption
              growth: items name functions from GROWTH (the app computes them)
              bar: rows of [label, number]; every number must be in a cited point's quote
    sticky    title, text, variant=tone         tone: trap | tip | aha | disagree
    margin    text                          a short handwritten remark in the margin
    analogy   title, text
    example   title, items=steps, variant=level  level: simple | realistic | tricky
    check     text=question, answer, variant=kind  kind: recall | predict | why
    bookmark  text                          "come back to this": what to revisit and why

Text may carry the teacher's marks inline: [[key:...]] must remember, [[def:...]] a
definition, [[trap:...]] a trap; **bold** and `code`; and [^p12] cites point p12.
"""

from __future__ import annotations

import re

BLOCK_TYPES = (
    "para", "list", "code", "table", "compare", "figure", "chart", "sticky", "margin",
    "analogy", "example", "check", "bookmark",
)  # fmt: skip
FIGURE_KINDS = ("flow", "tree", "layers", "cycle", "timeline")
GROWTH = ("1", "log n", "n", "n log n", "n^2", "2^n")
TONES = ("trap", "tip", "aha", "disagree")
POINT_TYPES = (
    "definition", "fact", "step", "example", "number", "caveat", "code", "comparison", "opinion",
)  # fmt: skip
DIFFICULTY = ("easy", "medium", "hard")

# Per section: marks a teacher uses sparingly, or they stop meaning anything.
MAX_STICKIES = 2
MAX_MARGINS = 2
MAX_HIGHLIGHTS = 6
MAX_FIGURE_NODES = 12

CITE = re.compile(r"\[\^(p\d+)\]")
MARK = re.compile(r"\[\[(key|def|trap):\s*(.+?)\]\]")
NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def _object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _text(limit: int, minimum: int = 1) -> dict:
    return {"type": "string", "minLength": minimum, "maxLength": limit}


def _list(item: dict, most: int, least: int = 0) -> dict:
    return {"type": "array", "items": item, "minItems": least, "maxItems": most}


BLOCK = _object(
    {
        "type": {"type": "string", "enum": list(BLOCK_TYPES)},
        "text": _text(4_000, 0),
        "title": _text(200, 0),
        "answer": _text(1_500, 0),
        "variant": _text(40, 0),
        "items": _list(_text(600), 14),
        "rows": _list(_list(_text(300, 0), 6), 14),
        "nodes": _list(
            _object({"id": _text(20), "label": _text(60), "sub": _text(60, 0)}), MAX_FIGURE_NODES
        ),
        "edges": _list(_object({"from": _text(20), "to": _text(20), "label": _text(40, 0)}), 16),
    }
)
SECTION_BLOCKS = _list(BLOCK, 24, 1)

POINTS = _object(
    {
        "points": _list(
            _object(
                {
                    "location_id": _text(200),
                    "quote": _text(400),
                    "claim": _text(300),
                    "type": {"type": "string", "enum": list(POINT_TYPES)},
                    "importance": {"type": "integer", "minimum": 1, "maximum": 3},
                }
            ),
            40,
        )
    }
)

_OUTLINE_FIELDS = {
    "title": _text(200),
    "summary": _text(300),
    "hook": _text(400, 0),
    "mental_model": _text(400, 0),
    "minutes": {"type": "integer", "minimum": 2, "maximum": 180},
    "difficulty": {"type": "string", "enum": list(DIFFICULTY)},
    "builds_on": _list(_text(80), 6),
}
OUTLINE = _object(
    {
        **_OUTLINE_FIELDS,
        "sections": _list(
            _object(
                {
                    "heading": _text(120),
                    "covers": _text(400),
                    "point_ids": _list(_text(12), 60),
                }
            ),
            10,
            1,
        ),
        "disagreements": _list(
            _object({"point_ids": _list(_text(12), 6, 2), "note": _text(300)}), 5
        ),
    }
)
SECTION = _object({"blocks": SECTION_BLOCKS})
_FINISH_FIELDS = {
    "interview": _list(_object({"question": _text(300), "answer": _text(1_200)}), 6),
    "thirty_seconds": _text(600, 0),
    "revision_points": _list(_text(300), 10),
    "flashcards": _list(_object({"front": _text(300), "back": _text(600)}), 12),
    "glossary": _list(_object({"term": _text(80), "meaning": _text(300)}), 15),
}
FINISH = _object(_FINISH_FIELDS)
# A short source in one call: the outline, every section written, and the finish.
COMPOSE = _object(
    {
        **_OUTLINE_FIELDS,
        "sections": _list(
            _object(
                {"heading": _text(120), "point_ids": _list(_text(12), 60), "blocks": SECTION_BLOCKS}
            ),
            8,
            1,
        ),
        **_FINISH_FIELDS,
    }
)

SCHEMAS = {
    "note_points": POINTS,
    "notes_outline": OUTLINE,
    "notes_section": SECTION,
    "notes_finish": FINISH,
    "notes_compose": COMPOSE,
}


def squash(text: str) -> str:
    """Whitespace, quote marks and dashes made uniform, for comparing a quote with its text."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"')
    text = text.replace("”", '"').replace("–", "-").replace("—", "-")
    text = text.replace("­", "")
    return " ".join(text.split()).lower()


def quote_found(quote: str, text: str) -> bool:
    return bool(quote.strip()) and squash(quote) in squash(text)


def points_problems(data: dict, inputs: dict) -> list[str]:
    """Each point names a section it was given and quotes it word for word."""
    sections: dict[str, str] = inputs.get("sections", {})
    problems = []
    for i, point in enumerate(data["points"]):
        text = sections.get(point["location_id"])
        if text is None:
            problems.append(f"points[{i}] names a location that was not given")
        elif not quote_found(point["quote"], text):
            problems.append(f"points[{i}] quote is not word for word in its section")
    return problems


def outline_problems(data: dict, inputs: dict) -> list[str]:
    known = set(inputs.get("point_ids", []))
    problems, placed = [], {}
    for s, section in enumerate(data["sections"]):
        for pid in section["point_ids"]:
            if pid not in known:
                problems.append(f"sections[{s}] names point {pid}, which was not given")
            elif pid in placed and placed[pid] != s:
                problems.append(f"point {pid} is in two sections")
            placed[pid] = s
    for d, item in enumerate(data["disagreements"]):
        for pid in item["point_ids"]:
            if pid not in known:
                problems.append(f"disagreements[{d}] names point {pid}, which was not given")
    return problems


def blocks_problems(
    blocks: list[dict], allowed: set[str], quotes: dict[str, str], where: str,
    *, require_check: bool = True,
):
    """Citations resolve to the given points, figures are drawable, chart numbers come from
    the sources, and the teacher's marks stay sparing."""
    problems: list[str] = []
    stickies = margins = highlights = checks = 0
    for b, block in enumerate(blocks):
        at = f"{where}blocks[{b}]"
        texts = [block["text"], block["title"], block["answer"], *block["items"]]
        texts += [cell for row in block["rows"] for cell in row]
        for text in texts:
            for pid in CITE.findall(text):
                if pid not in allowed:
                    problems.append(f"{at} cites {pid}, which is not one of this section's points")
            highlights += len(MARK.findall(text))
        kind = block["type"]
        if kind == "sticky":
            stickies += 1
            if block["variant"] not in TONES:
                problems.append(f"{at} sticky tone must be one of {list(TONES)}")
        elif kind == "margin":
            margins += 1
            if len(block["text"]) > 160:
                problems.append(f"{at} a margin note is a short remark (160 characters at most)")
        elif kind == "check":
            checks += 1
            if not block["text"].strip() or not block["answer"].strip():
                problems.append(f"{at} a check needs a question (text) and an answer")
        elif kind == "figure":
            problems += _figure_problems(block, at)
        elif kind == "chart":
            problems += _chart_problems(block, at, quotes)
        elif kind in ("table", "compare") and len(block["rows"]) < 2:
            problems.append(f"{at} a table needs a header row and at least one row")
        elif kind in ("list", "example") and not block["items"]:
            problems.append(f"{at} needs items")
        elif kind in ("para", "code", "analogy", "bookmark") and not block["text"].strip():
            problems.append(f"{at} needs text")
    if stickies > MAX_STICKIES:
        problems.append(f"{where}at most {MAX_STICKIES} sticky notes per section")
    if margins > MAX_MARGINS:
        problems.append(f"{where}at most {MAX_MARGINS} margin notes per section")
    if highlights > MAX_HIGHLIGHTS:
        problems.append(f"{where}at most {MAX_HIGHLIGHTS} highlights per section")
    if not checks and require_check:
        problems.append(f"{where}each section ends with at least one check block")
    return problems


def _figure_problems(block: dict, at: str) -> list[str]:
    problems = []
    if block["variant"] not in FIGURE_KINDS:
        problems.append(f"{at} figure kind must be one of {list(FIGURE_KINDS)}")
    ids = [n["id"] for n in block["nodes"]]
    if len(ids) < 2:
        problems.append(f"{at} a figure needs at least two nodes")
    if len(set(ids)) != len(ids):
        problems.append(f"{at} figure node ids must be unique")
    for edge in block["edges"]:
        if edge["from"] not in ids or edge["to"] not in ids:
            problems.append(f"{at} an edge joins a node that is not in the figure")
    return problems


def _chart_problems(block: dict, at: str, quotes: dict[str, str]) -> list[str]:
    kind = block["variant"]
    if kind == "growth":
        bad = [f for f in block["items"] if f not in GROWTH]
        if not block["items"] or bad:
            return [f"{at} growth charts name functions from {list(GROWTH)}"]
        return []
    if kind != "bar":
        return [f"{at} chart kind must be growth or bar"]
    cited = CITE.findall(" ".join([block["text"], block["title"]]))
    source_text = " ".join(quotes.get(pid, "") for pid in cited)
    numbers = set(NUMBER.findall(source_text.replace(",", "")))
    problems = []
    if not block["rows"]:
        problems.append(f"{at} a bar chart needs rows of [label, number]")
    for r, row in enumerate(block["rows"]):
        value = row[1].replace(",", "") if len(row) > 1 else ""
        if not NUMBER.fullmatch(value.strip()):
            problems.append(f"{at} rows[{r}] needs a number")
        elif value.strip() not in numbers:
            problems.append(
                f"{at} rows[{r}] number {value.strip()} is not in a cited point's quote"
            )
    return problems


def section_problems(data: dict, inputs: dict) -> list[str]:
    allowed = set(inputs.get("point_ids", []))
    return blocks_problems(
        data["blocks"], allowed, inputs.get("quotes", {}), "",
        require_check=not inputs.get("adaptive", False),
    )


def compose_problems(data: dict, inputs: dict) -> list[str]:
    known = set(inputs.get("point_ids", []))
    problems = []
    for s, section in enumerate(data["sections"]):
        for pid in section["point_ids"]:
            if pid not in known:
                problems.append(f"sections[{s}] names point {pid}, which was not given")
        problems += blocks_problems(
            section["blocks"], known, inputs.get("quotes", {}), f"sections[{s}].",
            require_check=not inputs.get("adaptive", False),
        )
    return problems


def problems(name: str, data: dict, inputs: dict) -> list[str]:
    if name == "note_points":
        return points_problems(data, inputs)
    if name == "notes_outline":
        return outline_problems(data, inputs)
    if name == "notes_section":
        return section_problems(data, inputs)
    if name == "notes_compose":
        return compose_problems(data, inputs)
    return []
