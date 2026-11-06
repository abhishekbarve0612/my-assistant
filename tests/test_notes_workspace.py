"""Dedicated notes: optional clarification, bounded research and safe shared generation."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS, JobRuntime
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.library.blobs import BlobStore
from assistant.library.service import LibraryService
from assistant.notes import engine, workspace
from assistant.notes.service import NotesService
from assistant.research.service import ResearchService
from assistant.research.web import WebResearch
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService
from model_fakes import set_budget
from test_notes_engine import ARTICLE, FINISH, block, live, outline_fields, points_reply, reply


@pytest.fixture
def setup(db, clock, owner, tmp_path, monkeypatch):
    agent_jobs.configure({}, tmp_path)
    blobs = BlobStore(tmp_path / "blobs")
    jobs = JobService(db, clock)
    sources = SourceService(db, clock, blobs)
    source = sources.ingest(owner, "workspace-a", SourceInput("markdown", "Hashing", ARTICLE), "s1")
    notes = NotesService(db, clock, jobs)
    monkeypatch.setattr(
        workspace, "_ports", (ResearchService(sources, jobs), WebResearch(db, clock))
    )
    yield SimpleNamespace(
        flow=workspace.NotesWorkspace(db, clock, jobs, notes),
        jobs=jobs,
        source=source,
        notes=notes,
        sources=sources,
        library=LibraryService(db, clock, blobs),
    )
    agent_jobs.configure({})


async def prepared(owner, setup, **kwargs):
    job = setup.flow.prepare(
        owner, "workspace-a", [setup.source.source_id], "Explain hashing", False, "plan", **kwargs
    )
    await run_once(setup.jobs, HANDLERS, "worker")
    done = setup.jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    return done


def generate(owner, setup, plan, **kwargs):
    return setup.flow.generate(
        owner,
        "workspace-a",
        plan.id,
        plan.result["brief"]["recommended_approach"],
        kwargs.pop("answers", {}),
        kwargs.pop("instructions", ""),
        "standard",
        "article",
        **kwargs,
    )


async def test_preparation_is_saved_without_generating_and_defaults_work(owner, setup):
    done = await prepared(owner, setup)
    assert done.result["made_by"] == "fallback"
    assert done.result["source_revisions"] == {setup.source.source_id: setup.source.revision}
    assert setup.library.tree(owner, "workspace-a")["nodes"] == []
    job = generate(owner, setup, done)
    assert generate(owner, setup, done).id == job.id
    assert job.kind == engine.MAKE_NOTES
    assert job.payload["editorial_brief"]["approach"]["outline"]
    await run_once(setup.jobs, HANDLERS, "worker")
    article = setup.jobs.get(owner, job.id)
    assert article.state == "succeeded", article.error
    assert setup.library.get_note(owner, article.result["note_id"])["kind"] == "study_guide"


async def test_changed_sources_require_a_new_preparation_but_accepted_replay_survives(
    db,
    owner,
    setup,
):
    done = await prepared(owner, setup)
    accepted = generate(owner, setup, done)
    with db.write() as conn:
        conn.execute(
            "UPDATE sources SET current_revision_id = 'newer' WHERE id = ?",
            (setup.source.source_id,),
        )
    assert generate(owner, setup, done).id == accepted.id
    with pytest.raises(DomainError, match="changed"):
        setup.flow.generate(owner, "workspace-a", done.id, "explain", {}, "", "standard", "fresh")


async def test_foreign_plans_wrong_workspaces_and_unknown_choices_are_rejected(
    owner,
    other_owner,
    setup,
):
    done = await prepared(owner, setup)
    for ctx, ws, approach, answers in [
        (other_owner, "workspace-b", "explain", {}),
        (owner, "workspace-b", "explain", {}),
        (owner, "workspace-a", "invented", {}),
        (owner, "workspace-a", "explain", {"invented": "yes"}),
    ]:
        with pytest.raises(DomainError):
            setup.flow.generate(ctx, ws, done.id, approach, answers, "", "standard", "bad")


def test_source_access_and_workspace_bound_preparation_identity(db, clock, owner, setup):
    with pytest.raises(DomainError):
        setup.flow.prepare(owner, "workspace-a", ["missing"], "", False, "missing")
    first = setup.flow.prepare(owner, "workspace-a", [setup.source.source_id], "", False, "same")
    assert (
        setup.flow.prepare(owner, "workspace-a", [setup.source.source_id], "", False, "same").id
        == first.id
    )
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at)"
            " VALUES ('other', ?, 'Other', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    with pytest.raises(DomainError):
        setup.flow.prepare(owner, "other", [setup.source.source_id], "", False, "same")


async def test_topic_research_fetches_at_most_three_and_records_partial_failures(
    owner,
    setup,
    monkeypatch,
):
    web = SimpleNamespace(
        search=AsyncMock(
            return_value={
                "engine": "test",
                "results": [{"url": f"https://example.org/{i}"} for i in range(9)],
            }
        )
    )

    async def save(ctx, ws, url, request_id):
        if url.endswith("/0"):
            raise DomainError("fetch_failed", "Page refused access")
        saved = setup.sources.ingest(ctx, ws, SourceInput("text", url, ARTICLE), request_id)
        return {"source_id": saved.source_id, "name": url, "url": url}

    research = SimpleNamespace(save_url=AsyncMock(side_effect=save))
    monkeypatch.setattr(workspace, "_ports", (research, web))
    job = setup.flow.prepare(owner, "workspace-a", [], "Consistent hashing", True, "research")
    await run_once(setup.jobs, HANDLERS, "worker")
    done = setup.jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    assert web.search.await_count == 1 and research.save_url.await_count == 3
    assert len(done.result["source_ids"]) == 2
    assert done.result["research"]["failed"][0]["message"] == "Page refused access"


async def test_unavailable_research_has_honest_failure_without_an_article(owner, setup):
    job = setup.flow.prepare(owner, "workspace-a", [], "Caching", True, "research")
    await run_once(setup.jobs, HANDLERS, "worker")
    done = setup.jobs.get(owner, job.id)
    assert done.state == "failed" and "search" in done.error["message"].lower()
    assert setup.library.tree(owner, "workspace-a")["nodes"] == []


async def test_cancellation_prevents_research_dispatch(owner, setup, monkeypatch):
    web = SimpleNamespace(search=AsyncMock())
    monkeypatch.setattr(workspace, "_ports", (None, web))
    job = setup.flow.prepare(owner, "workspace-a", [], "Caching", True, "cancel")
    setup.jobs.cancel(owner, job.id)
    assert not await run_once(setup.jobs, HANDLERS, "worker")
    web.search.assert_not_awaited()


async def test_source_snapshot_describes_the_material_actually_inspected(
    db,
    owner,
    setup,
    monkeypatch,
):
    async def brief(job, runtime, name, message, **kwargs):
        with db.write() as conn:
            conn.execute(
                "UPDATE sources SET current_revision_id = 'changed' WHERE id = ?",
                (setup.source.source_id,),
            )
        return SimpleNamespace(data=workspace.fallback_brief("Hashing", []))

    monkeypatch.setattr(agent_jobs, "call_policy", brief)
    done = await prepared(owner, setup)
    assert done.result["source_revisions"][setup.source.source_id] == setup.source.revision
    with pytest.raises(DomainError):
        generate(owner, setup, done)


async def test_changed_sources_cannot_publish_after_writing(owner, setup, db):
    plan = await prepared(owner, setup)
    requested = generate(owner, setup, plan)
    job = setup.jobs.claim("worker")
    assert job.id == requested.id
    handler = HANDLERS[job.kind]
    result = await handler.run(job, JobRuntime(setup.jobs, job, "worker"))
    publish = handler.publish(job, result)
    with db.write() as conn:
        conn.execute("UPDATE sources SET state = 'deleted' WHERE id = ?", (setup.source.source_id,))
    with pytest.raises(DomainError):
        setup.jobs.finish(job, "worker", result, publish=publish)
    assert setup.library.tree(owner, "workspace-a")["nodes"] == []


def test_adaptive_sections_can_explain_without_a_quiz_and_legacy_rules_stay():
    from assistant.notes.spec import section_problems

    data = {"blocks": [block("para", text="A clear explanation.")]}
    assert section_problems(data, {"adaptive": True}) == []
    assert section_problems(data, {})


async def test_import_receipt_lookup_is_scoped_and_read_only(owner, other_owner, setup):
    found = setup.sources.import_receipt(owner, "workspace-a", "s1")
    assert found["source_id"] == setup.source.source_id
    assert setup.sources.import_receipt(owner, "workspace-a", "absent") is None
    with pytest.raises(DomainError):
        setup.sources.import_receipt(other_owner, "workspace-a", "s1")


async def test_model_clarifications_and_original_context_reach_the_article(
    db,
    clock,
    owner,
    setup,
    tmp_path,
):
    brief = workspace.fallback_brief("Hashing explained", ["Why hashing changes"])
    brief["questions"] = [
        {
            "id": "background",
            "question": "Should hash functions be introduced?",
            "reason": "This source assumes them.",
            "recommendation": "Introduce them briefly",
            "options": ["Introduce them briefly", "Skip the basics"],
        }
    ]
    section = {
        "heading": "Why",
        "point_ids": ["p1"],
        "blocks": [block("para", text="An explanation without a quiz [^p1].")],
    }
    article = {
        **outline_fields([section]),
        **FINISH,
        "interview": [],
        "flashcards": [],
        "revision_points": [],
        "thirty_seconds": "",
    }
    article.pop("disagreements")
    set_budget(db, clock, owner)
    model = live(tmp_path, reply(brief), points_reply(db, setup.source.source_id), reply(article))
    plan = await prepared(owner, setup)
    assert plan.result["made_by"] == "model"
    job = generate(owner, setup, plan, instructions="Use one running example")
    assert job.payload["editorial_brief"]["answers"][0]["answer"] == "Introduce them briefly"
    await run_once(setup.jobs, HANDLERS, "worker")
    done = setup.jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    request = json.dumps(model.requests[-1].messages[0].content)
    assert "Use one running example" in request and "Original source excerpts" in request
    assert "Each key goes to the first server clockwise" in request
    html = setup.library.get_note(owner, done.result["note_id"])["content"]
    assert "An explanation without a quiz" in html and "In the interview" not in html


def test_transcript_files_are_accepted():
    from assistant.sources.service import kind_for

    assert kind_for("lecture.vtt") == "text"
    assert kind_for("lecture.srt") == "text"


async def test_all_failed_pages_keep_the_research_report_after_real_search_dispatch(
    db,
    clock,
    owner,
    setup,
    monkeypatch,
):
    set_budget(db, clock, owner)
    search = SimpleNamespace(
        search=AsyncMock(return_value=[{"url": f"https://example.org/{i}"} for i in range(3)])
    )
    web = WebResearch(db, clock, searxng=search)
    saver = SimpleNamespace(
        save_url=AsyncMock(side_effect=DomainError("fetch_failed", "Page unavailable"))
    )
    monkeypatch.setattr(workspace, "_ports", (saver, web))
    job = setup.flow.prepare(owner, "workspace-a", [], "Hashing", True, "all-failed")
    await run_once(setup.jobs, HANDLERS, "worker")
    done = setup.jobs.get(owner, job.id)
    assert done.state == "needs_reconciliation"
    assert len(done.result["research"]["failed"]) == 3
    assert done.result["research"]["saved"] == []


async def test_cancellation_after_a_page_import_keeps_its_report_and_stops_later_work(
    db,
    clock,
    owner,
    setup,
    monkeypatch,
):
    set_budget(db, clock, owner)
    search = SimpleNamespace(
        search=AsyncMock(return_value=[{"url": f"https://example.org/{i}"} for i in range(3)])
    )
    web = WebResearch(db, clock, searxng=search)

    async def save(ctx, ws, url, request_id):
        saved = setup.sources.ingest(ctx, ws, SourceInput("text", url, ARTICLE), request_id)
        setup.jobs.cancel(owner, requested.id)
        return {"source_id": saved.source_id, "name": "Retained page", "url": url}

    saver = SimpleNamespace(save_url=AsyncMock(side_effect=save))
    model = AsyncMock()
    monkeypatch.setattr(agent_jobs, "call_policy", model)
    monkeypatch.setattr(workspace, "_ports", (saver, web))
    requested = setup.flow.prepare(owner, "workspace-a", [], "Hashing", True, "cancel-research")
    await run_once(setup.jobs, HANDLERS, "worker")
    done = setup.jobs.get(owner, requested.id)
    assert done.state == "cancelled"
    assert done.result["research"]["saved"][0]["name"] == "Retained page"
    assert saver.save_url.await_count == 1
    model.assert_not_awaited()
    assert any(
        s["name"] == "https://example.org/0"
        for s in setup.sources.list_sources(owner, "workspace-a")
    )
