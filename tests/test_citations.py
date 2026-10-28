import uuid

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.library.service import LibraryService
from assistant.retrieval.citations import Citations, location_ref_available
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService

HEADERS = {"X-Assistant-Request": "1"}
PAGE = b"<h1 id='locks'>Locks</h1><p>A mutex guards one section.</p><h2>Waits</h2><p>Use wait.</p>"


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


@pytest.fixture
def citations(db) -> Citations:
    return Citations(db)


def ingest(sources, owner, data, name="Locks"):
    return sources.ingest(owner, "workspace-a", SourceInput("html", name, data), uuid.uuid4().hex)


def test_current_location_resolves_to_its_section(sources, citations, owner):
    made = ingest(sources, owner, PAGE)
    found = citations.resolve_citation(owner, made.source_id, made.revision, "locks")
    assert found["heading"] == "Locks"
    assert "mutex" in found["text"]
    assert found["current"] is True
    assert found["href"] == f"/sources/{made.source_id}/locations/locks?revision={made.revision}"
    waits = citations.resolve_citation(owner, made.source_id, None, "waits")
    assert waits["heading"] == "Locks › Waits"  # its heading path


def test_older_revision_resolves_when_cited(sources, citations, owner):
    old = ingest(sources, owner, PAGE)
    ingest(sources, owner, b"<h1 id='locks'>Locks</h1><p>Rewritten: semaphores.</p>")
    found = citations.resolve_citation(owner, old.source_id, old.revision, "locks")
    assert "mutex" in found["text"] and found["current"] is False
    sources.delete_source(owner, old.source_id, "d1")
    # Out of search, but retained revisions still back the citations that point at them.
    assert citations.resolve_citation(owner, old.source_id, old.revision, "locks")


def test_invented_locations_are_rejected(sources, citations, owner, other_owner):
    made = ingest(sources, owner, PAGE)
    for source_id, revision, location in [
        (made.source_id, made.revision, "invented"),
        (made.source_id, "rev-x", "locks"),
        ("nope", made.revision, "locks"),
    ]:
        with pytest.raises(DomainError) as err:
            citations.resolve_citation(owner, source_id, revision, location)
        assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        citations.resolve_citation(other_owner, made.source_id, made.revision, "locks")
    resolved, rejected = citations.verify(
        owner,
        [
            {"source_id": made.source_id, "revision": made.revision, "location_id": "locks"},
            {"source_id": made.source_id, "revision": made.revision, "location_id": "made-up"},
            {"source_id": 5},
            "not a citation",
        ],
    )
    assert [r["location_id"] for r in resolved] == ["locks"]
    assert len(rejected) == 3


def test_note_locations_resolve(db, clock, blobs, citations, owner):
    library = LibraryService(db, clock, blobs)
    made = library.apply(
        owner,
        "workspace-a",
        {"type": "create_note", "kind": "my_note", "title": "Mine", "markdown": "# Locks\nMutex."},
        "initial",
        "n1",
    )
    found = citations.resolve_citation(owner, made.id, made.note_revision, "locks")
    assert found["kind"] == "my_note" and found["href"] == f"/library/notes/{made.id}#locks"


def test_location_references_for_bookmarks(db, sources, owner, other_owner):
    made = ingest(sources, owner, PAGE)
    ref = {"kind": "source_location", "id": made.source_id, "revision": made.revision,
           "location_id": "locks"}  # fmt: skip
    with db.read() as conn:
        assert location_ref_available(conn, owner, ref)
        assert not location_ref_available(conn, owner, {**ref, "location_id": "nope"})
        assert not location_ref_available(conn, other_owner, ref)


def test_location_route_rejects_invented(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w"}, headers=HEADERS
        ).json()["id"]
        made = client.post(
            f"/api/v1/workspaces/{workspace}/sources",
            data={"request_id": "u1"},
            files={"file": ("locks.html", PAGE, "text/html")},
            headers=HEADERS,
        ).json()
        ok = client.get(
            f"/api/v1/sources/{made['source_id']}/locations/locks",
            params={"revision": made["revision"]},
        )
        assert ok.status_code == 200 and ok.json()["heading"] == "Locks"
        missing = client.get(f"/api/v1/sources/{made['source_id']}/locations/invented")
        assert missing.status_code == 404
