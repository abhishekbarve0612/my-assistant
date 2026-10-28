import json
import uuid

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.agent.contracts import Capabilities
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.library.blobs import BlobStore
from assistant.library.preview import sanitize
from assistant.library.service import LibraryService
from assistant.notes import binder, engine, extractive, render, sketch, spec
from assistant.notes.service import NotesService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService
from model_fakes import DONE, GatedModel, set_budget, text, usage

ARTICLE = b"""# Consistent hashing

## Why it exists

Plain modulo hashing moves almost every key when a server is added. Consistent hashing \
places servers and keys on one ring, so adding a server moves only about 1/n of the keys.

## How it works

Each key goes to the first server clockwise from its position on the ring. Virtual nodes \
give each server many positions, which evens out the load between servers.
"""


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


@pytest.fixture
def setup(db, clock, owner, tmp_path):
    agent_jobs.configure({}, tmp_path)
    blobs = BlobStore(tmp_path / "blobs")
    sources = SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")
    source = sources.ingest(
        owner, "workspace-a", SourceInput("markdown", "hashing.md", ARTICLE), uuid.uuid4().hex
    )
    jobs = JobService(db, clock)
    return NotesService(db, clock, jobs), jobs, LibraryService(db, clock, blobs), source


def live(tmp_path, *calls) -> GatedModel:
    model = GatedModel(*calls, paid=True)
    model.capabilities = Capabilities(native_tools=True, usage=True, paid=True)
    agent_jobs.configure({"conversation": model, "background": model}, tmp_path)
    return model


def reply(data: dict) -> list:
    return [text(json.dumps(data)), usage(800, 400), DONE]


def block(kind: str, **fields) -> dict:
    out = {"type": kind, "text": "", "title": "", "answer": "", "variant": "", "items": [],
           "rows": [], "nodes": [], "edges": []}  # fmt: skip
    out.update(fields)
    return out


def chunks(db, source_id: str) -> list[dict]:
    with db.read() as conn:
        rows = conn.execute(
            "SELECT location_id, text FROM source_chunks WHERE source_id = ? ORDER BY ordinal",
            (source_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def points_reply(db, source_id: str) -> list:
    """Two points per chunk that has text, each quoting its chunk."""
    found = []
    for chunk in chunks(db, source_id):
        for sentence in extractive.sentences(chunk["text"])[:2]:
            found.append(
                {
                    "location_id": chunk["location_id"],
                    "quote": sentence,
                    "claim": sentence[:200],
                    "type": "fact",
                    "importance": 3,
                }
            )
    return reply({"points": found})


TEACHER_BLOCKS = [
    block("para", text="Adding a server should move [[key:only about 1/n of the keys]] [^p1]."),
    block("sticky", variant="trap", title="", text="Modulo hashing moves almost everything."),
    block("margin", text="interviewers love this one"),
    block(
        "figure",
        variant="cycle",
        title="The ring",
        nodes=[{"id": "a", "label": "Server A", "sub": ""}, {"id": "b", "label": "Key", "sub": ""}],
        edges=[{"from": "b", "to": "a", "label": "clockwise"}],
    ),
    block("check", variant="predict", text="What moves when a server joins?", answer="About 1/n."),
]


def outline_fields(sections: list[dict]) -> dict:
    return {
        "title": "Consistent hashing",
        "summary": "Servers and keys share a ring, so changes move few keys.",
        "hook": "Why does adding one cache server empty the whole cache?",
        "mental_model": "A clock face with servers on it.",
        "minutes": 6,
        "difficulty": "medium",
        "builds_on": ["hash functions"],
        "sections": sections,
        "disagreements": [],
    }


FINISH = {
    "interview": [{"question": "Why virtual nodes?", "answer": "To even out the load."}],
    "thirty_seconds": "Keys and servers on a ring; each key goes clockwise to a server.",
    "revision_points": ["Ring", "Clockwise", "Virtual nodes"],
    "flashcards": [
        {"front": "What fraction of keys moves when a server joins?", "back": "About 1/n."},
        {"front": "Which server owns a key?", "back": "The first clockwise."},
        {"front": "Why virtual nodes?", "back": "Even load."},
    ],
    "glossary": [{"term": "Ring", "meaning": "The hash space bent into a circle."}],
}


def test_the_teacher_s_marks_render_and_survive_the_reader():
    points = {"p1": {"title": "hashing.md", "heading": "Why", "page": None, "quote": "1/n"}}
    note = {**outline_fields([{"heading": "Why", "point_ids": ["p1"], "blocks": TEACHER_BLOCKS}]),
            **FINISH}  # fmt: skip
    page = sanitize(render.render(note, points, {"left_out": [], "known": []}))
    assert '<mark class="hl-key">only about 1/n of the keys</mark>' in page
    assert 'class="sticky' in page and "Watch out" in page
    assert 'class="margin' in page and "interviewers love this one" in page
    assert "data:image/svg+xml;base64," in page
    assert '<a href="#src-1">1</a>' in page and 'id="src-1"' in page
    assert "<details" in page and "Quick revision" in page


def test_figures_are_drawn_by_the_app_in_either_style():
    figure = TEACHER_BLOCKS[3]
    hand, clean = sketch.figure_svg(figure, "hand"), sketch.figure_svg(figure, "clean")
    assert "<svg" in hand and "Server A" in hand and hand != clean
    growth = block("chart", variant="growth", items=["n", "n^2"])
    assert "<svg" in sketch.chart_svg(growth, "hand")


def test_points_must_quote_their_section_word_for_word():
    data = {"points": [{"location_id": "a", "quote": "not there", "claim": "x", "type": "fact",
                        "importance": 2}]}  # fmt: skip
    found = spec.points_problems(data, {"sections": {"a": "Something else entirely."}})
    assert found == ["points[0] quote is not word for word in its section"]


def test_a_section_s_marks_stay_sparing_and_grounded():
    stickies = [block("sticky", variant="tip", text="t")] * 3
    found = spec.blocks_problems(stickies, set(), {}, "")
    assert any("at most 2 sticky" in p for p in found)
    assert any("check block" in p for p in found)
    bar = block("chart", variant="bar", title="Moves [^p1]", rows=[["modulo", "90"]])
    found = spec.blocks_problems([bar, TEACHER_BLOCKS[-1]], {"p1"}, {"p1": "moves 1/n"}, "")
    assert any("not in a cited point's quote" in p for p in found)
    stray = block("para", text="Claim [^p9]")
    assert any("cites p9" in p for p in spec.blocks_problems([stray], {"p1"}, {}, ""))


async def test_without_a_model_the_note_is_made_from_the_source_s_sentences(
    db, clock, owner, setup
):
    notes, jobs, library, source = setup
    job = notes.make(owner, "workspace-a", [source.source_id], "n1")
    assert await run_once(jobs, HANDLERS, "w1")
    done = jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    assert done.result["made_by"] == "extractive" and done.result["recall_proposed"] >= 1
    note = library.get_note(owner, done.result["note_id"])
    assert note["kind"] == "study_guide"
    assert "Made without a model" in note["content"]
    assert "Virtual nodes give each server many positions" in note["content"]
    build = notes.build(owner, note["id"])
    assert build["report"]["made_by"] == "extractive"


async def test_a_short_source_is_one_compose_call_with_the_teacher_s_marks(
    db, clock, owner, setup, tmp_path
):
    notes, jobs, library, source = setup
    set_budget(db, clock, owner)
    section = {"heading": "Why it exists", "point_ids": ["p1"], "blocks": TEACHER_BLOCKS}
    compose = {**outline_fields([section]), **FINISH}
    compose.pop("disagreements")
    model = live(tmp_path, points_reply(db, source.source_id), reply(compose))
    job = notes.make(owner, "workspace-a", [source.source_id], "n1", focus="for interviews")
    assert await run_once(jobs, HANDLERS, "w1")
    done = jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    assert model.dispatches == 2 and done.result["made_by"] == "model"
    asks = json.dumps(model.requests[1].messages[0].content)
    assert "The owner's focus: for interviews" in asks and "p1 [fact" in asks
    content = library.get_note(owner, done.result["note_id"])["content"]
    assert "hl-key" in content and "Watch out" in content and "interviewers love" in content
    report = notes.build(owner, done.result["note_id"])["report"]
    assert report["cited"] == 1 and report["left_out"], report


async def test_a_long_source_is_planned_then_written_section_by_section(
    db, clock, owner, setup, tmp_path, monkeypatch
):
    notes, jobs, library, source = setup
    set_budget(db, clock, owner)
    monkeypatch.setattr(engine, "QUICK_CHARS", 10)
    sections = [
        {"heading": "Why it exists", "covers": "the problem", "point_ids": ["p1"]},
        {"heading": "How it works", "covers": "the ring", "point_ids": ["p2"]},
    ]
    model = live(
        tmp_path,
        points_reply(db, source.source_id),
        reply(outline_fields(sections)),
        reply({"blocks": TEACHER_BLOCKS}),
        reply({"blocks": [block("para", text="Clockwise [^p2]."), TEACHER_BLOCKS[-1]]}),
        reply(FINISH),
    )
    job = notes.make(owner, "workspace-a", [source.source_id], "n1")
    assert await run_once(jobs, HANDLERS, "w1")
    done = jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    assert model.dispatches == 5 and done.result["sections"] == 2
    second = json.dumps(model.requests[3].messages[0].content)
    assert "Write section 2: How it works" in second and "p2 [" in second
    assert "p1 [" not in second.split("This section's points")[1]
    content = library.get_note(owner, done.result["note_id"])["content"]
    assert content.index("Why it exists") < content.index("How it works")


async def test_points_are_read_once_and_reused(db, clock, owner, setup, tmp_path):
    notes, jobs, library, source = setup
    set_budget(db, clock, owner)
    section = {"heading": "Why it exists", "point_ids": ["p1"], "blocks": TEACHER_BLOCKS}
    compose = {**outline_fields([section]), **FINISH}
    compose.pop("disagreements")
    model = live(tmp_path, points_reply(db, source.source_id), reply(compose), reply(compose))
    notes.make(owner, "workspace-a", [source.source_id], "n1")
    assert await run_once(jobs, HANDLERS, "w1")
    notes.make(owner, "workspace-a", [source.source_id], "n2")
    assert await run_once(jobs, HANDLERS, "w1")
    assert model.dispatches == 3
    assert notes.estimate(owner, "workspace-a", [source.source_id])["already_read_chunks"] > 0


def test_asking_checks_the_sources_and_the_choices(owner, setup):
    notes, jobs, library, source = setup
    with pytest.raises(DomainError):
        notes.make(owner, "workspace-a", [], "n1")
    with pytest.raises(DomainError):
        notes.make(owner, "workspace-a", ["missing"], "n1")
    with pytest.raises(DomainError):
        notes.make(owner, "workspace-a", [source.source_id], "n1", length="epic")
    estimate = notes.estimate(owner, "workspace-a", [source.source_id])
    assert estimate["characters"] > 100 and estimate["live"] is False
    assert estimate["shape"] == "one call"


async def test_deleting_a_source_drops_the_points_read_from_it(db, clock, owner, setup, tmp_path):
    notes, jobs, library, source = setup
    set_budget(db, clock, owner)
    live(tmp_path, points_reply(db, source.source_id))
    notes.make(owner, "workspace-a", [source.source_id], "n1")
    await run_once(jobs, HANDLERS, "w1")
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM note_points").fetchone()[0] > 0
    with db.write() as conn:
        conn.execute("DELETE FROM sources WHERE id = ?", (source.source_id,))
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM note_points").fetchone()[0] == 0


# The binder

BASICS = b"# Hash functions\n\nA hash function maps a key to a number in a fixed range quickly."


async def made(owner, notes, jobs, source_id: str) -> str:
    job = notes.make(owner, "workspace-a", [source_id], uuid.uuid4().hex)
    assert await run_once(jobs, HANDLERS, "w1")
    return jobs.get(owner, job.id).result["note_id"]


def shape(db, note_id: str, **fields) -> None:
    with db.write() as conn:
        spec = json.loads(
            conn.execute(
                "SELECT spec_json FROM note_builds WHERE note_id = ?", (note_id,)
            ).fetchone()[0]
        )
        spec.update(fields)
        conn.execute(
            "UPDATE note_builds SET spec_json = ? WHERE note_id = ?", (json.dumps(spec), note_id)
        )


async def test_the_binder_orders_links_and_merges_the_glossary(
    db,
    clock,
    owner,
    setup,
    tmp_path,
):
    notes, jobs, library, source = setup
    sources = SourceService(db, clock, library.blobs, data_dir=tmp_path / "appdata")
    other = sources.ingest(
        owner, "workspace-a", SourceInput("markdown", "basics.md", BASICS), uuid.uuid4().hex
    )
    ring = await made(owner, notes, jobs, source.source_id)
    hashing = await made(owner, notes, jobs, other.source_id)
    ring_terms = [{"term": "Ring", "meaning": "a circle"}, {"term": "Hash", "meaning": "a number"},
                  {"term": "Bucket", "meaning": "a slot"}]  # fmt: skip
    shape(db, ring, builds_on=["hash functions"], difficulty="hard", glossary=ring_terms)
    shape(db, hashing, difficulty="easy", glossary=ring_terms[1:])
    data = binder.binder(db, owner, "workspace-a")
    assert [n["id"] for n in data["notes"]] == [hashing, ring]
    assert {"from": hashing, "to": ring, "why": "builds on hash functions"} in data["links"]
    hash_entry = next(g for g in data["glossary"] if g["term"] == "Hash")
    assert set(hash_entry["notes"]) == {ring, hashing}
    assert all(n["unread"] for n in data["notes"])
    assert data["notes"][1]["recall"]["proposed"] >= 1
    page = binder.page(data, "Binder")
    assert "Unit map" in page and "Reading order" in page and "not read yet" in page


async def test_reading_a_note_then_changing_it_shows_it_as_new(db, clock, owner, setup):
    notes, jobs, library, source = setup
    note = await made(owner, notes, jobs, source.source_id)
    binder.mark_read(db, clock, owner, note)
    first = binder.binder(db, owner, "workspace-a")["notes"][0]
    assert not first["unread"] and not first["new_since_read"]
    with db.write() as conn:
        conn.execute("UPDATE library_nodes SET current_revision_id = 'newer' WHERE id = ?", (note,))
    assert binder.binder(db, owner, "workspace-a")["notes"][0]["new_since_read"]


async def test_chat_can_make_notes_from_sources(owner, setup):
    from types import SimpleNamespace

    from assistant.notes.tools import notes_tools

    notes, jobs, library, source = setup
    (tool,) = notes_tools(SimpleNamespace(notes=notes))
    call = SimpleNamespace(ctx=owner, workspace_id="workspace-a", request_id="tool:c1")
    started = await tool.handler(call, {"source_ids": [source.source_id], "focus": "interviews"})
    assert started["started"] and "demo mode" in started["note"]
    job = jobs.get(owner, started["job_id"])
    assert job.kind == "make_notes" and job.payload["focus"] == "interviews"
    nothing = await tool.handler(call, {"urls": ["https://example.com/a"]})
    assert nothing["started"] is False and nothing["failed"]
