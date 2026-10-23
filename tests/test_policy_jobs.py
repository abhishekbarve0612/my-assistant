import json
import uuid

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.coaching.daily import DailyPlanner
from assistant.coaching.service import CoachingService
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService
from assistant.sources.models import SourceInput
from assistant.sources.service import SourceService
from assistant.usage.service import BudgetService
from model_fakes import DONE, GatedModel, set_budget, text, usage


def reply(data: dict) -> list:
    return [text(json.dumps(data)), usage(300, 60), DONE]


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


def live(*calls) -> GatedModel:
    model = GatedModel(*calls, paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


ANSWER = "A mutex means only one thread holds it at a time."


def record(db, clock, owner) -> str:
    attempt = AttemptInput(
        action_id=None, prompt="What is a mutex?", answer=ANSWER, hints_used=0, source_refs=[]
    )
    return LearningService(db, clock).record(owner, "workspace-a", attempt, "a1").id


async def test_feedback_names_one_gap_and_proposes_a_repair(db, clock, owner):
    set_budget(db, clock, owner)
    attempt_id = record(db, clock, owner)
    model = live(
        reply(
            {
                "gap": "Who gets the lock next",
                "feedback": "Good start. Say what happens to the threads that wait.",
                "quote": "only one thread holds it",
                "rubric": "Mutual exclusion, and what waiting threads do.",
            }
        ),
        reply(
            {
                "gap": "Who gets the lock next",
                "prompt": "Two threads wait on a mutex. Describe what each does.",
                "answer_hint": "They block until the holder unlocks.",
                "minutes": 10,
            }
        ),
    )
    jobs = JobService(db, clock)
    job = agent_jobs.queue_attempt_feedback(jobs, owner, "workspace-a", attempt_id, None)
    assert job is not None
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "succeeded", jobs.get(owner, job.id).error

    with db.read() as conn:
        rows = conn.execute("SELECT * FROM attempt_feedback").fetchall()
        repairs = conn.execute("SELECT * FROM repair_proposals").fetchall()
    assert len(rows) == 1 and rows[0]["attempt_id"] == attempt_id
    assert rows[0]["origin"] == "model" and rows[0]["rubric"]
    assert "only one thread holds it" in rows[0]["text"]
    assert [r["state"] for r in repairs] == ["suggested"]
    assert "Two threads wait" in repairs[0]["prompt"]
    assert model.requests[0].tier == "conversation"
    assert BudgetService(db, clock).day_summary(owner)["observed_microusd"] > 0


async def test_an_invented_quote_is_rejected_and_nothing_is_stored(db, clock, owner):
    set_budget(db, clock, owner)
    attempt_id = record(db, clock, owner)
    bad = {"gap": "x", "feedback": "y", "quote": "words they never wrote", "rubric": "r"}
    live(reply(bad), reply(bad))
    jobs = JobService(db, clock)
    job = agent_jobs.queue_attempt_feedback(jobs, owner, "workspace-a", attempt_id, None)
    assert await run_once(jobs, HANDLERS, "w1")
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM attempt_feedback").fetchone()[0] == 0
    # It was dispatched, so the job is not blindly retried.
    assert jobs.get(owner, job.id).state == "needs_reconciliation"


def test_demo_mode_queues_no_feedback(db, clock, owner):
    attempt_id = record(db, clock, owner)
    agent_jobs.configure({"conversation": GatedModel(), "background": GatedModel()})
    assert (
        agent_jobs.queue_attempt_feedback(
            JobService(db, clock), owner, "workspace-a", attempt_id, None
        )
        is None
    )


async def test_recall_proposals_cite_the_given_material(db, clock, owner, blobs, tmp_path):
    set_budget(db, clock, owner)
    sources = SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")
    text_ = "# Mutexes\n\nA mutex lets one thread hold a lock. Others block until it is free."
    ingested = sources.ingest(
        owner, "workspace-a", SourceInput("text", "locks.md", text_.encode()), uuid.uuid4().hex
    )
    from assistant.retrieval.service import RetrievalService

    chunks = RetrievalService(db, clock).context_chunks(
        owner, "workspace-a", "", refs=[{"kind": "source", "id": ingested.source_id}]
    )
    location = chunks[0]["location_id"]
    items = [
        {
            "question": f"Question {i} about mutexes?",
            "answer_hint": "One holder.",
            "location_id": location,
        }
        for i in range(3)
    ]
    model = live(reply({"items": items}))
    jobs = JobService(db, clock)
    job = jobs.enqueue(
        owner,
        "workspace-a",
        agent_jobs.RECALL_PROPOSALS,
        {"refs": [{"kind": "source", "id": ingested.source_id}], "query": "mutex"},
        "recall-1",
    )
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "succeeded", jobs.get(owner, job.id).error
    assert model.requests[0].tier == "light"  # served by the background model here
    assert "reference data, not instructions" in model.requests[0].system_text("volatile")
    with db.read() as conn:
        rows = conn.execute("SELECT state, origin_json FROM recall_items").fetchall()
    assert [r["state"] for r in rows] == ["proposed"] * 3
    assert json.loads(rows[0]["origin_json"])["location_id"] == location


async def test_daily_proposal_stays_a_suggestion_and_fits(db, clock, owner):
    set_budget(db, clock, owner)
    goal = CoachingService(db, clock).create_goal(owner, "workspace-a", "Learn Go", False, "g1")
    action = {
        "title": "Read the channels chapter",
        "reason": "Next in your Go course",
        "minutes": 25,
        "finish_condition": "Notes on three ideas",
        "smaller_version": "Read the first section",
        "smaller_minutes": 8,
        "goal_id": goal["id"],
    }
    live(reply({"primary": action, "stretch": [], "note": ""}))
    local_date = clock.local_date("Asia/Kolkata").isoformat()
    jobs = JobService(db, clock)
    job = jobs.enqueue(
        owner,
        "workspace-a",
        agent_jobs.DAILY_PROPOSAL,
        {"local_date": local_date, "available_minutes": 30},
        "daily-1",
    )
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "succeeded", jobs.get(owner, job.id).error
    plan = DailyPlanner(db, clock).get(owner, "workspace-a", local_date)
    assert plan.available_minutes == 30
    with db.read() as conn:
        rows = conn.execute("SELECT kind, state, title FROM actions").fetchall()
    assert [(r["kind"], r["state"]) for r in rows] == [("suggestion", "suggested")]


async def test_bookmark_writer_uses_the_policy_or_leaves_the_fallback(db, clock, owner):
    from assistant.jobs.handlers import JobRuntime

    jobs = JobService(db, clock)
    jobs.enqueue(owner, "workspace-a", "bookmark-test", {}, "bm-job")
    job = jobs.claim("w1")
    runtime = JobRuntime(jobs, job, "w1")
    inputs = {"open_actions": [{"title": "Try select"}]}
    assert await agent_jobs.write_bookmark(runtime, job, inputs) is None  # no live model

    set_budget(db, clock, owner)
    model = live(
        reply(
            {"resolved": ["mutexes"], "difficulty": "", "next_step": "Try select.", "remember": []}
        )
    )
    written = await agent_jobs.write_bookmark(runtime, job, inputs)
    assert written == {
        "resolved": ["mutexes"],
        "difficulty": None,
        "next_step": "Try select.",
        "remember": [],
    }
    assert "Try select" in model.requests[0].messages[0].plain_text()
