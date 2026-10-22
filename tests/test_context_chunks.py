import uuid

import pytest

from assistant.retrieval.service import MAX_CONTEXT_CHUNKS, RetrievalService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


@pytest.fixture
def retrieval(db, clock) -> RetrievalService:
    return RetrievalService(db, clock)


def text(sources, owner, name, body, workspace="workspace-a"):
    return sources.ingest(
        owner, workspace, SourceInput("text", name, body.encode()), uuid.uuid4().hex
    )


def test_referenced_locations_come_first_then_search(sources, retrieval, owner):
    pinned = text(sources, owner, "Pinned", "Monitors and condition variables.")
    for i in range(8):
        text(sources, owner, f"Search {i}", f"Deadlock example {i}.")
    picked = retrieval.context_chunks(
        owner,
        "workspace-a",
        "deadlock",
        refs=[{"kind": "source_location", "id": pinned.source_id, "revision": pinned.revision,
               "location_id": "top"}],
    )  # fmt: skip
    assert len(picked) == MAX_CONTEXT_CHUNKS
    assert picked[0]["source_id"] == pinned.source_id and picked[0]["reason"] == "referenced"
    assert all(p["reason"] == "search" for p in picked[1:])
    for item in picked:
        assert {"source_id", "revision", "location_id", "heading", "text", "title"} <= set(item)


def test_whole_document_reference_takes_its_best_chunk(sources, retrieval, owner):
    doc = text(sources, owner, "Doc", "Intro paragraph.\n\nThe part about semaphores.")
    picked = retrieval.context_chunks(
        owner, "workspace-a", "semaphores", refs=[{"kind": "source", "id": doc.source_id}]
    )
    assert picked[0]["source_id"] == doc.source_id
    assert len(picked) == 1  # the same chunk is not repeated by search


def test_references_outside_the_workspace_or_invented_are_dropped(
    db, clock, sources, retrieval, owner
):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("workspace-c", owner.owner_id, "Other", clock.now().isoformat()),
        )
    elsewhere = text(sources, owner, "Elsewhere", "Private to C.", workspace="workspace-c")
    picked = retrieval.context_chunks(
        owner,
        "workspace-a",
        "private",
        refs=[
            {"kind": "source_location", "id": elsewhere.source_id, "location_id": "top"},
            {"kind": "source", "id": elsewhere.source_id},
            {"kind": "source_location", "id": elsewhere.source_id, "location_id": "invented"},
            {"kind": "horoscope", "id": "x"},
        ],
    )
    assert picked == []


def test_limit_is_never_above_six(sources, retrieval, owner):
    for i in range(10):
        text(sources, owner, f"P{i}", f"Graph {i}.")
    assert len(retrieval.context_chunks(owner, "workspace-a", "graph", limit=50)) == 6
