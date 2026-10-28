"""PDF text with its structure: real headings, clean paragraphs, and the page each part is on.

A PDF has no headings or paragraphs, only positioned words. This reads them back:

- Lines are rebuilt from words, with their font size, boldness and position.
- Lines repeated in the top or bottom margin of most pages (running heads, page numbers,
  footers) are dropped, and so is a lone page number.
- Headings come from the PDF's own outline (bookmarks) when it has one; otherwise from lines
  set larger than the body text, or short bold lines standing alone. Their sizes give levels.
- Lines join into paragraphs; a word hyphenated at a line end is rejoined, and a paragraph
  cut by a page break continues on the next page. Monospaced lines stay a code block.
- A section that runs over several pages is split at each page, so a citation names the page.

A PDF where no heading can be found is read one section per page, as before. Pages without a
text layer (scans, photos) are read with the Mac's own text recognition when it is installed
(sources/ocr.py); otherwise a fully scanned PDF is refused with a clear message.
"""

from __future__ import annotations

import io
import logging
import re
import statistics
import unicodedata
from dataclasses import dataclass, field

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from assistant.core.contracts import DomainError
from assistant.sources.html import heading_path, slug
from assistant.sources.models import MAX_PDF_PAGES, ExtractedSection

# pdfminer warns about every odd font descriptor; the text is read regardless.
logging.getLogger("pdfminer").setLevel(logging.ERROR)

MARGIN = 0.12  # the top and bottom share of a page where running heads and footers sit
_PAGE_NUMBER = re.compile(r"^(page\s*)?[-–—\s]*\d{1,4}[-–—\s]*(of\s*\d{1,4})?$", re.I)
_MONO = re.compile(r"mono|courier|consol|code|menlo", re.I)
_BOLD = re.compile(r"bold|black|heavy|semibold|demi", re.I)


@dataclass
class Line:
    text: str
    size: float
    bold: bool
    mono: bool
    top: float
    bottom: float
    x0: float
    page: int
    height: float  # the page's height
    level: int = 0  # a heading's level, 0 for body text


@dataclass
class _Part:
    location: str
    heading: str
    page: int
    blocks: list[str] = field(default_factory=list)


def extract_pdf(data: bytes) -> list[ExtractedSection]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DomainError(
                "invalid", "This PDF is encrypted. Save an unlocked copy and try again."
            )
        count = len(reader.pages)
        if count > MAX_PDF_PAGES:
            raise DomainError(
                "too_large",
                f"A PDF can have at most {MAX_PDF_PAGES} pages; this one has {count}.",
            )
        outline = _outline(reader)
        title = _title(reader)
        pages = _read_pages(data)
    except DomainError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, IndexError) as exc:
        raise DomainError("invalid", "This PDF could not be read.") from exc
    if not any(pages):
        from assistant.sources import ocr

        pages = ocr.pdf_pages(data) if ocr.available() else pages
    elif not all(pages):
        from assistant.sources import ocr

        if ocr.available():
            scanned = ocr.pdf_pages(data, only=[i for i, p in enumerate(pages) if not p])
            pages = [p or scanned[i] for i, p in enumerate(pages)]
    if not any(pages):
        raise DomainError(
            "invalid",
            "This PDF has no text layer (it may be scanned). Scanned PDFs are read on the Mac"
            " with its built-in text recognition: install it with `uv sync --extra ocr`.",
        )
    return layout(pages, outline, title)


def _title(reader: PdfReader) -> str:
    try:
        value = (reader.metadata or {}).get("/Title")
    except (PdfReadError, ValueError, TypeError):
        return ""
    return " ".join(str(value).split())[:200] if value else ""


def _outline(reader: PdfReader) -> list[tuple[int, str, int]]:
    """(level, title, page number) for each bookmark, or [] when the PDF has none."""
    found: list[tuple[int, str, int]] = []

    def walk(items, level: int) -> None:
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
                continue
            try:
                page = reader.get_destination_page_number(item) + 1
            except (PdfReadError, ValueError, KeyError, TypeError, AttributeError):
                continue
            title = " ".join(str(getattr(item, "title", "") or "").split())
            if title and page > 0:
                found.append((min(level, 6), title, page))

    try:
        walk(reader.outline, 1)
    except (PdfReadError, ValueError, KeyError, TypeError, RecursionError):
        return []
    return found


def _read_pages(data: bytes) -> list[list[Line]]:
    import pdfplumber
    from pdfminer.pdfparser import PDFSyntaxError

    pages: list[list[Line]] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                words = page.extract_words(
                    extra_attrs=["size", "fontname"], use_text_flow=True, keep_blank_chars=False
                )
                pages.append(_lines(words, number, float(page.height or 1)))
    except PDFSyntaxError as exc:
        raise DomainError("invalid", "This PDF could not be read.") from exc
    return pages


def _lines(words: list[dict], number: int, height: float) -> list[Line]:
    """Words in reading order joined into lines: same baseline, moving left to right."""
    lines: list[Line] = []
    group: list[dict] = []

    def close() -> None:
        if not group:
            return
        text = unicodedata.normalize("NFC", " ".join(w["text"] for w in group)).strip()
        if text:
            fonts = [str(w.get("fontname", "")) for w in group]
            lines.append(
                Line(
                    text=text,
                    size=round(statistics.median(float(w.get("size", 0)) for w in group), 1),
                    bold=all(_BOLD.search(f) for f in fonts),
                    mono=all(_MONO.search(f) for f in fonts),
                    top=min(float(w["top"]) for w in group),
                    bottom=max(float(w["bottom"]) for w in group),
                    x0=float(group[0]["x0"]),
                    page=number,
                    height=height,
                )
            )
        group.clear()

    for word in words:
        if group:
            last = group[-1]
            same_line = abs(float(word["top"]) - float(last["top"])) <= 2.0
            if not same_line or float(word["x0"]) < float(last["x1"]) - 1:
                close()
        group.append(word)
    close()
    return lines


def _key(text: str) -> str:
    return re.sub(r"\d+", "#", " ".join(text.lower().split()))


def _in_margin(line: Line) -> bool:
    return line.top < line.height * MARGIN or line.bottom > line.height * (1 - MARGIN)


def _furniture_key(line: Line) -> str:
    # The same short text at the same height: digits vary (page numbers), the place doesn't.
    return f"{_key(line.text)}@{round(line.top / 6)}"


def strip_furniture(pages: list[list[Line]]) -> list[list[Line]]:
    """Drop running heads, footers and page numbers: short margin lines that repeat at the
    same place on most pages."""
    seen: dict[str, set[int]] = {}
    for lines in pages:
        for line in lines:
            if _in_margin(line) and len(line.text) <= 120:
                seen.setdefault(_furniture_key(line), set()).add(line.page)
    with_text = sum(1 for lines in pages if lines)
    repeated = {
        key for key, on in seen.items() if len(on) >= max(3, (with_text + 1) // 2)
    } if with_text >= 3 else set()  # fmt: skip
    return [
        [
            line
            for line in lines
            if not (
                _in_margin(line)
                and (_furniture_key(line) in repeated or _PAGE_NUMBER.match(line.text.strip()))
            )
        ]  # fmt: skip
        for lines in pages
    ]


def _body_size(pages: list[list[Line]]) -> float:
    weight: dict[float, int] = {}
    for lines in pages:
        for line in lines:
            weight[line.size] = weight.get(line.size, 0) + len(line.text)
    return max(weight, key=weight.get) if weight else 0.0


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", text).lower()).strip()


def mark_headings(pages: list[list[Line]], outline: list[tuple[int, str, int]]) -> bool:
    """Give heading lines a level. True when any heading was found."""
    if outline:
        found = False
        for level, title, page in outline:
            want = _norm(title)
            if not want or page > len(pages):
                continue
            for line in pages[page - 1]:
                have = _norm(line.text)
                if (
                    have
                    and line.level == 0
                    and (
                        have == want
                        or (len(have) >= 4 and want.startswith(have) and len(have) * 2 >= len(want))
                    )
                ):
                    line.level = level
                    found = True
                    break
        if found:
            return True
    body = _body_size(pages)
    if not body:
        return False
    bigger = sorted(
        {line.size for lines in pages for line in lines if _looks_like_heading(line, body)},
        reverse=True,
    )
    levels = {size: min(i + 1, 5) for i, size in enumerate(bigger)}
    found = False
    for lines in pages:
        previous: Line | None = None
        for line in lines:
            if line.size in levels and _looks_like_heading(line, body):
                line.level = levels[line.size]
                found = True
            elif (
                line.bold
                and not line.mono
                and abs(line.size - body) <= 0.6
                and len(line.text) <= 80
                and line.text[-1:] not in ".,;:"
                and (line.text[:1].isupper() or line.text[:1].isdigit())
                and (
                    previous is None or line.top - previous.bottom > (line.bottom - line.top) * 0.6
                )
            ):
                line.level = min(len(levels) + 1, 6)
                found = True
            previous = line
    return found


def _looks_like_heading(line: Line, body: float) -> bool:
    text = line.text
    return (
        line.size >= body * 1.12
        and 2 <= len(text) <= 150
        and any(c.isalpha() for c in text)
        and text[-1:] not in ".,;"
        and not line.mono
    )


def layout(
    pages: list[list[Line]], outline: list[tuple[int, str, int]], title: str = ""
) -> list[ExtractedSection]:
    pages = strip_furniture(pages)
    has_headings = mark_headings(pages, outline)
    parts: list[_Part] = []
    used: set[str] = set()
    stack: list[tuple[int, str]] = []

    def unique(base: str) -> str:
        location, n = base, 2
        while location in used:
            location, n = f"{base}-{n}", n + 1
        used.add(location)
        return location

    paragraph: list[str] = []
    code: list[Line] = []
    last: Line | None = None
    gap = _typical_gap(pages)

    def flush_paragraph() -> None:
        if paragraph and parts:
            parts[-1].blocks.append(" ".join(paragraph))
        paragraph.clear()

    def flush_code() -> None:
        if code and parts:
            # Indentation comes back from each line's offset, in character widths.
            left = min(line.x0 for line in code)
            width = max(code[0].size * 0.6, 1.0)
            parts[-1].blocks.append(
                "\n".join(" " * round((line.x0 - left) / width) + line.text for line in code)
            )
        code.clear()

    if has_headings:
        parts.append(_Part(unique("top"), title, 1))
    for lines in pages:
        if not lines:
            continue
        page = lines[0].page
        if not has_headings:
            flush_paragraph()
            flush_code()
            parts.append(_Part(unique(f"page-{page}"), f"Page {page}", page))
        elif parts[-1].page != page and (parts[-1].blocks or paragraph or code):
            # A section running onto a new page continues in a part of its own, so its
            # chunks carry the right page. An unfinished paragraph moves with it.
            carried = list(paragraph)
            paragraph.clear()
            flush_code()
            first = lines[0]
            joins = (
                carried
                and carried[-1][-1:] not in ".!?:"
                and first.level == 0
                and (first.text[:1].islower())
            )
            if carried and not joins:
                parts[-1].blocks.append(" ".join(carried))
                carried = []
            current = parts[-1]
            base = current.location.split("~", 1)[0]
            parts.append(_Part(unique(f"{base}-p{page}"), current.heading, page))
            paragraph.extend(carried)
            last = None
        for line in lines:
            if line.level:
                flush_paragraph()
                flush_code()
                if (
                    last is not None
                    and last.level == line.level
                    and parts[-1].blocks == []
                    and line.top - last.bottom < (line.bottom - line.top)
                ):
                    # A heading wrapped onto a second line.
                    merged = f"{stack[-1][1]} {line.text}" if stack else line.text
                    stack[-1:] = [(line.level, merged)]
                    parts[-1].heading = heading_path([t for _, t in stack[:-1]], merged)
                    last = line
                    continue
                while stack and stack[-1][0] >= line.level:
                    stack.pop()
                path = heading_path([t for _, t in stack], line.text[:300])
                stack.append((line.level, line.text[:300]))
                parts.append(_Part(unique(slug(line.text) or "section"), path, page))
                last = line
                continue
            if line.mono:
                flush_paragraph()
                code.append(line)
                last = line
                continue
            flush_code()
            if paragraph and last is not None and _new_paragraph(last, line, gap):
                flush_paragraph()
            if (
                paragraph
                and paragraph[-1].endswith("-")
                and line.text[:1].islower()
                and paragraph[-1][-2:-1].isalpha()
            ):
                paragraph[-1] = paragraph[-1][:-1] + line.text
            else:
                paragraph.append(line.text)
            last = line
    flush_paragraph()
    flush_code()
    sections = [
        ExtractedSection(p.location, p.heading, "\n\n".join(b for b in p.blocks if b.strip()),
                         p.page)
        for p in parts
        if any(b.strip() for b in p.blocks) or (p.location != "top" and has_headings)
    ]  # fmt: skip
    if not any(s.text.strip() for s in sections):
        raise DomainError("invalid", "This PDF has no readable text.")
    return sections


def _typical_gap(pages: list[list[Line]]) -> float:
    gaps = [
        b.top - a.bottom
        for lines in pages
        for a, b in zip(lines, lines[1:], strict=False)
        if 0 <= b.top - a.bottom < 40 and not a.level and not b.level
    ]
    return statistics.median(gaps) if gaps else 2.0


def _new_paragraph(previous: Line, line: Line, gap: float) -> bool:
    space = line.top - previous.bottom
    if space < -2 or space > max(gap * 1.8, gap + 3):
        return True
    # An indented first line after a finished sentence.
    return previous.text[-1:] in ".!?:" and line.x0 > previous.x0 + 8
