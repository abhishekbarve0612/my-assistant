"""Cleaner input for notes (N1): web pages read for their main content, heading paths, PDF
layout, Word files, cleaned browser captures, and re-reading older sources."""

import io
import json
import zipfile
from pathlib import Path

import pytest

from assistant.capture.service import CaptureService
from assistant.core.contracts import DomainError
from assistant.sources import ocr
from assistant.sources.models import EXTRACTION_VERSION, SourceInput
from assistant.sources.pdf import extract_pdf
from assistant.sources.reextract import reextract_some
from assistant.sources.service import SourceService, extract
from assistant.sources.web import page_metadata

FIXTURES = Path(__file__).parent / "fixtures" / "notes"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


def everything(chunks) -> str:
    return "\n".join(c.text for c in chunks)


def test_a_web_page_keeps_its_article_and_drops_the_clutter():
    chunks = extract("html", fixture("blog.html"), web=True)
    text = everything(chunks)
    for clutter in ("cookies", "Related posts", "Kubernetes", "Great post", "First!",
                    "All rights reserved", "newsletter", "About"):  # fmt: skip
        assert clutter not in text
    assert "def shard_for(user_id, shards):\n    return hash(user_id) % shards" in text
    assert "Strategy | Good for\nRange | Range scans" in text
    headings = [c.heading for c in chunks]
    assert "Sharding explained › Choosing a shard key › Hot spots" in headings
    assert "Sharding explained › Strategies" in headings


def test_the_owner_s_own_html_is_read_whole():
    # Side panels in his own pages (a Web Notes rail, say) are content, not clutter.
    text = everything(extract("html", fixture("blog.html")))
    assert "Kubernetes" in text and "All rights reserved" in text


def test_a_page_with_too_little_main_content_is_read_whole():
    page = b"<html><body><nav>Home</nav><p>Short note: quorum is a majority.</p></body></html>"
    assert "quorum is a majority" in everything(extract("html", page, web=True))


def test_what_the_page_says_about_itself():
    meta = page_metadata(fixture("blog.html"))
    assert meta["author"] == "Asha Rao"
    assert meta["date"] == "2025-03-14"
    assert meta["canonical_url"] == "https://devblog.example.com/sharding-explained"


def test_markdown_headings_carry_their_path():
    md = b"# Raft\n\nIntro.\n\n## Elections\n\nVotes.\n\n### Terms\n\nTerms.\n\n## Logs\n\nEntries."
    headings = [c.heading for c in extract("markdown", md)]
    assert headings == ["Raft", "Raft › Elections", "Raft › Elections › Terms", "Raft › Logs"]


@pytest.mark.parametrize("name", ["handbook.pdf", "handbook-outline.pdf"])
def test_a_pdf_gets_headings_clean_paragraphs_and_pages(name):
    sections = extract_pdf(fixture(name))
    by_location = {s.location_id: s for s in sections}
    assert by_location["hot-spots"].heading == "Partitioning data › Range partitioning › Hot spots"
    assert by_location["hot-spots"].page == 1
    # A section running onto the next page continues in a part of its own, with its page.
    assert by_location["hot-spots-p2"].heading == by_location["hot-spots"].heading
    assert by_location["hot-spots-p2"].page == 2
    full = "\n\n".join(s.text for s in sections)
    assert "Handbook" not in full  # the running head on every page is gone
    paragraphs = [p for p in full.split("\n\n") if p.startswith("Paragraph")]
    assert len(paragraphs) == 26
    assert all(p.endswith("in some detail.") for p in paragraphs)  # none cut at a page end
    assert "def shard_for(key, n):\n    return hash(key) % n" in full  # code keeps its indent


def test_a_pdf_with_no_text_layer_says_how_to_read_scans(monkeypatch):
    from pypdf import PdfWriter

    blank = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(blank)
    monkeypatch.setattr(ocr, "available", lambda: False)
    with pytest.raises(DomainError) as refused:
        extract_pdf(blank.getvalue())
    assert "uv sync --extra ocr" in refused.value.message


def _docx(paragraphs: list[tuple[str | None, str]]) -> bytes:
    body = "".join(
        "<w:p>"
        + (f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else "")
        + f"<w:r><w:t>{text}</w:t></w:r></w:p>"
        for style, text in paragraphs
    )
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    styles = "".join(
        f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/>'
        "</w:style>"
        for n in (1, 2)
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxml'
            'formats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        z.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        )
        z.writestr(
            "word/_rels/document.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="s1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/styles" Target="styles.xml"/></Relationships>',
        )
        z.writestr("word/styles.xml", f"<w:styles {ns}>{styles}</w:styles>")
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>")
    return out.getvalue()


def test_a_word_file_is_kept_as_html_with_its_headings(sources, owner, db):
    data = _docx(
        [
            ("Heading1", "Caching"),
            (None, "Caches keep hot data close."),
            ("Heading2", "Eviction"),
            (None, "LRU drops the least recently used."),
        ]
    )
    result = sources.ingest(
        owner, "workspace-a", SourceInput("docx", "Caching.docx", data, {}), "r-docx"
    )
    with db.read() as conn:
        kind = conn.execute("SELECT kind FROM sources WHERE id = ?", (result.source_id,))
        headings = [r[0] for r in conn.execute(
            "SELECT heading FROM source_chunks WHERE revision_id = ? ORDER BY ordinal",
            (result.revision,))]  # fmt: skip
        assert kind.fetchone()[0] == "html"
    assert headings == ["Caching", "Caching › Eviction"]
    # The same file again is recognised as unchanged.
    again = sources.ingest(
        owner, "workspace-a", SourceInput("docx", "Caching.docx", data, {}), "r-docx-2"
    )
    assert again.changed is False


def test_a_photo_needs_the_mac_text_recognition(sources, owner, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    with pytest.raises(DomainError) as refused:
        sources.ingest(owner, "workspace-a", SourceInput("image", "page.png", b"png", {}), "r")
    assert refused.value.code == "unavailable"


def test_a_cleaned_capture_keeps_its_structure(db, clock, sources, owner):
    capture = CaptureService(db, clock, sources)
    saved = capture.save(
        owner,
        "workspace-a",
        url="https://devblog.example.com/sharding",
        title="Sharding explained",
        text="Sharding explained Choosing a shard key ...",
        html="<h1>Sharding explained</h1><p>Rows split across machines.</p>"
        "<h2>Choosing a shard key</h2><p>The key decides the machine.</p>",
        meta={"author": "Asha Rao", "published": "2025-03-14"},
        selection=False,
        request_id="cap-1",
    )
    assert saved["kind"] == "html"
    with db.read() as conn:
        origin = json.loads(conn.execute(
            "SELECT origin_json FROM sources WHERE id = ?", (saved["source_id"],)
        ).fetchone()[0])  # fmt: skip
        headings = [
            r[0]
            for r in conn.execute(
                "SELECT heading FROM source_chunks WHERE revision_id = ?", (saved["revision"],)
            )
        ]
    assert origin["author"] == "Asha Rao" and origin["date"] == "2025-03-14"
    assert origin["cleaned"] is True
    assert "Sharding explained › Choosing a shard key" in headings


def test_a_capture_whose_html_has_no_text_saves_the_text(db, clock, sources, owner):
    saved = CaptureService(db, clock, sources).save(
        owner, "workspace-a", url="https://a.example/x", title="X", text="Plain words here.",
        html="<div><img src=x></div>", selection=True, request_id="cap-2",
    )  # fmt: skip
    assert saved["kind"] == "text"


def test_older_sources_are_re_read_with_the_new_extractor(db, clock, blobs, sources, owner):
    first = sources.ingest(
        owner, "workspace-a",
        SourceInput("html", "Sharding", fixture("blog.html"), {"kind": "url", "url": "https://x"}),
        "r-old",
    )  # fmt: skip
    with db.write() as conn:  # as if an older version had read it
        conn.execute("UPDATE source_revisions SET extraction_version = 1 WHERE id = ?",
                     (first.revision,))  # fmt: skip
        conn.execute("UPDATE source_chunks SET heading = 'old' WHERE revision_id = ?",
                     (first.revision,))  # fmt: skip
    assert reextract_some(db, clock, blobs) == 1
    assert reextract_some(db, clock, blobs) == 0  # nothing left to do
    with db.read() as conn:
        current = conn.execute(
            "SELECT r.id, r.extraction_version FROM sources s JOIN source_revisions r"
            " ON r.id = s.current_revision_id WHERE s.id = ?", (first.source_id,),
        ).fetchone()  # fmt: skip
        old = conn.execute("SELECT COUNT(*) FROM source_chunks WHERE revision_id = ?",
                           (first.revision,)).fetchone()[0]  # fmt: skip
    assert current["id"] != first.revision
    assert current["extraction_version"] == EXTRACTION_VERSION
    assert old > 0  # the old revision stays citable
