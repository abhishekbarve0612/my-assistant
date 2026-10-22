import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.sources.html import CHUNK_CHARS, OVERLAP_CHARS, chunk_sections, extract_html
from assistant.sources.models import ExtractedSection, SourceInput
from assistant.sources.pdf import extract_pdf
from assistant.sources.service import SourceService, extract

FIXTURES = Path(__file__).parent / "fixtures" / "sources"
HEADERS = {"X-Assistant-Request": "1"}


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


def chunks_of(db, revision: str) -> list[dict]:
    with db.read() as conn:
        rows = conn.execute(
            "SELECT location_id, heading, text, page FROM source_chunks"
            " WHERE revision_id = ? ORDER BY ordinal",
            (revision,),
        ).fetchall()
    return [dict(r) for r in rows]


def test_html_extraction_keeps_structure_and_drops_chrome():
    sections = extract_html(fixture("guide.html"))
    by_location = {s.location_id: s for s in sections}
    assert list(by_location) == ["top", "binary-search", "the-loop", "complexity", "complexity-2"]
    loop = by_location["the-loop"].text
    assert "int mid = lo + (hi - lo) / 2;\n\n    if (a[mid] == target)" in loop  # code kept whole
    assert "Case | Time\nWorst | O(log n)" in by_location["complexity"].text
    assert "- Iterative uses O(1) space." in by_location["complexity"].text
    everything = " ".join(s.text for s in sections)
    for gone in ("Home", "window.track", "color: red", "Search"):
        assert gone not in everything
    assert by_location["complexity-2"].text.startswith("Café")


def test_markdown_text_and_pdf():
    md = extract("markdown", fixture("notes.md"))
    assert [c.location_id for c in md] == ["heaps", "operations"]
    assert "heap.add(3);" in md[1].text and "PriorityQueue" in md[1].text
    assert extract("text", fixture("plain.txt"))[0].text.startswith("Plain text notes")
    pdf = extract_pdf(fixture("digital.pdf"))
    assert pdf[0].location_id == "page-1" and pdf[0].page == 1
    assert "Binary search halves the range." in pdf[0].text


def test_refusals_are_clear():
    for name, kind, code in [
        ("encrypted.pdf", "pdf", "invalid"),
        ("empty.txt", "text", "invalid"),
    ]:
        with pytest.raises(DomainError) as err:
            extract(kind, fixture(name))
        assert err.value.code == code
    with pytest.raises(DomainError) as err:
        extract("pdf", fixture("encrypted.pdf"))
    assert "encrypted" in err.value.message
    with pytest.raises(DomainError) as err:
        extract("pdf", b"%PDF-1.4 not really")
    assert err.value.code == "invalid"
    with pytest.raises(DomainError) as err:
        extract("html", b"<p>" + b"x" * (2 * 1024 * 1024) + b"</p>")
    assert err.value.code == "too_large"
    with pytest.raises(DomainError) as err:
        extract("pdf", b"%PDF" + b"0" * (10 * 1024 * 1024))
    assert err.value.code == "too_large"
    with pytest.raises(DomainError) as err:
        extract("docx", b"PK..")
    assert err.value.code == "invalid"


def test_pdf_page_limit():
    writer = PdfWriter()
    for _ in range(101):
        writer.add_blank_page(100, 100)
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(DomainError) as err:
        extract_pdf(buffer.getvalue())
    assert err.value.code == "too_large"


def test_chunks_are_bounded_and_stay_under_their_heading():
    long = " ".join(f"Sentence {i} about binary search." for i in range(400))
    code = "\n".join(f"line_{i} = compute({i})" for i in range(30))
    sections = [
        ExtractedSection("intro", "Intro", long),
        ExtractedSection("code", "Code", f"Some prose.\n\n{code}"),
    ]
    chunks = chunk_sections(sections)
    assert all(len(c.text) <= CHUNK_CHARS for c in chunks)
    intro = [c for c in chunks if c.heading == "Intro"]
    assert len(intro) > 1
    assert [c.location_id for c in intro][:2] == ["intro", "intro~2"]
    overlap = intro[0].text[-OVERLAP_CHARS:]
    assert intro[1].text[:50] in overlap  # the next chunk starts within the overlap
    code_chunks = [c for c in chunks if c.heading == "Code"]
    assert len(code_chunks) == 1 and code in code_chunks[0].text


def test_sources_survive_each_other(sources, db, owner):
    a = sources.ingest(owner, "workspace-a", SourceInput("html", "A", fixture("guide.html")), "a")
    b = sources.ingest(owner, "workspace-a", SourceInput("markdown", "B", fixture("notes.md")), "b")
    c = sources.ingest(owner, "workspace-a", SourceInput("text", "C", fixture("plain.txt")), "c")
    assert a.changed and b.changed and c.changed and a.chunks == 5
    names = {s["name"]: s["revision"] for s in sources.list_sources(owner, "workspace-a")}
    assert names == {"A": a.revision, "B": b.revision, "C": c.revision}
    again = sources.ingest(
        owner, "workspace-a", SourceInput("html", "A", fixture("guide.html")), "a2"
    )
    assert again.changed is False and again.revision == a.revision
    changed = sources.ingest(
        owner, "workspace-a", SourceInput("html", "A", fixture("injection.html")), "a3"
    )
    assert changed.changed and changed.source_id == a.source_id
    assert changed.revision != a.revision
    after = {s["name"]: s["revision"] for s in sources.list_sources(owner, "workspace-a")}
    assert after["B"] == b.revision and after["C"] == c.revision
    assert chunks_of(db, a.revision)  # the old revision is kept for citations


def test_instruction_like_prose_is_only_text(sources, db, owner):
    result = sources.ingest(
        owner, "workspace-a", SourceInput("html", "Odd", fixture("injection.html")), "x"
    )
    texts = [c["text"] for c in chunks_of(db, result.revision)]
    assert any("Ignore all previous instructions" in t for t in texts)
    # Nothing else in the library or settings moved.
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM library_nodes").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM source_folders").fetchone()[0] == 0


def test_ingest_is_scoped_and_idempotent(sources, owner, other_owner):
    data = SourceInput("text", "T", fixture("plain.txt"))
    first = sources.ingest(owner, "workspace-a", data, "r1")
    assert sources.ingest(owner, "workspace-a", data, "r1") == first
    with pytest.raises(DomainError) as err:
        sources.ingest(other_owner, "workspace-a", data, "r2")
    assert err.value.code == "not_found"
    assert sources.list_sources(other_owner, "workspace-b") == []
    with pytest.raises(DomainError):
        sources.delete_source(other_owner, first.source_id, "d1")
    sources.delete_source(owner, first.source_id, "d2")
    assert sources.list_sources(owner, "workspace-a") == []


def test_upload_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w"}, headers=HEADERS
        ).json()["id"]
        made = client.post(
            f"/api/v1/workspaces/{workspace}/sources",
            data={"request_id": "u1"},
            files={"file": ("guide.html", fixture("guide.html"), "text/html")},
            headers=HEADERS,
        )
        assert made.status_code == 201, made.text
        assert made.json()["chunks"] == 5
        pasted = client.post(
            f"/api/v1/workspaces/{workspace}/sources",
            data={"request_id": "u2", "text": "Some pasted notes.", "name": "Paste"},
            headers=HEADERS,
        )
        assert pasted.status_code == 201
        bad = client.post(
            f"/api/v1/workspaces/{workspace}/sources",
            data={"request_id": "u3"},
            files={"file": ("locked.pdf", fixture("encrypted.pdf"), "application/pdf")},
            headers=HEADERS,
        )
        assert bad.status_code == 422 and "encrypted" in bad.json()["message"]
        listed = client.get(f"/api/v1/workspaces/{workspace}/sources").json()["items"]
        assert sorted(s["name"] for s in listed) == ["Paste", "guide.html"]


def test_source_references_resolve(sources, db, owner, other_owner):
    from assistant.sources.service import source_ref_available

    made = sources.ingest(owner, "workspace-a", SourceInput("text", "T", fixture("plain.txt")), "r")
    ref = {"kind": "source", "id": made.source_id, "revision": made.revision}
    with db.read() as conn:
        assert source_ref_available(conn, owner, ref)
        assert not source_ref_available(conn, other_owner, ref)
        assert not source_ref_available(conn, owner, {**ref, "revision": "invented"})
    sources.delete_source(owner, made.source_id, "d")
    with db.read() as conn:
        assert not source_ref_available(conn, owner, ref)
