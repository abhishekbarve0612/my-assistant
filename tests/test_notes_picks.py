"""Better picks (N2): repeats dropped, varied chunks for a context pack, and a source saved
twice is noticed."""

import pytest

from assistant.retrieval import diversity
from assistant.retrieval.service import RetrievalService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService

ROUTING = (
    "Consistent hashing places nodes and keys on one ring so that adding a node moves only "
    "the keys between it and its neighbour, which keeps rebalancing cheap for {x}."
)


@pytest.fixture
def sources(db, clock, blobs, tmp_path) -> SourceService:
    return SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")


def test_shingle_overlap_tells_the_same_text_from_a_different_one():
    a = diversity.shingles(ROUTING.format(x="caches"))
    b = diversity.shingles(ROUTING.format(x="caches") + " Also true for queues.")
    c = diversity.shingles("Quorum reads need a majority of replicas to answer before returning.")
    assert diversity.jaccard(a, b) >= diversity.DUPLICATE
    assert diversity.jaccard(a, c) == 0
    assert diversity.containment(a, b) == 1.0


def test_picks_skip_repeats_and_share_places_between_sources():
    items = [
        ("s1", ROUTING.format(x="caches")),
        ("s1", ROUTING.format(x="caches") + " Indeed."),  # a repeat of the first
        ("s1", "Virtual nodes give each server many points on the ring for an even spread."),
        ("s1", "A token bucket refills at a fixed rate and lets short bursts through."),
        ("s2", "Rendezvous hashing scores every node per key and picks the highest score."),
        ("s2", "Jump hash needs no ring at all and moves the fewest keys."),
    ]
    picked = diversity.pick(items, 4, text=lambda i: i[1], source=lambda i: i[0])
    texts = [t for _, t in picked]
    assert ROUTING.format(x="caches") + " Indeed." not in texts
    assert sum(1 for s, _ in picked if s == "s1") == 2  # half of four, as s2 has matches
    assert picked[0] == items[0]  # the best match still comes first


def test_one_source_alone_may_fill_every_place():
    items = [("s1", f"Point {n}: {w} matters for sharding.") for n, w in
             enumerate(["latency", "fan-out", "hot keys", "rebalancing"])]  # fmt: skip
    assert len(diversity.pick(items, 4, text=lambda i: i[1], source=lambda i: i[0])) == 4


def test_a_page_saved_twice_is_noticed(sources, owner):
    text = " ".join(ROUTING.format(x=f"workload {n}") for n in range(12)).encode()
    first = sources.ingest(owner, "workspace-a", SourceInput("text", "Ring", text, {}), "r1")
    assert first.similar_to is None
    copy = sources.ingest(
        owner, "workspace-a", SourceInput("text", "Ring (mirror)", text + b" Fin.", {}), "r2"
    )
    assert copy.similar_to == {"source_id": first.source_id, "name": "Ring", "overlap": 1.0}


def test_search_does_not_show_the_same_text_twice(db, clock, sources, owner):
    text = ROUTING.format(x="caches").encode()
    sources.ingest(owner, "workspace-a", SourceInput("text", "One", text, {}), "r1")
    sources.ingest(owner, "workspace-a", SourceInput("text", "Two", text, {}), "r2")
    hits = RetrievalService(db, clock).search(owner, "workspace-a", "consistent hashing ring")
    assert len(hits) == 1
