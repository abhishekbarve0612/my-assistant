"""The same note in other forms: a printable study page with an answer key (and its PDF), a
one-page revision sheet, an Anki deck, and a script to listen to.

Each is made from the note's last build (its structured form), not from the stored HTML, so
every form keeps the teacher's marks and citations without parsing a page.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from assistant.core.contracts import DomainError
from assistant.library.preview import standard_page
from assistant.notes import render
from assistant.notes.spec import CITE, MARK
from assistant.voice.speech import MAX_SPEAK_CHARS

FORMS = ("print", "pdf", "sheet", "anki", "listen")
PDF_TIMEOUT = 90
CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)
_SPACES = re.compile(r"\s+")


def plain(text: str) -> str:
    """Text without the note's inline marks: highlights keep their words, citations go."""
    text = MARK.sub(lambda m: m.group(2), text)
    text = CITE.sub("", text)
    text = text.replace("**", "").replace("`", "")
    return _SPACES.sub(" ", text).strip()


def print_page(build: dict) -> str:
    body = render.render(
        build["spec"], build["points"], build["report"], build.get("style", "hand"), printed=True
    )
    return standard_page(
        build["spec"]["title"], f"<h1>{html.escape(build['spec']['title'])}</h1>{body}"
    )


def _marked(spec: dict) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {"key": [], "def": [], "trap": []}
    for section in spec["sections"]:
        for block in section["blocks"]:
            for text in [block["text"], *block["items"]]:
                for kind, words in MARK.findall(text):
                    if words not in found[kind]:
                        found[kind].append(words)
            if block["type"] == "sticky" and block["variant"] == "trap":
                found["trap"].append(plain(block["text"]))
    return found


def sheet(build: dict) -> str:
    """One page for the night before: the picture, the 30 seconds, what the teacher marked."""
    spec = build["spec"]
    marks = _marked(spec)
    cites = render.Citations({})
    parts = [f"<h1>{html.escape(spec['title'])}</h1>", '<section class="sheet">']
    if spec.get("mental_model"):
        parts.append(
            '<aside class="mental-model"><p class="label">Mental model</p>'
            f"<p>{render.inline(plain(spec['mental_model']), cites)}</p></aside>"
        )
    if spec.get("thirty_seconds"):
        parts.append(
            '<p class="label">The 30-second version</p>'
            f'<p class="thirty">{html.escape(plain(spec["thirty_seconds"]))}</p>'
        )
    titles = {"key": "Must remember", "def": "Definitions", "trap": "Traps"}
    classes = {"key": "hl-key", "def": "hl-def", "trap": "hl-trap"}
    for kind, words in marks.items():
        if words:
            items = "".join(
                f'<li><mark class="{classes[kind]}">{html.escape(w)}</mark></li>'
                for w in words[:12]
            )
            parts.append(f'<p class="label">{titles[kind]}</p><ul>{items}</ul>')
    if spec.get("revision_points"):
        parts.append(
            '<p class="label">The night before</p><ul class="revision">'
            + "".join(f"<li>{html.escape(plain(p))}</li>" for p in spec["revision_points"])
            + "</ul>"
        )
    for section in spec["sections"]:
        for block in section["blocks"]:
            if block["type"] == "compare":
                parts.append(render.block_html(block, cites, build.get("style", "hand")))
    if spec.get("glossary"):
        parts.append(
            '<p class="label">Glossary</p><dl>'
            + "".join(
                f"<dt>{html.escape(g['term'])}</dt><dd>{html.escape(plain(g['meaning']))}</dd>"
                for g in spec["glossary"]
            )
            + "</dl>"
        )
    parts.append("</section>")
    return standard_page(f"{spec['title']} (sheet)", "".join(parts))


def cards(spec: dict) -> list[tuple[str, str]]:
    """Every question the note asks, with its answer: flashcards, checks, interview."""
    out = [(c["front"], c["back"]) for c in spec.get("flashcards", [])]
    for section in spec["sections"]:
        for block in section["blocks"]:
            if block["type"] == "check" and block["answer"].strip():
                out.append((block["text"], block["answer"]))
    out += [(q["question"], q["answer"]) for q in spec.get("interview", [])]
    seen, unique = set(), []
    for front, back in out:
        front, back = plain(front), plain(back)
        if front.lower() not in seen:
            seen.add(front.lower())
            unique.append((front, back))
    return unique


def anki(build: dict) -> str:
    """A deck Anki imports as text (File > Import): tab-separated, with its header lines."""
    deck = re.sub(r"[^\w\- ]", "", build["spec"]["title"]).strip() or "Notes"
    tag = re.sub(r"\s+", "_", deck.lower())
    lines = ["#separator:tab", "#html:false", f"#deck:{deck}", f"#tags:{tag}"]
    for front, back in cards(build["spec"]):
        lines.append(f"{front.replace(chr(9), ' ')}\t{back.replace(chr(9), ' ')}")
    return "\n".join(lines) + "\n"


def listen(build: dict) -> list[str]:
    """The note as something to hear, in parts the speech server reads one at a time.
    Figures, code and tables are left to the page; checks pause for the listener."""
    spec = build["spec"]
    said: list[str] = [spec["title"] + "."]
    if spec.get("hook"):
        said.append(plain(spec["hook"]))
    said.append(plain(spec["summary"]))
    if spec.get("mental_model"):
        said.append("Keep this picture in mind: " + plain(spec["mental_model"]))
    for section in spec["sections"]:
        said.append(section["heading"] + ".")
        for block in section["blocks"]:
            kind, text = block["type"], plain(block["text"])
            if kind in ("para", "margin", "bookmark") and text:
                said.append(text)
            elif kind == "list":
                said.append(" ".join(plain(i).rstrip(".") + "." for i in block["items"]))
            elif kind == "sticky":
                lead = render.STICKY_TITLES.get(block["variant"], "Note")
                said.append(f"{lead}: {text}")
            elif kind == "analogy":
                said.append(f"Think of it like this. {text}")
            elif kind == "example":
                steps = " Then ".join(plain(i).rstrip(".") + "." for i in block["items"])
                said.append(
                    f"An example{': ' + plain(block['title']) if block['title'] else ''}. {steps}"
                )
            elif kind == "check":
                said.append(f"Pause and answer: {text} ... {plain(block['answer'])}")
    if spec.get("thirty_seconds"):
        said.append("In thirty seconds: " + plain(spec["thirty_seconds"]))
    parts, current = [], ""
    limit = MAX_SPEAK_CHARS - 500
    for piece in said:
        if current and len(current) + len(piece) + 1 > limit:
            parts.append(current)
            current = ""
        current = f"{current} {piece}".strip()[:limit]
    if current:
        parts.append(current)
    return parts


def chrome() -> str | None:
    """A Chromium-family browser to print with: ASSISTANT_CHROME, the Mac apps, or PATH."""
    named = os.environ.get("ASSISTANT_CHROME")
    if named and Path(named).exists():
        return named
    for path in CHROME_PATHS:
        if Path(path).exists():
            return path
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def pdf(page: str) -> bytes:
    """The printable page as a PDF, printed by the local browser (headless)."""
    browser = chrome()
    if browser is None:
        raise DomainError(
            "pdf_unavailable",
            "Making a PDF needs Google Chrome (or Chromium, Edge or Brave). Open the printable"
            " page instead and use Print, Save as PDF.",
        )
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "note.html", Path(folder) / "note.pdf"
        source.write_text(page, encoding="utf-8")
        try:
            subprocess.run(
                [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
                 "--no-default-browser-check", "--disable-background-networking",
                 "--disable-component-update", "--disable-sync", "--disable-extensions",
                 "--no-pdf-header-footer", f"--user-data-dir={folder}/profile",
                 f"--print-to-pdf={target}", source.as_uri()],
                check=True, capture_output=True, timeout=PDF_TIMEOUT,
            )  # fmt: skip
        except (subprocess.SubprocessError, OSError) as exc:
            raise DomainError("pdf_failed", "The browser could not print this note.") from exc
        if not target.exists():
            raise DomainError("pdf_failed", "The browser could not print this note.")
        return target.read_bytes()
