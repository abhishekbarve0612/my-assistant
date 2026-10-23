"""Long threads keep what was said early (V4 task H7): once messages drop out of the history
window, the slow layer carries a summary (with a live model) or the owner's own dropped
messages (always), so a fact from message 5 of a 60-message thread is still in view."""

import asyncio
import json

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.agent.providers.demo import DemoModel
from assistant.app import create_app
from assistant.config import Settings
from assistant.conversations.summaries import SUMMARY_JOB, ThreadSummaries
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from model_fakes import (
    DONE,
    GatedModel,
    finished,
    make_service,
    make_thread,
    set_budget,
    text,
    usage,
)

FACT = "My exam is on 14 March and I can study 40 minutes a day."


def talk(services, ctx, thread: str, turns: int) -> DemoModel:
    model = DemoModel()
    services.conversations.models = {"conversation": model, "background": model}

    async def run():
        for i in range(turns):
            said = FACT if i == 2 else f"Question {i}: how does lock {i} behave?"
            started = services.conversations.start(ctx, thread, said, f"r{i}")
            await services.conversations._tasks[started["turn_id"]]

    asyncio.run(run())
    return model


def test_a_fact_from_message_five_stays_in_view_in_demo_mode(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    workspace = services.workspaces.create(ctx, "Locks", "w1")["id"]
    thread = services.workspaces.create_thread(ctx, workspace, "Locks", "tutor", "t1")["id"]
    model = talk(services, ctx, thread, 31)  # message 5 is the owner's third message

    last = model.requests[-1]
    history = json.dumps([m.content for m in last.messages])
    assert FACT not in history  # it has dropped out of the window...
    slow = last.system_text("slow")
    assert "Earlier in this thread" in slow and FACT in slow  # ...but not out of view
    # Two requests in the same block see the same slow layer, so the cache holds.
    assert model.requests[-3].system_text("slow") == model.requests[-2].system_text("slow")


@pytest.fixture
def live_background():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


async def test_a_live_summary_replaces_the_list_and_never_goes_backwards(
    db, clock, owner, live_background
):
    set_budget(db, clock, owner)
    chat = make_service(db, clock, GatedModel())
    thread = make_thread(db, clock, owner, "workspace-a")
    for i in range(23):  # 46 messages: the first 10 have dropped out of the window
        said = FACT if i == 2 else f"message {i}"
        turn = chat.start(owner, thread, said, f"r{i}")["turn_id"]
        await finished(chat, turn)
    summary = {"summary": "Exam on 14 March; 40 minutes a day."}
    model = GatedModel([text(json.dumps(summary)), usage(400, 60), DONE], paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    jobs = JobService(db, clock)
    summaries = ThreadSummaries(db, clock, jobs)

    before = summaries.block(owner, thread)
    assert "messages 1-10" in before and FACT in before
    assert await run_once(jobs, HANDLERS, "w1")
    sent = json.loads(model.requests[0].messages[0].content[0]["text"].split("\n", 1)[1])
    assert len(sent["messages"]) == 10 and sent["summary_so_far"] == ""

    after = summaries.block(owner, thread)
    assert "Summary of messages 1-10:\nExam on 14 March" in after
    assert FACT not in after  # covered by the summary now
    # A stale result for fewer messages does not replace the newer summary.
    with db.write() as conn:
        HANDLERS[SUMMARY_JOB].publish(
            type("J", (), {"payload": {"thread_id": thread}, "owner_id": owner.owner_id})(),
            {"upto": 4, "summary": "old", "at": "x"},
        )(conn)
    assert "Exam on 14 March" in summaries.block(owner, thread)
