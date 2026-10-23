"""Background work nobody waits on goes through the batch API (V4 task H5): the job waits
without using up attempts, each call is sent once, charged once at the batch rate, and a
job with several calls picks each one up again after waiting."""

import json

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.agent.contracts import Capabilities, ModelEvent
from assistant.agent.costs import charge_from_usage
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService
from assistant.usage.service import BudgetService
from model_fakes import DONE, PAID_MODEL, set_budget, text

ANSWER = "A mutex means only one thread holds it at a time."
FEEDBACK = {
    "gap": "Who gets the lock next",
    "feedback": "Good start. Say what happens to the threads that wait.",
    "quote": "only one thread holds it",
    "rubric": "Mutual exclusion, and what waiting threads do.",
}
REPAIR = {
    "gap": "Who gets the lock next",
    "prompt": "Two threads wait on a mutex. Describe what each does.",
    "answer_hint": "They block until the holder unlocks.",
    "minutes": 10,
}


class BatchModel:
    """A paid model that takes batches. Results arrive when `ready` is set."""

    def __init__(self, *replies: dict) -> None:
        self.model = PAID_MODEL
        self.capabilities = Capabilities(native_tools=True, usage=True, paid=True, batch=True)
        self.replies = list(replies)
        self.submitted: dict[str, list] = {}
        self.ready = False
        self.streamed = 0
        self.polls = 0

    async def stream(self, request):
        self.streamed += 1
        yield ModelEvent("failed", {"code": "unexpected", "message": "streamed"})

    async def submit_batch(self, request, custom_id: str) -> str:
        data = self.replies.pop(0)
        part = {"model": PAID_MODEL, "input_tokens": 1000, "output_tokens": 200, "batch": True}
        usage = ModelEvent("usage", {"parts": [part], "web_searches": 0, "final": True})
        self.submitted[custom_id] = [text(json.dumps(data)), usage, DONE]
        return f"batch-{len(self.submitted)}"

    async def batch_events(self, request, batch_id: str, custom_id: str):
        self.polls += 1
        return self.submitted[custom_id] if self.ready else None


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


def queue(db, clock, owner, jobs: JobService):
    attempt = AttemptInput(
        action_id=None, prompt="What is a mutex?", answer=ANSWER, hints_used=0, source_refs=[]
    )
    attempt_id = LearningService(db, clock).record(owner, "workspace-a", attempt, "a1").id
    payload = {"attempt_id": attempt_id, "no_rush": True}
    return jobs.enqueue(owner, "workspace-a", agent_jobs.ATTEMPT_FEEDBACK, payload, "fb1")


async def test_a_no_rush_job_waits_for_its_batch_and_is_charged_once(db, clock, owner):
    set_budget(db, clock, owner)
    model = BatchModel(FEEDBACK, REPAIR)
    agent_jobs.configure({"conversation": model, "background": model})
    jobs = JobService(db, clock)
    job = queue(db, clock, owner, jobs)

    # First run: the feedback call is submitted and the job waits, with its hold in place.
    assert await run_once(jobs, HANDLERS, "w1")
    waiting = jobs.get(owner, job.id)
    assert waiting.state == "queued" and waiting.attempts == 0
    assert len(model.submitted) == 1 and model.streamed == 0
    assert not await run_once(jobs, HANDLERS, "w1")  # not due yet

    # Still running at the provider: the job waits longer.
    clock.advance(seconds=61)
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "queued" and model.polls == 1

    # Feedback is in; the repair call is submitted next and the job waits again.
    model.ready = True
    clock.advance(seconds=121)
    assert await run_once(jobs, HANDLERS, "w1")
    assert jobs.get(owner, job.id).state == "queued" and len(model.submitted) == 2

    # Both in: the job reads the stored feedback again, collects the repair and finishes.
    clock.advance(seconds=61)
    assert await run_once(jobs, HANDLERS, "w1")
    done = jobs.get(owner, job.id)
    assert done.state == "succeeded", done.error
    assert done.attempts == 1 and model.streamed == 0

    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM attempt_feedback").fetchone()[0] == 1
        repairs = conn.execute("SELECT prompt FROM repair_proposals").fetchall()
        calls = conn.execute("SELECT state, reconciled FROM model_batches").fetchall()
        holds = conn.execute("SELECT state, actual_microusd FROM budget_reservations").fetchall()
    assert "Two threads wait" in repairs[0]["prompt"]
    assert [(c["state"], c["reconciled"]) for c in calls] == [("ended", 1), ("ended", 1)]
    # Two calls, two holds, each settled once at the batch rate.
    assert len(holds) == 2 and all(h["state"] != "held" for h in holds)
    charged = BudgetService(db, clock).day_summary(owner)["observed_microusd"]
    assert charged == sum(h["actual_microusd"] for h in holds) > 0
    full = {"model": PAID_MODEL, "input_tokens": 1000, "output_tokens": 200}
    each = charge_from_usage({"parts": [full], "final": True})
    assert charged == pytest.approx(each, rel=0.01)  # two calls at half price


async def test_without_no_rush_the_same_job_streams(db, clock, owner):
    set_budget(db, clock, owner)
    model = BatchModel()
    agent_jobs.configure({"conversation": model, "background": model})
    jobs = JobService(db, clock)
    attempt = AttemptInput(
        action_id=None, prompt="What is a mutex?", answer=ANSWER, hints_used=0, source_refs=[]
    )
    attempt_id = LearningService(db, clock).record(owner, "workspace-a", attempt, "a1").id
    agent_jobs.queue_attempt_feedback(jobs, owner, "workspace-a", attempt_id, None)
    assert await run_once(jobs, HANDLERS, "w1")
    assert model.streamed == 1 and model.submitted == {}
