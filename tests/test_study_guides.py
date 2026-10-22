import asyncio
import dataclasses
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
from assistant.library.service import LibraryService
from assistant.research.service import ResearchService
from assistant.retrieval.service import RetrievalService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService
from assistant.usage.service import BudgetService
from model_fakes import DONE, GatedModel, set_budget, text, usage


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


@pytest.fixture
def setup(db, clock, owner, blobs, tmp_path):
    agent_jobs.configure({}, tmp_path)
    # The job writes through the blob folder the app configured.
    blobs_here = BlobStore(tmp_path / "blobs")
    sources = SourceService(db, clock, blobs_here, data_dir=tmp_path / "appdata")
    source = sources.ingest(
        owner,
        "workspace-a",
        SourceInput("text", "locks.md", b"# Mutexes\n\nA mutex lets one goroutine hold it."),
        uuid.uuid4().hex,
    )
    jobs = JobService(db, clock)
    library = LibraryService(db, clock, blobs_here)
    return ResearchService(sources, jobs), jobs, library, source, tmp_path


def guides(db) -> int:
    with db.read() as conn:
        query = "SELECT COUNT(*) FROM library_nodes WHERE kind = 'study_guide'"
        return conn.execute(query).fetchone()[0]


def live(tmp_path, *calls, server_tools=False) -> GatedModel:
    model = GatedModel(*calls, paid=True)
    model.capabilities = Capabilities(
        native_tools=True, server_tools=server_tools, usage=True, paid=True
    )
    agent_jobs.configure({"conversation": model, "background": model}, tmp_path)
    return model


def guide_reply(db, clock, owner, cite=True, title="Mutexes") -> list:
    chunk = RetrievalService(db, clock).context_chunks(owner, "workspace-a", "mutex")[0]
    citations = [{"source_id": chunk["source_id"], "location_id": chunk["location_id"]}]
    data = {
        "title": title,
        "html": "<h2>Overview</h2><p>One holder.</p>",
        "citations": citations if cite else [],
    }
    return [text(json.dumps(data)), usage(500, 300), DONE]


async def test_a_study_guide_cites_only_resolved_sources(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    live(tmp_path, guide_reply(db, clock, owner))
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes in Go", None, "g1")
    assert await run_once(jobs, HANDLERS, "w1")
    done = jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    note = library.get_note(owner, done.result["note_id"])
    assert note["kind"] == "study_guide" and note["author"] == "assistant"
    assert "<h2>Sources</h2>" in note["content"] and "locks.md" in note["content"]
    assert "only the sources listed below" in note["content"]


async def test_an_unresolvable_citation_is_rejected(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    bad = {
        "title": "T",
        "html": "<p>x</p>",
        "citations": [{"source_id": "nope", "location_id": "nope#1"}],
    }
    live(tmp_path, [text(json.dumps(bad)), usage(), DONE])
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes", None, "g1")
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "needs_reconciliation"
    assert guides(db) == 0


async def test_a_research_brief_may_search_the_web(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    model = live(tmp_path, guide_reply(db, clock, owner), server_tools=True)
    research.prepare_study_guide(owner, "workspace-a", "Go 1.30 changes", None, "g1", research=True)
    assert await run_once(jobs, HANDLERS, "w1")
    request = model.requests[0]
    assert request.server_tools == ["web_search", "web_fetch"]
    assert request.server_tool_uses == {"web_search": 2, "web_fetch": 3}


async def test_revising_a_guide_the_owner_changed_is_stale(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    revision = library.tree(owner, "workspace-a")["revision"]
    made = library.apply(
        owner,
        "workspace-a",
        {
            "type": "create_note",
            "kind": "study_guide",
            "parent_id": None,
            "title": "G",
            "html": "<p>v1</p>",
        },
        revision,
        "n1",
        actor="assistant",
    )
    first = made.note_revision
    library.apply(
        owner,
        "workspace-a",
        {
            "type": "edit_note",
            "note_id": made.id,
            "expected_note_revision": first,
            "title": "G",
            "html": "<p>owner edit</p>",
        },
        made.library_revision,
        "n2",
    )
    model = live(tmp_path, guide_reply(db, clock, owner))
    job = research.prepare_study_guide(owner, "workspace-a", "Expand", first, "g1", note_id=made.id)
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "failed"
    assert model.dispatches == 0  # refused before any paid call
    assert "owner edit" in library.get_note(owner, made.id)["content"]


async def test_a_cancelled_job_saves_nothing(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    gate = asyncio.Event()
    reply = guide_reply(db, clock, owner)
    live(tmp_path, [gate, *reply])
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes", None, "g1")
    worker = asyncio.create_task(run_once(jobs, HANDLERS, "w1"))
    for _ in range(100):
        if jobs.get(owner, job.id).dispatched:
            break
        await asyncio.sleep(0.01)
    jobs.cancel(owner, job.id)
    gate.set()
    await worker
    assert jobs.get(owner, job.id).state == "cancelled"
    assert guides(db) == 0


async def test_an_exhausted_budget_dispatches_nothing(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1, day_microusd=1, request_id="tiny"
    )
    model = live(tmp_path, guide_reply(db, clock, owner))
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes", None, "g1")
    assert await run_once(jobs, HANDLERS, "w1")
    assert model.dispatches == 0
    assert jobs.get(owner, job.id).state in {"failed", "queued"}


async def test_demo_mode_skips_preparation(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes", None, "g1")
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).result == {"skipped": "no_live_model"}


def test_a_prompt_is_required(setup, owner):
    research = setup[0]
    with pytest.raises(DomainError):
        research.prepare_study_guide(owner, "workspace-a", "   ", None, "g1")


async def test_a_cancel_after_writing_keeps_the_guide_out(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    live(tmp_path, guide_reply(db, clock, owner))
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes", None, "g1")
    real = HANDLERS[job.kind]

    async def run_then_cancel(claimed, runtime):
        result = await real.run(claimed, runtime)
        jobs.cancel(owner, claimed.id)  # lands after the model finished, before publish
        return result

    handlers = {job.kind: dataclasses.replace(real, run=run_then_cancel)}
    assert await run_once(jobs, handlers, "w1")
    assert jobs.get(owner, job.id).state == "cancelled"
    assert guides(db) == 0


async def test_a_refused_publish_fails_the_job_not_the_worker(db, clock, owner, setup):
    research, jobs, library, source, tmp_path = setup
    set_budget(db, clock, owner)
    create = {
        "type": "create_note",
        "kind": "study_guide",
        "parent_id": None,
        "title": "Mutexes",
        "html": "<p>mine</p>",
    }
    tree = library.tree(owner, "workspace-a")["revision"]
    library.apply(owner, "workspace-a", create, tree, "n1")
    live(tmp_path, guide_reply(db, clock, owner))
    job = research.prepare_study_guide(owner, "workspace-a", "Mutexes", None, "g1")
    assert await run_once(jobs, HANDLERS, "w1")
    done = jobs.get(owner, job.id)
    assert done.state in {"failed", "needs_reconciliation"}
    assert "already used" in done.error["message"]
    assert guides(db) == 1
