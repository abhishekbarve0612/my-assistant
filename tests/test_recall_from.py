"""Recall questions from your own notes and sources (scope review item 19)."""

import json
import uuid

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.learning.recall_from import RecallFrom
from assistant.library.service import LibraryService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService
from model_fakes import DONE, GatedModel, set_budget, text, usage


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


def live_items(location_ids: list[str]) -> GatedModel:
    items = [
        {
            "question": f"Question {n}?",
            "answer_hint": "Hint.",
            "location_id": location_ids[n % len(location_ids)],
        }
        for n in range(3)
    ]
    model = GatedModel([text(json.dumps({"items": items})), usage(300, 60), DONE], paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


async def run(db, clock, owner, made) -> list[dict]:
    jobs = JobService(db, clock)
    assert await run_once(jobs, HANDLERS, "w1")
    job = jobs.get(owner, made["job_id"])
    assert job.state == "succeeded", job.error
    with db.read() as conn:
        return [json.loads(r[0]) for r in conn.execute("SELECT origin_json FROM recall_items")]


async def test_questions_from_a_source_are_proposed_once_per_version(
    db, clock, owner, blobs, tmp_path
):
    set_budget(db, clock, owner)
    sources = SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")
    body = "# Mutexes\n\nA mutex lets one thread hold a lock.\n\n# Semaphores\n\nPermits."
    source = sources.ingest(
        owner, "workspace-a", SourceInput("text", "locks.md", body.encode()), uuid.uuid4().hex
    )
    with db.read() as conn:
        locations = [
            r[0]
            for r in conn.execute(
                "SELECT location_id FROM source_chunks WHERE source_id = ?", (source.source_id,)
            )
        ]
    live_items(locations)
    recall = RecallFrom(db, clock, JobService(db, clock))
    made = recall.queue(owner, "workspace-a", "source", source.source_id, "r1")
    origins = await run(db, clock, owner, made)
    assert origins and all(o["kind"] == "source_location" for o in origins)
    assert origins[0]["id"] == source.source_id and origins[0]["location_id"] in locations
    with pytest.raises(DomainError) as asked:
        recall.queue(owner, "workspace-a", "source", source.source_id, "r2")
    assert asked.value.code == "conflict"


async def test_questions_from_my_note_point_at_the_note(db, clock, owner, blobs):
    set_budget(db, clock, owner)
    library = LibraryService(db, clock, blobs)
    tree = library.tree(owner, "workspace-a")
    note = library.apply(
        owner,
        "workspace-a",
        {"type": "create_note", "kind": "my_note", "title": "Locks",
         "html": "<h1>Locks</h1><p>A ReentrantLock can be fair or unfair.</p>"},
        tree["revision"],
        "n1",
    )  # fmt: skip
    with db.read() as conn:
        locations = [r[0] for r in conn.execute("SELECT location_id FROM note_chunks")]
    live_items(locations)
    made = RecallFrom(db, clock, JobService(db, clock)).queue(
        owner, "workspace-a", "note", note.id, "r1"
    )
    [origin, *_] = await run(db, clock, owner, made)
    assert origin["kind"] == "my_note" and origin["id"] == note.id


def test_refuses_what_it_cannot_ask_about(db, clock, owner):
    recall = RecallFrom(db, clock, JobService(db, clock))
    with pytest.raises(DomainError) as missing:
        recall.queue(owner, "workspace-a", "note", "nope", "r1")
    assert missing.value.code == "not_found"
    with pytest.raises(DomainError) as other:
        recall.queue(owner, "workspace-b", "source", "nope", "r2")
    assert other.value.code == "not_found"
