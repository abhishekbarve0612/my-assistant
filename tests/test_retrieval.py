import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.library.service import LibraryService
from assistant.retrieval.service import RetrievalService, tokens
from assistant.sources.folders import FolderScanner
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService

FIXTURES = Path(__file__).parent / "fixtures" / "sources"
HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


@pytest.fixture
def library(db, clock, blobs) -> LibraryService:
    return LibraryService(db, clock, blobs)


@pytest.fixture
def retrieval(db, clock) -> RetrievalService:
    return RetrievalService(db, clock)


def upload(sources, owner, name, text, kind="text", workspace="workspace-a"):
    data = text if isinstance(text, bytes) else text.encode()
    return sources.ingest(owner, workspace, SourceInput(kind, name, data), uuid.uuid4().hex)


def note(library, owner, title, html, kind="study_guide", parent_id=None):
    revision = library.tree(owner, "workspace-a")["revision"]
    op = {"type": "create_note", "kind": kind, "title": title, "parent_id": parent_id}
    op.update({"html": html} if kind == "study_guide" else {"markdown": html})
    return library.apply(owner, "workspace-a", op, revision, uuid.uuid4().hex)


def test_finds_the_section_it_came_from(sources, retrieval, owner):
    guide = upload(sources, owner, "Guide", (FIXTURES / "guide.html").read_bytes(), "html")
    upload(sources, owner, "Heaps", (FIXTURES / "notes.md").read_bytes(), "markdown")
    hits = retrieval.search(owner, "workspace-a", "middle compare")
    assert hits[0].source_id == guide.source_id
    assert hits[0].location_id == "the-loop"
    assert hits[0].heading == "Binary search › The loop"  # the heading path
    assert hits[0].revision == guide.revision


def test_partial_code_identifiers(sources, retrieval, owner):
    maps = upload(sources, owner, "Maps", "ConcurrentHashMap splits the table into bins.")
    upload(sources, owner, "Other", "Arrays are contiguous.")
    hits = retrieval.search(owner, "workspace-a", "HashMap")
    assert [h.source_id for h in hits] == [maps.source_id]
    assert retrieval.search(owner, "workspace-a", "currentHash")[0].source_id == maps.source_id


def test_query_text_is_never_fts_syntax(sources, retrieval, owner):
    upload(sources, owner, "Ops", "NEAR and OR are words here, as is AND.")
    for query in ['"unbalanced', "NEAR(", "a* OR -b", "heading:x", "^start", "()", "'; DROP"]:
        retrieval.search(owner, "workspace-a", query)  # no FTS syntax error leaks out
    assert retrieval.search(owner, "workspace-a", "NEAR OR")


def test_empty_and_missing_queries(db, sources, retrieval, owner):
    upload(sources, owner, "Maps", "Hash maps.")
    assert retrieval.search(owner, "workspace-a", "   ") == []
    assert retrieval.search(owner, "workspace-a", "zebra") == []
    with db.read() as conn:
        misses = [r["query"] for r in conn.execute("SELECT query FROM retrieval_misses")]
    assert misses == ["zebra"]


def test_multilingual_text(sources, retrieval, owner):
    cafe = upload(sources, owner, "Café", "Le café crème est très bon.")
    hindi = upload(sources, owner, "Hindi", "नमस्ते दुनिया, यह एक परीक्षण है।")
    assert retrieval.search(owner, "workspace-a", "cafe creme")[0].source_id == cafe.source_id
    assert retrieval.search(owner, "workspace-a", "दुनिया")[0].source_id == hindi.source_id
    assert tokens("नमस्ते दुनिया") == ["नमस्ते", "दुनिया"]


def test_exact_title_comes_first(sources, retrieval, owner):
    upload(sources, owner, "Notes", "Binary search appears here many times: binary search.")
    titled = upload(sources, owner, "Binary search", "A short page.")
    assert retrieval.search(owner, "workspace-a", "binary search")[0].source_id == titled.source_id


def test_results_are_bounded(sources, retrieval, owner):
    for i in range(10):
        upload(sources, owner, f"Page {i}", f"Recursion example number {i}.")
    assert len(retrieval.search(owner, "workspace-a", "recursion")) == 6
    assert len(retrieval.search(owner, "workspace-a", "recursion", limit=50)) == 10


def test_changed_and_deleted_sources(sources, retrieval, owner):
    old = upload(sources, owner, "Locks", "A mutex guards the critical section.")
    upload(sources, owner, "Locks", "A semaphore counts permits.")
    assert retrieval.search(owner, "workspace-a", "mutex") == []
    assert retrieval.search(owner, "workspace-a", "semaphore")[0].source_id == old.source_id
    sources.delete_source(owner, old.source_id, "d1")
    assert retrieval.search(owner, "workspace-a", "semaphore") == []


def test_scope_never_leaks(db, clock, sources, retrieval, owner, other_owner, tmp_path):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("workspace-c", owner.owner_id, "Other", clock.now().isoformat()),
        )
    upload(sources, owner, "Elsewhere", "Dijkstra uses a priority queue.", workspace="workspace-c")
    upload(sources, other_owner, "Theirs", "Dijkstra again.", workspace="workspace-b")
    assert retrieval.search(owner, "workspace-a", "dijkstra") == []
    assert len(retrieval.search(owner, "workspace-c", "dijkstra")) == 1
    with pytest.raises(DomainError) as err:
        retrieval.search(other_owner, "workspace-a", "dijkstra")
    assert err.value.code == "not_found"

    folder_root = tmp_path / "linked"
    folder_root.mkdir()
    (folder_root / "graphs.md").write_text("# Graphs\nBellman-Ford relaxes every edge.")
    folder = sources.add_folder(
        owner, str(folder_root), "plain", "f1", workspace_ids=["workspace-c"]
    )
    FolderScanner(db, clock, sources.blobs).scan(owner, sources.get_folder(owner, folder["id"]))
    assert retrieval.search(owner, "workspace-a", "bellman") == []
    assert len(retrieval.search(owner, "workspace-c", "bellman")) == 1
    sources.remove_folder(owner, folder["id"], "rm")
    assert retrieval.search(owner, "workspace-c", "bellman") == []


def test_library_notes_are_searchable_until_trashed(library, retrieval, owner):
    guide = note(
        library, owner, "Graphs", "<h1>Graphs</h1><h2 id='bfs'>BFS</h2><p>Use a queue.</p>"
    )
    mine = note(library, owner, "My graphs", "# BFS\nI think BFS uses a stack.", kind="my_note")
    hits = {h.source_id: h for h in retrieval.search(owner, "workspace-a", "bfs")}
    assert hits[guide.id].kind == "study_guide" and hits[guide.id].location_id == "bfs"
    assert hits[mine.id].kind == "my_note"
    revision = library.tree(owner, "workspace-a")["revision"]
    library.apply(owner, "workspace-a", {"type": "trash", "node_id": guide.id}, revision, "t1")
    assert [h.source_id for h in retrieval.search(owner, "workspace-a", "bfs")] == [mine.id]


def test_search_route(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w"}, headers=HEADERS
        ).json()["id"]
        client.post(
            f"/api/v1/workspaces/{workspace}/sources",
            data={"request_id": "u1", "text": "ConcurrentHashMap locks per bin.", "name": "Maps"},
            headers=HEADERS,
        )
        found = client.get(f"/api/v1/workspaces/{workspace}/search", params={"q": "HashMap"})
        assert found.status_code == 200
        [hit] = found.json()["items"]
        assert hit["title"] == "Maps" and hit["kind"] == "source"
        location = client.get(f"/api/v1/sources/{hit['source_id']}/locations/{hit['location_id']}")
        assert location.status_code == 200 and location.json()["current"] is True
        assert client.get(f"/api/v1/workspaces/{workspace}/search").status_code == 422
        assert client.get("/api/v1/workspaces/nope/search", params={"q": "x"}).status_code == 404


def test_inspecting_source_retains_revision_and_scopes_owner(sources, owner, other_owner, db):
    from assistant.retrieval.citations import Citations

    first = upload(sources, owner, "Original", "Stored original text.")
    citations = Citations(db)
    shown = citations.locations(owner, first.source_id, first.revision)
    assert shown[0]["text"] == "Stored original text."
    assert shown[0]["revision"] == first.revision
    with pytest.raises(DomainError):
        citations.locations(other_owner, first.source_id, first.revision)
    with db.write() as conn:
        conn.execute("UPDATE workspaces SET archived_at = '2026-10-23' WHERE id = 'workspace-a'")
    with pytest.raises(DomainError):
        citations.locations(owner, first.source_id, first.revision)
