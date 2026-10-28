"""Figures and charts for notes, drawn by code from a small description.

The model describes a figure (its kind, nodes, edges and labels); this draws it as SVG, in a
hand-drawn style (wobbly double strokes and a handwriting face) or a clean one. Nothing is a
generated image, so labels are exactly the words given, and a figure costs only the tokens of
its description. Charts are drawn from computed functions or from numbers already checked
against the sources (notes/spec.py).

The SVG travels as a data: image, which the safe reader allows and which cannot run anything.
It carries its own colours for light and dark, since an image cannot read the page's.
"""

from __future__ import annotations

import base64
import html
import math
import random
import zlib
from collections import defaultdict

HAND_FONT = "Noteworthy, 'Bradley Hand', 'Segoe Print', 'Comic Sans MS', cursive"
CLEAN_FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
STYLES = ("hand", "clean")

BOX_W, BOX_H = 132, 54
GAP_X, GAP_Y = 28, 54
PAD = 16


def _palette(font: str) -> str:
    return (
        "<style>"
        f"text{{font-family:{font};fill:#2a4d8f}}"
        ".s{stroke:#2a4d8f;fill:none;stroke-linecap:round;stroke-linejoin:round}"
        ".f{fill:#eef3fb}.m{fill:#5a6b85}"
        "@media (prefers-color-scheme:dark){text{fill:#a9c6ff}.s{stroke:#a9c6ff}"
        ".f{fill:#1b2636}.m{fill:#9aa8bd}}"
        "</style>"
    )


class _Pen:
    """Lines and boxes, wobbly or straight."""

    def __init__(self, style: str, seed: str) -> None:
        self.hand = style == "hand"
        self.random = random.Random(zlib.crc32(seed.encode()))
        self.parts: list[str] = []

    def _j(self, amount: float = 1.8) -> float:
        return self.random.uniform(-amount, amount) if self.hand else 0.0

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = 1.6) -> None:
        if not self.hand:
            self.parts.append(
                f'<path class="s" stroke-width="{width}"'
                f' d="M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}"/>'
            )
            return
        d = ""
        for _ in range(2):
            mx, my = (x1 + x2) / 2 + self._j(2.4), (y1 + y2) / 2 + self._j(2.4)
            d += (
                f"M{x1 + self._j():.1f} {y1 + self._j():.1f} "
                f"Q{mx:.1f} {my:.1f} {x2 + self._j():.1f} {y2 + self._j():.1f} "
            )
        self.parts.append(f'<path class="s" stroke-width="{width}" d="{d.strip()}"/>')

    def box(self, x: float, y: float, w: float, h: float) -> None:
        if not self.hand:
            self.parts.append(
                f'<rect class="s f" stroke-width="1.4" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}"'
                f' height="{h:.1f}" rx="8"/>'
            )
            return
        self.line(x, y, x + w, y)
        self.line(x + w, y, x + w, y + h)
        self.line(x + w, y + h, x, y + h)
        self.line(x, y + h, x, y)

    def arrow(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.line(x1, y1, x2, y2)
        angle, size = math.atan2(y2 - y1, x2 - x1), 9
        for turn in (-0.45, 0.45):
            self.line(
                x2, y2, x2 - size * math.cos(angle + turn), y2 - size * math.sin(angle + turn)
            )

    def text(self, x: float, y: float, value: str, size: int = 15, cls: str = "") -> None:
        css = f' class="{cls}"' if cls else ""
        self.parts.append(
            f'<text{css} x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="middle">'
            f"{html.escape(value)}</text>"
        )


def _wrap(label: str, width: int = 17, lines: int = 2) -> list[str]:
    words, out, current = label.split(), [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > width:
            out.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        out.append(current)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][: width - 1] + "…"
    return out


def _node(pen: _Pen, x: float, y: float, node: dict, font_size: int) -> None:
    pen.box(x, y, BOX_W, BOX_H)
    label = _wrap(node["label"])
    sub = node.get("sub") or ""
    rows = len(label) + (1 if sub else 0)
    top = y + BOX_H / 2 - (rows - 1) * 8 + 5
    for i, line in enumerate(label):
        pen.text(x + BOX_W / 2, top + i * 16, line, font_size)
    if sub:
        pen.text(x + BOX_W / 2, top + len(label) * 16, sub[:24], font_size - 3, "m")


def _levels(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    """Each node's depth from the roots (longest path, cycles broken), in node order."""
    ids = [n["id"] for n in nodes]
    children = defaultdict(list)
    incoming = {i: 0 for i in ids}
    for e in edges:
        if e["from"] in incoming and e["to"] in incoming and e["from"] != e["to"]:
            children[e["from"]].append(e["to"])
            incoming[e["to"]] += 1
    level = {i: 0 for i in ids}
    roots = [i for i in ids if incoming[i] == 0] or ids[:1]
    for root in roots:
        stack, seen = [(root, 0)], set()
        while stack:
            node, depth = stack.pop()
            if (node, depth) in seen or depth > len(ids):
                continue
            seen.add((node, depth))
            level[node] = max(level[node], depth)
            stack.extend((child, depth + 1) for child in children[node])
    return level


def figure_svg(block: dict, style: str = "hand") -> str:
    kind = block["variant"]
    nodes = block["nodes"][:12]
    edges = block["edges"]
    pen = _Pen(style, block["title"] + "|".join(n["label"] for n in nodes))
    size = 15 if style == "hand" else 13
    places: dict[str, tuple[float, float]] = {}
    if kind == "layers":
        width = BOX_W * 3
        for i, node in enumerate(nodes):
            y = PAD + i * (BOX_H + 10)
            pen.box(PAD, y, width, BOX_H)
            pen.text(PAD + width / 2, y + BOX_H / 2 + 5, node["label"][:48], size)
            if node.get("sub"):
                pen.text(PAD + width / 2, y + BOX_H / 2 + 21, node["sub"][:40], size - 3, "m")
        w, h = width + 2 * PAD, PAD * 2 + len(nodes) * (BOX_H + 10)
    elif kind == "timeline":
        span = max(len(nodes) - 1, 1)
        w = max(560, len(nodes) * (BOX_W + 10))
        h = 150
        pen.line(PAD, 60, w - PAD, 60, 2)
        for i, node in enumerate(nodes):
            x = PAD + (w - 2 * PAD) * i / span if len(nodes) > 1 else w / 2
            pen.line(x, 52, x, 68, 2)
            for j, line in enumerate(_wrap(node["label"], 16)):
                pen.text(x, 92 + j * 16, line, size)
            if node.get("sub"):
                pen.text(x, 40, node["sub"][:22], size - 3, "m")
    elif kind == "cycle":
        n = len(nodes)
        radius = max(90, n * 34)
        cx = cy = radius + BOX_W / 2 + PAD
        for i, node in enumerate(nodes):
            angle = -math.pi / 2 + 2 * math.pi * i / n
            x, y = (
                cx + radius * math.cos(angle) - BOX_W / 2,
                cy + radius * math.sin(angle) - BOX_H / 2,
            )
            places[node["id"]] = (x, y)
            _node(pen, x, y, node, size)
        pairs = [(e["from"], e["to"]) for e in edges] or [
            (nodes[i]["id"], nodes[(i + 1) % n]["id"]) for i in range(n)
        ]
        for a, b in pairs:
            if a in places and b in places:
                _connect(pen, places[a], places[b])
        w = h = 2 * cy
    else:  # flow and tree: levels from the edges, top to bottom
        level = _levels(nodes, edges)
        rows: dict[int, list[dict]] = defaultdict(list)
        for node in nodes:
            rows[level[node["id"]]].append(node)
        widest = max(len(r) for r in rows.values())
        w = PAD * 2 + widest * BOX_W + (widest - 1) * GAP_X
        for depth, row in sorted(rows.items()):
            row_w = len(row) * BOX_W + (len(row) - 1) * GAP_X
            left = (w - row_w) / 2
            for i, node in enumerate(row):
                x, y = left + i * (BOX_W + GAP_X), PAD + depth * (BOX_H + GAP_Y)
                places[node["id"]] = (x, y)
                _node(pen, x, y, node, size)
        for edge in edges:
            if edge["from"] in places and edge["to"] in places:
                _connect(pen, places[edge["from"]], places[edge["to"]], edge.get("label", ""))
        h = PAD * 2 + (max(rows) + 1) * (BOX_H + GAP_Y) - GAP_Y
    return _svg(pen, w, h, style)


def _connect(pen: _Pen, a: tuple, b: tuple, label: str = "") -> None:
    ax, ay = a[0] + BOX_W / 2, a[1] + BOX_H / 2
    bx, by = b[0] + BOX_W / 2, b[1] + BOX_H / 2
    dx, dy = bx - ax, by - ay
    if abs(dy) * BOX_W >= abs(dx) * BOX_H:  # leaves through the top or bottom
        sy = 1 if dy > 0 else -1
        start = (ax + dx * (BOX_H / 2) / abs(dy or 1), ay + sy * (BOX_H / 2 + 4))
        end = (bx - dx * (BOX_H / 2) / abs(dy or 1), by - sy * (BOX_H / 2 + 6))
    else:
        sx = 1 if dx > 0 else -1
        start = (ax + sx * (BOX_W / 2 + 4), ay + dy * (BOX_W / 2) / abs(dx or 1))
        end = (bx - sx * (BOX_W / 2 + 6), by - dy * (BOX_W / 2) / abs(dx or 1))
    pen.arrow(*start, *end)
    if label:
        pen.text((start[0] + end[0]) / 2 + 6, (start[1] + end[1]) / 2 - 4, label[:24], 12, "m")


def _svg(pen: _Pen, w: float, h: float, style: str) -> str:
    font = HAND_FONT if style == "hand" else CLEAN_FONT
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}"'
        f' width="{w:.0f}" height="{h:.0f}">{_palette(font)}{"".join(pen.parts)}</svg>'
    )


_GROWTH = {
    "1": lambda n: 1.0,
    "log n": lambda n: math.log2(n) if n > 1 else 0.0,
    "n": lambda n: float(n),
    "n log n": lambda n: n * math.log2(n) if n > 1 else 0.0,
    "n^2": lambda n: float(n * n),
    "2^n": lambda n: float(2**n),
}


def chart_svg(block: dict, style: str = "hand") -> str:
    pen = _Pen(style, block["title"] + block["variant"])
    w, h, left, bottom, top, right = 560, 300, 56, 250, 20, 120
    pen.line(left, top, left, bottom, 1.8)
    pen.line(left, bottom, w - right, bottom, 1.8)
    if block["variant"] == "growth":
        top_n = 16
        # The tallest chosen curve fills the height, so log n and n stay readable together.
        cap = min(256.0, max(max(_GROWTH[name](top_n), 1.0) for name in block["items"]))
        labels: list[float] = []
        for name in block["items"]:
            fn = _GROWTH[name]
            points = []
            for n in range(1, top_n + 1):
                value = min(fn(n), cap)
                x = left + (w - right - left) * (n - 1) / (top_n - 1)
                y = bottom - (bottom - top) * value / cap
                points.append((x, y))
            for a, b in zip(points, points[1:], strict=False):
                pen.line(*a, *b, 1.8)
            lx, ly = points[-1]
            ly = max(ly, top + 10) + 4
            while any(abs(ly - other) < 15 for other in labels):
                ly += 15  # curves that end close together get their labels stacked
            labels.append(ly)
            pen.text(min(lx + 40, w - 30), ly, f"O({name})", 13)
        pen.text((left + w - right) / 2, bottom + 30, "input size n", 13, "m")
    else:
        rows = [(r[0], float(r[1].replace(",", ""))) for r in block["rows"] if len(r) > 1]
        most = max((v for _, v in rows), default=1.0) or 1.0
        bar = (w - right - left) / max(len(rows), 1)
        for i, (label, value) in enumerate(rows):
            x = left + i * bar + bar * 0.15
            bh = (bottom - top) * value / most
            pen.box(x, bottom - bh, bar * 0.7, bh)
            pen.text(x + bar * 0.35, bottom - bh - 6, f"{value:g}", 13)
            pen.text(x + bar * 0.35, bottom + 18, label[:14], 12, "m")
    return _svg(pen, w, h, style)


def data_uri(svg: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def alt_text(block: dict) -> str:
    labels = ", ".join(n["label"] for n in block["nodes"])
    title = block["title"] or "Figure"
    if block["type"] == "chart":
        what = ", ".join(block["items"]) or ", ".join(r[0] for r in block["rows"] if r)
        return f"Chart: {title} ({what})"
    return f"{title}: {labels}" if labels else title
