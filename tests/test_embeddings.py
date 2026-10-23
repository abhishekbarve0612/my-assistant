"""Search by meaning: local embeddings beside keyword search, and nothing when they're off."""

import json
import uuid

import httpx2
import pytest

from assistant.retrieval import embeddings
from assistant.retrieval.embeddings import OllamaEmbedder, fuse, index_some, pack, unpack
from assistant.retrieval.service import RetrievalService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService

# A tiny stand-in for a real model: each dimension is a concept, and words that mean the
# same thing land on the same dimension.
CONCEPTS = [
    {"wait", "waits", "join", "latch", "countdownlatch", "finish", "finishes"},
    {"lock", "locks", "mutex", "synchronized"},
    {"kafka", "partition", "partitions", "broker"},
    {"heap", "heaps", "priority", "queue"},
]


class ConceptEmbedder:
    model = "fake-concepts"

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], bool]] = []
        self.down = False

    def embed(self, texts, *, query=False):
        self.calls.append((list(texts), query))
        if self.down:
            return None
        out = []
        for text in texts:
            words = {w.strip(".,?():").lower() for w in text.split()}
            out.append([0.05 + len(words & group) for group in CONCEPTS])
        return out


@pytest.fixture
def embedder():
    fake = ConceptEmbedder()
    embeddings.configure(fake)
    yield fake
    embeddings.configure(None)


@pytest.fixture
def sources(db, clock, blobs, tmp_path):
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


def upload(sources, owner, name, text, workspace="workspace-a"):
    return sources.ingest(
        owner, workspace, SourceInput("text", name, text.encode()), uuid.uuid4().hex
    )


def test_a_question_finds_a_note_by_meaning_not_words(db, clock, owner, sources, embedder):
    latch = upload(sources, owner, "Latches", "join() and CountDownLatch make one finish first.")
    upload(sources, owner, "Heaps", "A heap keeps the priority queue ordered.")
    retrieval = RetrievalService(db, clock)
    question = "how do threads wait for each other"
    assert RetrievalService(db, clock, embedder=None)._embedder is None
    embeddings.configure(None)
    assert retrieval.search(owner, "workspace-a", question) == []  # keywords alone miss it
    embeddings.configure(embedder)
    assert index_some(db, clock, embedder) == 2
    hits = retrieval.search(owner, "workspace-a", question)
    assert [h.source_id for h in hits] == [latch.source_id]
    assert embedder.calls[-1] == ([question], True)


def test_exact_title_matches_stay_first(db, clock, owner, sources, embedder):
    upload(sources, owner, "Latches", "join() and CountDownLatch make one finish first.")
    heaps = upload(sources, owner, "wait", "A heap keeps the priority queue ordered.")
    index_some(db, clock, embedder)
    hits = RetrievalService(db, clock).search(owner, "workspace-a", "wait")
    assert hits[0].source_id == heaps.source_id and hits[0].score >= 4


def test_search_works_the_same_while_the_model_is_down(db, clock, owner, sources, embedder):
    maps = upload(sources, owner, "Maps", "ConcurrentHashMap splits the table into bins.")
    embedder.down = True
    assert index_some(db, clock, embedder) == 0
    hits = RetrievalService(db, clock).search(owner, "workspace-a", "HashMap")
    assert hits[0].source_id == maps.source_id


def test_other_workspaces_never_leak_through_meaning(db, clock, owner, sources, embedder):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("workspace-c", owner.owner_id, "Second", clock.now().isoformat()),
        )
    upload(sources, owner, "Latches", "join() and CountDownLatch.", workspace="workspace-c")
    index_some(db, clock, embedder)
    assert RetrievalService(db, clock).search(owner, "workspace-a", "threads wait") == []


def test_vectors_of_deleted_sources_are_pruned(db, clock, owner, sources, embedder):
    gone = upload(sources, owner, "Notes", "join() and CountDownLatch.")
    kept = upload(sources, owner, "Locks", "A mutex is a lock.")
    assert index_some(db, clock, embedder) == 2
    sources.delete_source(owner, gone.source_id, "del-1")
    assert index_some(db, clock, embedder) == 0  # nothing new, so it prunes
    with db.read() as conn:
        keys = [r[0] for r in conn.execute("SELECT item_key FROM chunk_embeddings")]
    assert [k.split(":")[0] for k in keys] == [kept.revision]


def test_vectors_are_normalised_and_fused_by_rank():
    vector = unpack(pack([3.0, 4.0]))
    assert round(vector[0], 4) == 0.6 and round(vector[1], 4) == 0.8
    assert fuse(["a", "b", "c"], ["c", "a"]) == ["a", "c", "b"]


def test_ollama_embedder_uses_task_prefixes_and_backs_off():
    seen = []

    def handler(request):
        seen.append(request)
        body = json.loads(request.content)
        return httpx2.Response(200, json={"embeddings": [[1.0, 0.0] for _ in body["input"]]})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    embedder = OllamaEmbedder("http://ollama:11434/", client=client)
    assert embedder.embed(["what is a heap"], query=True) == [[1.0, 0.0]]
    assert json.loads(seen[0].content)["input"] == ["search_query: what is a heap"]
    assert str(seen[0].url) == "http://ollama:11434/api/embed"

    def broken(request):
        return httpx2.Response(404, json={"error": "model not found"})

    down = OllamaEmbedder(
        "http://ollama:11434", client=httpx2.Client(transport=httpx2.MockTransport(broken))
    )
    assert down.embed(["x"]) is None
    assert down.embed(["x"]) is None  # quiet for a while, no second request needed


def test_status_says_how_much_is_covered(db, clock, owner, sources, embedder):
    retrieval = RetrievalService(db, clock)
    upload(sources, owner, "Locks", "A mutex is a lock.")
    assert retrieval.meaning_status(owner) == {"model": "fake-concepts", "indexed": 0, "pending": 1}
    index_some(db, clock, embedder)
    assert retrieval.meaning_status(owner)["indexed"] == 1
    embeddings.configure(None)
    assert RetrievalService(db, clock).meaning_status(owner)["model"] is None
