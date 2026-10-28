"""Heading-aware text extraction for HTML, Markdown, and plain text, and chunking.

Extraction keeps a document's own structure: each heading starts a section whose
location ID is the heading's anchor (or a slug of its text), so a citation can point
back to the place it came from. Code blocks keep their line breaks; tables become one
line per row; navigation, scripts, styles, and forms are left out. Everything a source
says is kept as text to read, never as an instruction.
"""

from __future__ import annotations

import re
import unicodedata

from bs4 import BeautifulSoup, NavigableString, Tag

from assistant.core.contracts import DomainError
from assistant.sources.models import Chunk, ExtractedSection

CHUNK_CHARS = 2000
OVERLAP_CHARS = 200
_SKIP = {
    "script", "style", "noscript", "template", "nav", "form", "button", "select",
    "textarea", "iframe", "object", "embed", "svg", "canvas", "head", "title",
}  # fmt: skip
_BLOCK = {
    "p", "div", "section", "article", "main", "header", "footer", "aside", "blockquote",
    "ul", "ol", "dl", "dt", "dd", "figure", "figcaption", "details", "summary", "hr",
    "address", "center", "body", "html",
}  # fmt: skip
_HEADING = re.compile(r"^h[1-6]$")


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def slug(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(c for c in folded if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:80]


PATH_SEPARATOR = " › "
MAX_HEADING = 300


def heading_path(parents: list[str], text: str) -> str:
    """A heading with the headings above it, "Sharding › Shard key › Hot spots", so a chunk
    says where it sits. Long paths keep their nearest headings."""
    parts = [*parents, text]
    while len(parts) > 1 and len(PATH_SEPARATOR.join(parts)) > MAX_HEADING:
        parts.pop(0)
    return PATH_SEPARATOR.join(parts)[:MAX_HEADING]


def own_heading(heading: str) -> str:
    """The last part of a heading path: the section's own heading."""
    return heading.rsplit(PATH_SEPARATOR, 1)[-1]


class _Sections:
    """Collects blocks under the heading they appear beneath."""

    def __init__(self, title: str) -> None:
        self.sections: list[tuple[str, str, list[str]]] = [("top", title, [])]
        self.used: set[str] = {"top"}
        self.inline: list[str] = []
        self.stack: list[tuple[int, str]] = []  # (level, text) of the open headings

    def heading(self, text: str, anchor: str | None, level: int = 1) -> None:
        self.flush()
        base = anchor or slug(text) or "section"
        location, n = base, 2
        while location in self.used:
            location, n = f"{base}-{n}", n + 1
        self.used.add(location)
        while self.stack and self.stack[-1][0] >= level:
            self.stack.pop()
        path = heading_path([t for _, t in self.stack], text)
        self.stack.append((level, text))
        self.sections.append((location, path, []))

    def add(self, text: str) -> None:
        self.inline.append(text)

    def block(self, text: str) -> None:
        self.flush()
        if text.strip():
            self.sections[-1][2].append(text)

    def flush(self) -> None:
        text = " ".join("".join(self.inline).split())
        self.inline.clear()
        if text:
            self.sections[-1][2].append(text)

    def result(self) -> list[ExtractedSection]:
        self.flush()
        return [
            ExtractedSection(location_id=loc, heading=heading, text="\n\n".join(blocks))
            for loc, heading, blocks in self.sections
            if blocks or loc != "top"
        ]


def extract_html(data: bytes, *, web: bool = False) -> list[ExtractedSection]:
    """Sections of an HTML document. With `web`, only the page's main content (sources/web.py)
    is read when it can be found, so menus, sidebars and comments stay out."""
    if web:
        from assistant.sources.web import main_content

        data = main_content(data) or data
    soup = BeautifulSoup(_decode(data), "html5lib")
    title_tag = soup.find("title")
    title = " ".join(title_tag.get_text().split()) if title_tag else ""
    sections = _Sections(title)

    def walk(node: Tag) -> None:
        for child in node.children:
            walk_one(child)

    def walk_one(child) -> None:
        if isinstance(child, NavigableString):
            if type(child) is NavigableString:  # not a comment, doctype, or CDATA
                sections.add(str(child))
            return
        if not isinstance(child, Tag):
            return
        name = child.name.lower()
        if name in _SKIP:
            return
        if _HEADING.match(name):
            # Malformed pages can leave blocks inside an unclosed heading: the heading
            # is its inline text, and any blocks inside it are content beneath it.
            blocks = [c for c in child.children if isinstance(c, Tag) and _is_block(c)]
            inline = [c for c in child.children if not any(c is b for b in blocks)]
            text = " ".join(
                " ".join(c.get_text(" ") if isinstance(c, Tag) else str(c) for c in inline
                         if not isinstance(c, Tag) or c.name.lower() not in _SKIP).split()
            )  # fmt: skip
            if text:
                sections.heading(
                    text[:MAX_HEADING], child.get("id") or _inner_anchor(inline), int(name[1])
                )
            for block in blocks:
                walk_one(block)
        elif name == "pre":
            sections.block(child.get_text().strip("\n"))
        elif name == "table":
            rows = []
            for row in child.find_all("tr"):
                cells = [" ".join(c.get_text(" ").split()) for c in row.find_all(["th", "td"])]
                if any(cells):
                    rows.append(" | ".join(cells))
            sections.block("\n".join(rows))
        elif name == "li":
            sections.flush()
            sections.add("- ")
            walk(child)
            sections.flush()
        elif name == "br":
            sections.flush()
        elif name in _BLOCK:
            sections.flush()
            walk(child)
            sections.flush()
        else:
            walk(child)

    walk(soup.body or soup)
    return _finish(sections.result())


def _is_block(tag: Tag) -> bool:
    name = tag.name.lower()
    return name in _BLOCK or name in {"pre", "table", "li"} or bool(_HEADING.match(name))


def _inner_anchor(inline: list) -> str | None:
    """An anchor inside the heading's own text, such as <h2><a id="x">Title</a></h2>."""
    for node in inline:
        if isinstance(node, Tag):
            anchor = node if node.get("id") else node.find(id=True)
            if anchor is not None:
                return anchor.get("id")
    return None


def extract_markdown(data: bytes) -> list[ExtractedSection]:
    sections = _Sections("")
    lines = _decode(data).replace("\r\n", "\n").split("\n")
    paragraph: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```") or line.startswith("~~~"):
            fence = line[:3]
            sections.block("\n".join(paragraph))
            paragraph = []
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith(fence):
                code.append(lines[i])
                i += 1
            sections.block("\n".join(code))
        elif heading := re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line):
            sections.block("\n".join(paragraph))
            paragraph = []
            sections.heading(heading.group(2)[:MAX_HEADING], None, len(heading.group(1)))
        elif not line.strip():
            sections.block("\n".join(paragraph))
            paragraph = []
        else:
            paragraph.append(line.rstrip())
        i += 1
    sections.block("\n".join(paragraph))
    return _finish(sections.result())


def extract_text(data: bytes) -> list[ExtractedSection]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", _decode(data)) if p.strip()]
    return _finish([ExtractedSection("top", "", "\n\n".join(paragraphs))] if paragraphs else [])


def _decode(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return _normalize(text)


def _finish(sections: list[ExtractedSection]) -> list[ExtractedSection]:
    if not any(s.text.strip() for s in sections):
        raise DomainError("invalid", "This document has no readable text.")
    return sections


def chunk_sections(sections: list[ExtractedSection]) -> list[Chunk]:
    """Chunks of at most 2,000 characters, overlapping by at most 200, never across headings.

    A section's blocks (paragraphs, code, tables) are packed whole where they fit, so a
    code block stays in one chunk with its heading unless it alone is longer than a chunk.
    """
    chunks: list[Chunk] = []
    for section in sections:
        pieces: list[str] = []
        for block in section.text.split("\n\n"):
            pieces.extend(_split(block))
        current = ""
        texts: list[str] = []
        for piece in pieces:
            if current and len(current) + 2 + len(piece) > CHUNK_CHARS:
                texts.append(current)
                tail = current[-OVERLAP_CHARS:]
                tail = tail[tail.find(" ") + 1 :] if " " in tail else ""
                fits = tail and len(tail) + 2 + len(piece) <= CHUNK_CHARS
                current = f"{tail}\n\n{piece}" if fits else piece
            else:
                current = f"{current}\n\n{piece}" if current else piece
        if current.strip():
            texts.append(current)
        for n, text in enumerate(texts):
            location = section.location_id if n == 0 else f"{section.location_id}~{n + 1}"
            chunks.append(Chunk(location, section.heading, text, section.page, len(chunks)))
    return chunks


def _split(block: str) -> list[str]:
    if len(block) <= CHUNK_CHARS:
        return [block] if block.strip() else []
    # Pieces of an oversized block leave room for the previous chunk's overlap.
    size = CHUNK_CHARS - OVERLAP_CHARS - 2
    parts: list[str] = []
    # Code and other line-based text splits on line breaks; prose on sentence ends.
    code = "\n" in block
    units = block.split("\n") if code else re.split(r"(?<=[.!?])\s+", block)
    current = ""
    for unit in units:
        while len(unit) > size:
            parts.append(unit[:size])
            unit = unit[size:]
        joiner = "\n" if code else " "
        if current and len(current) + 1 + len(unit) > size:
            parts.append(current)
            current = unit
        else:
            current = f"{current}{joiner}{unit}" if current else unit
    if current:
        parts.append(current)
    return parts
