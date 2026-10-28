"""A note's structured form drawn as HTML the safe reader shows (library/preview.py).

Everything the model wrote is escaped first; only the marks the spec defines become markup:
highlights, citations, bold and code inline, and per block a paragraph, list, table, figure,
sticky note, margin remark, analogy, worked example, check, or bookmark. The classes used here
are the ones the reader's allowlist keeps and its stylesheet draws, so a note looks the same
in the app, in a downloaded page, and in print.
"""

from __future__ import annotations

import html
import re

from assistant.notes import sketch
from assistant.notes.spec import CITE

STICKY_TITLES = {"trap": "Watch out", "tip": "Tip", "aha": "Aha", "disagree": "Sources differ"}
LEVELS = {"simple": "Simple case", "realistic": "Realistic case", "tricky": "Tricky case"}
CHECK_KINDS = {"recall": "Check yourself", "predict": "Predict first", "why": "Why does this work?"}
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_CODE = re.compile(r"`([^`]+)`")
_MARK = re.compile(r"\[\[(key|def|trap):\s*(.+?)\]\]")


class Citations:
    """Numbers citations in order of first use, and lists the points they stand for."""

    def __init__(self, points: dict[str, dict], key: list[str] | None = None) -> None:
        self.points = points
        self.order: list[str] = []
        self.key = key  # answers collected for an answer key (the printed form), or None

    def number(self, pid: str) -> int | None:
        if pid not in self.points:
            return None
        if pid not in self.order:
            self.order.append(pid)
        return self.order.index(pid) + 1


def inline(text: str, cites: Citations) -> str:
    out = html.escape(text, quote=False)
    out = _CODE.sub(r"<code>\1</code>", out)
    out = _BOLD.sub(r"<strong>\1</strong>", out)
    out = _MARK.sub(lambda m: f'<mark class="hl-{m.group(1)}">{m.group(2)}</mark>', out)

    def cite(match: re.Match) -> str:
        n = cites.number(match.group(1))
        return f'<sup class="cite"><a href="#src-{n}">{n}</a></sup>' if n else ""

    return CITE.sub(cite, out)


def _doodle(name: str) -> str:
    """A small hand-drawn icon from a fixed set; the model places them, it never draws one."""
    shapes = {
        "trap": '<path d="M12 3 L22 20 L2 20 Z" /><path d="M12 9 L12 14" />'
        '<circle cx="12" cy="17" r="0.6"/>',
        "tip": '<circle cx="12" cy="10" r="6"/><path d="M9 17 L15 17 M10 20 L14 20"/>',
        "aha": '<path d="M12 2 L14 9 L21 9 L15 13 L17 21 L12 16 L7 21 L9 13 L3 9 L10 9 Z"/>',
        "disagree": '<path d="M4 6 L20 6 M4 12 L14 12 M4 18 L20 18"/>'
        '<path d="M17 10 L21 14 M21 10 L17 14"/>',
        "bookmark": '<path d="M6 3 L18 3 L18 21 L12 16 L6 21 Z"/>',
        "check": '<circle cx="12" cy="12" r="9"/>'
        '<path d="M9.5 9.5 a2.5 2.5 0 1 1 3 2.4 L12 14" /><circle cx="12" cy="17" r="0.6"/>',
    }
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">'
        "<style>g{stroke:#8a5a00;fill:none;stroke-width:1.6;stroke-linecap:round;"
        "stroke-linejoin:round}@media (prefers-color-scheme:dark){g{stroke:#f3c86b}}</style>"
        f"<g>{shapes.get(name, shapes['tip'])}</g></svg>"
    )
    return f'<img class="doodle" src="{sketch.data_uri(svg)}" alt="" width="20" height="20">'


def block_html(block: dict, cites: Citations, style: str) -> str:
    kind = block["type"]
    text = inline(block["text"], cites)
    title = inline(block["title"], cites)
    items = [inline(item, cites) for item in block["items"]]
    if kind == "para":
        return f"<p>{text}</p>"
    if kind == "list":
        return "<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>"
    if kind == "code":
        return f"<pre><code>{html.escape(block['text'], quote=False)}</code></pre>"
    if kind in ("table", "compare"):
        rows = block["rows"]
        head = "".join(f"<th>{inline(c, cites)}</th>" for c in rows[0])
        body = "".join(
            "<tr>" + "".join(f"<td>{inline(c, cites)}</td>" for c in row) + "</tr>"
            for row in rows[1:]
        )
        caption = f"<caption>{title}</caption>" if title else ""
        cls = ' class="compare"' if kind == "compare" else ""
        return f"<table{cls}>{caption}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    if kind in ("figure", "chart"):
        svg = (
            sketch.figure_svg(block, style) if kind == "figure" else sketch.chart_svg(block, style)
        )
        alt = html.escape(sketch.alt_text(block))
        caption = text or title
        cap = f"<figcaption>{caption}</figcaption>" if caption else ""
        return (
            f'<figure class="sketch"><img src="{sketch.data_uri(svg)}" alt="{alt}">{cap}</figure>'
        )
    if kind == "sticky":
        tone = block["variant"] if block["variant"] in STICKY_TITLES else "tip"
        heading = title or STICKY_TITLES[tone]
        return (
            f'<aside class="sticky sticky-{tone}"><p class="sticky-title">{_doodle(tone)}'
            f"<strong>{heading}</strong></p><p>{text}</p></aside>"
        )
    if kind == "margin":
        return f'<aside class="margin"><p>{text}</p></aside>'
    if kind == "analogy":
        label = title or "Analogy"
        return f'<aside class="analogy"><p class="label">{label}</p><p>{text}</p></aside>'
    if kind == "example":
        level = LEVELS.get(block["variant"], "Example")
        heading = f"{level}: {title}" if title else level
        steps = "".join(f"<li>{i}</li>" for i in items)
        return f'<div class="example"><p class="label">{heading}</p><ol>{steps}</ol></div>'
    if kind == "check":
        label = CHECK_KINDS.get(block["variant"], "Check yourself")
        if cites.key is not None:
            # On paper the answer goes to the key at the end, with room to write first.
            cites.key.append(inline(block["answer"], cites))
            n = len(cites.key)
            return (
                f'<div class="check-print"><p><span class="label">{label} · Q{n}</span>'
                f' {text}</p><div class="answer-lines"></div></div>'
            )
        return (
            f'<details class="check"><summary>{_doodle("check")}<span class="label">{label}'
            f"</span> {text}</summary><p>{inline(block['answer'], cites)}</p></details>"
        )
    if kind == "bookmark":
        return (
            f'<aside class="bookmark"><p>{_doodle("bookmark")}<strong>Come back to this</strong>'
            f" {text}</p></aside>"
        )
    return f"<p>{text}</p>"


def _marks_used(spec: dict) -> bool:
    for section in spec["sections"]:
        for block in section["blocks"]:
            if _MARK.search(" ".join([block["text"], *block["items"]])):
                return True
    return False


def render(
    spec: dict, points: dict[str, dict], report: dict, style: str = "hand", printed: bool = False
) -> str:
    """The note's HTML: head, contents, sections, the learning tail, sources, and what was
    left out. `printed` lays it out for paper: checks leave room to answer and their answers
    move to a key at the end; interview answers and flashcards are shown open."""
    cites = Citations(points, [] if printed else None)
    out: list[str] = ['<header class="note-head">']
    if _marks_used(spec):
        out.append(
            '<p class="legend"><mark class="hl-key">must remember</mark>'
            ' <mark class="hl-def">definition</mark> <mark class="hl-trap">trap</mark></p>'
        )
    meta = [f"{spec['minutes']} min read", spec["difficulty"]]
    if spec.get("builds_on"):
        meta.append("builds on " + ", ".join(spec["builds_on"]))
    out.append(f'<p class="note-meta">{html.escape(" · ".join(meta))}</p>')
    if spec.get("hook"):
        out.append(f'<p class="hook">{inline(spec["hook"], cites)}</p>')
    out.append(f'<p class="summary">{inline(spec["summary"], cites)}</p>')
    if spec.get("mental_model"):
        out.append(
            '<aside class="mental-model"><p class="label">Mental model</p>'
            f"<p>{inline(spec['mental_model'], cites)}</p></aside>"
        )
    out.append("</header>")
    anchors = [f"s-{i}" for i in range(1, len(spec["sections"]) + 1)]
    tail = [("in-the-interview", "In the interview", spec.get("interview")),
            ("quick-revision", "Quick revision", spec.get("thirty_seconds")),
            ("flashcards", "Flashcards", spec.get("flashcards")),
            ("glossary", "Glossary", spec.get("glossary"))]  # fmt: skip
    toc = [
        f'<li><a href="#{a}">{html.escape(s["heading"])}</a></li>'
        for a, s in zip(anchors, spec["sections"], strict=True)
    ] + [f'<li class="util"><a href="#{a}">{t}</a></li>' for a, t, present in tail if present]
    out.append(
        '<nav class="note-toc"><p class="label">On this page</p><ol>' + "".join(toc) + "</ol></nav>"
    )
    for anchor, section in zip(anchors, spec["sections"], strict=True):
        out.append(f'<section id="{anchor}"><h2>{html.escape(section["heading"])}</h2>')
        out.extend(block_html(b, cites, style) for b in section["blocks"])
        out.append("</section>")
    for item in spec.get("disagreements", []):
        block = {"type": "sticky", "variant": "disagree", "title": "", "items": [], "rows": [],
                 "answer": "", "nodes": [], "edges": [],
                 "text": item["note"] + "".join(f" [^{p}]" for p in item["point_ids"])}  # fmt: skip
        out.append(block_html(block, cites, style))
    if spec.get("interview"):
        out.append('<section id="in-the-interview"><h2>In the interview</h2>')
        for qa in spec["interview"]:
            out.append(
                f'<details class="qa"><summary>{inline(qa["question"], cites)}</summary>'
                f"<p>{inline(qa['answer'], cites)}</p></details>"
            )
        out.append("</section>")
    if spec.get("thirty_seconds"):
        out.append('<section id="quick-revision"><h2>Quick revision</h2>')
        out.append(
            '<p class="label">The 30-second version</p>'
            f'<p class="thirty">{inline(spec["thirty_seconds"], cites)}</p>'
        )
        if spec.get("revision_points"):
            out.append(
                '<p class="label">The night before</p><ul class="revision">'
                + "".join(f"<li>{inline(p, cites)}</li>" for p in spec["revision_points"])
                + "</ul>"
            )
        out.append("</section>")
    if spec.get("flashcards"):
        out.append('<section id="flashcards"><h2>Flashcards</h2>')
        out.extend(
            f'<details class="card"><summary>{inline(c["front"], cites)}</summary>'
            f"<p>{inline(c['back'], cites)}</p></details>"
            for c in spec["flashcards"]
        )
        out.append("</section>")
    if spec.get("glossary"):
        out.append('<section id="glossary"><h2>Glossary</h2><dl>')
        out.extend(
            f"<dt>{html.escape(g['term'])}</dt><dd>{inline(g['meaning'], cites)}</dd>"
            for g in spec["glossary"]
        )
        out.append("</dl></section>")
    if cites.key:
        out.append(
            '<section class="answer-key" id="answer-key"><h2>Answer key</h2><ol>'
            + "".join(f"<li>{answer}</li>" for answer in cites.key)
            + "</ol></section>"
        )
    out.append(_sources(cites))
    out.append(_footer(spec, report))
    page = "\n".join(out)
    if printed:
        page = page.replace('<details class="qa">', '<details class="qa" open>')
        page = page.replace('<details class="card">', '<details class="card" open>')
    return page


def _sources(cites: Citations) -> str:
    if not cites.order:
        return ""
    items = []
    for n, pid in enumerate(cites.order, start=1):
        point = cites.points[pid]
        where = " · ".join(p for p in (point.get("title"), point.get("heading")) if p)
        page = f", page {point['page']}" if point.get("page") else ""
        items.append(
            f'<li id="src-{n}"><span class="src-where">{html.escape(where)}{page}</span>'
            f" <q>{html.escape(point['quote'])}</q></li>"
        )
    return (
        '<section id="sources"><h2>Sources</h2><ol class="sources">'
        + "".join(items)
        + "</ol></section>"
    )


def _footer(spec: dict, report: dict) -> str:
    parts = ['<footer class="note-footer">']
    if spec.get("made_by") == "extractive":
        parts.append(
            "<p><em>Made without a model: the sources' own sentences, arranged by their"
            " headings. Connect a model for a teacher-written note.</em></p>"
        )
    else:
        parts.append(
            "<p><em>Every cited point is quoted word for word from your sources. Explanations,"
            " analogies and examples may add general knowledge.</em></p>"
        )
    left = report.get("left_out", [])
    if left:
        parts.append('<p class="label">What this note leaves out</p><ul>')
        parts.extend(
            f'<li>{html.escape(item["claim"])} <span class="src-where">'
            f"({html.escape(item['where'])})</span></li>"
            for item in left[:6]
        )
        parts.append("</ul>")
    known = report.get("known", [])
    if known:
        parts.append('<p class="label">Already in your notes</p><ul>')
        parts.extend(
            f'<li>{html.escape(item["claim"])} <span class="src-where">'
            f"({html.escape(item['where'])})</span></li>"
            for item in known[:6]
        )
        parts.append("</ul>")
    parts.append("</footer>")
    return "".join(parts)
