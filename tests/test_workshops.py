"""Workshop Partner (V3 task E1): checked plans, hints that count, reviews that quote the
submission, and nothing ever runs his code."""

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from v3_support import HEADERS, live, prompt_of, run_jobs

CODE = """class RateLimiter {
  private final int capacity;
  private int tokens;
  boolean tryAcquire() { if (tokens > 0) { tokens--; return true; } return false; }
}"""


@pytest.fixture
def app(tmp_path, clock):
    return create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Spring", "w1")["id"]


@pytest.fixture
def models():
    from assistant.agent import jobs as agent_jobs

    agent_jobs.configure({})
    yield agent_jobs
    agent_jobs.configure({})


def step(title="Token bucket", checks=None, reference="A counter of tokens, refilled on a timer."):
    return {
        "title": title,
        "task": "Write a class that hands out tokens and refuses when none are left.",
        "checks": checks or ["Keeps a count of tokens", "tryAcquire returns false when empty"],
        "hints": [
            "What has to be remembered between calls?",
            "An int field that you decrement works.",
            "Check tokens > 0, decrement, return true; otherwise false.",
        ],
        "reference": reference,
    }


def plan(*steps):
    return {"steps": list(steps or (step(), step("Refill", ["Refills tokens over time"])))}


def review(*checks, summary="Solid start."):
    return {"summary": summary, "checks": list(checks)}


def test_a_checked_plan_opens_its_first_step_with_hints_and_reference_hidden(
    app, services, ctx, clock, workspace, models
):
    model = live(app, clock, ctx, models, plan())
    made = services.workshops.create(ctx, workspace, "c1", title="A rate limiter", brief="Spring")
    assert made["state"] == "preparing" and made["steps"] == []
    run_jobs(services)
    shown = services.workshops.get(ctx, made["id"])
    assert shown["state"] == "active" and "A rate limiter" in prompt_of(model)
    first, second = shown["steps"]
    assert first["state"] == "current" and second["state"] == "locked"
    assert first["hints"] == [] and first["hints_total"] == 3 and first["reference"] is None

    hinted = services.workshops.hint(ctx, first["id"], "h1")["steps"][0]
    assert hinted["hints"] == [
        {"level": "Nudge", "text": "What has to be remembered between calls?"}
    ]
    asked = services.workshops.show_reference(ctx, first["id"], "r1")["steps"][0]
    assert asked["reference"] and asked["reference_asked"]


def test_a_plan_whose_checks_need_running_is_never_shown(
    app, services, ctx, clock, workspace, models
):
    live(app, clock, ctx, models, plan(step(checks=["All the unit tests pass"]), step("Two")))
    made = services.workshops.create(ctx, workspace, "c1", title="A rate limiter")
    run_jobs(services)
    shown = services.workshops.get(ctx, made["id"])
    assert shown["state"] == "rejected" and shown["steps"] == []
    assert "needs the code run" in shown["problem"]


def test_without_a_model_he_writes_the_steps_and_ticks_the_checks(services, ctx, workspace, models):
    pending = services.workshops.create(ctx, workspace, "c0", title="Model plan")
    run_jobs(services)
    assert services.workshops.get(ctx, pending["id"])["state"] == "no_model"

    made = services.workshops.create(
        ctx, workspace, "c1", title="A rate limiter",
        steps=[{"title": "Bucket", "task": "Count tokens.",
                "checks": ["Has a counter", "Refuses at zero"]}],
    )  # fmt: skip
    (only,) = made["steps"]
    assert made["state"] == "active" and only["state"] == "current" and only["hints_total"] == 0
    after = services.workshops.submit(ctx, only["id"], CODE, "paste", "s1")
    run_jobs(services)
    sub = services.workshops.get(ctx, made["id"])["steps"][0]["submissions"][0]
    assert sub["state"] == "no_model"
    partly = services.workshops.self_check(ctx, sub["id"], [True, False], "k1")
    assert partly["steps"][0]["state"] == "current"
    services.workshops.submit(ctx, only["id"], CODE + "\n// zero", "paste", "s2")
    run_jobs(services)
    second = services.workshops.get(ctx, made["id"])["steps"][0]["submissions"][1]
    done = services.workshops.self_check(ctx, second["id"], [True, True], "k2")
    assert done["state"] == "finished" and done["steps"][0]["state"] == "done"
    assert after["id"] == made["id"]


def test_a_review_quotes_the_submission_counts_hints_and_opens_the_next_step(
    app, services, ctx, clock, workspace, models
):
    model = live(
        app, clock, ctx, models, plan(),
        review(
            {"index": 0, "result": "met", "quote": "private int tokens;", "message": "Good."},
            {"index": 1, "result": "met", "quote": "return false;", "message": "Right."},
        ),
    )  # fmt: skip
    made = services.workshops.create(ctx, workspace, "c1", title="A rate limiter")
    run_jobs(services)
    first = services.workshops.get(ctx, made["id"])["steps"][0]
    services.workshops.hint(ctx, first["id"], "h1")
    services.workshops.submit(ctx, first["id"], CODE, "file", "s1", filename="RateLimiter.java")
    run_jobs(services)
    assert "Hints used: 1 of 3." in prompt_of(model, 1)
    shown = services.workshops.get(ctx, made["id"])
    first, second = shown["steps"]
    sub = first["submissions"][0]
    assert sub["state"] == "reviewed" and sub["hints_used"] == 1
    assert first["state"] == "done" and first["reference"]  # shown once the step is done
    assert second["state"] == "current"
    attempt = services.learning.get_attempt(ctx, sub["attempt_id"])
    assert attempt["evidence_type"] == "artifact_submitted"  # submitted, never run
    assert "Hints used: 1 of 3." in attempt["feedback"][0]["text"]


@pytest.mark.parametrize(
    "checks",
    [
        [  # quotes nothing at all
            {"index": 0, "result": "not_met", "quote": "", "message": "Missing."},
            {"index": 1, "result": "not_met", "quote": "", "message": "Missing."},
        ],
        [  # a quote that is not in the submission
            {"index": 0, "result": "met", "quote": "AtomicInteger tokens", "message": "Good."},
            {"index": 1, "result": "met", "quote": "return false;", "message": "Right."},
        ],
        [  # skips a check
            {"index": 0, "result": "met", "quote": "private int tokens;", "message": "Good."},
        ],
    ],
)
def test_a_review_that_does_not_quote_properly_is_rejected(
    app, services, ctx, clock, workspace, models, checks
):
    live(app, clock, ctx, models, plan(), review(*checks))
    made = services.workshops.create(ctx, workspace, "c1", title="A rate limiter")
    run_jobs(services)
    first = services.workshops.get(ctx, made["id"])["steps"][0]
    services.workshops.submit(ctx, first["id"], CODE, "paste", "s1")
    run_jobs(services)
    step_ = services.workshops.get(ctx, made["id"])["steps"][0]
    assert step_["submissions"][0]["state"] == "rejected" and step_["state"] == "current"


def test_routes_and_limits(app, services, ctx, workspace, models):
    client = TestClient(app)
    made = client.post(
        f"/api/v1/workspaces/{workspace}/workshops",
        json={"title": "Outbox", "request_id": "c1",
              "steps": [{"title": "Table", "task": "Add the table.", "checks": ["Has a table"]}]},
        headers=HEADERS,
    )  # fmt: skip
    assert made.status_code == 201
    step_id = made.json()["steps"][0]["id"]
    with pytest.raises(DomainError):
        services.workshops.hint(ctx, step_id, "h1")  # he wrote no hints
    sent = client.post(
        f"/api/v1/workshop-steps/{step_id}/submissions",
        json={"content": "--- a/x\n+++ b/x\n+CREATE TABLE outbox", "kind": "diff",
              "request_id": "s1"},
        headers=HEADERS,
    )  # fmt: skip
    assert sent.status_code == 201
    again = client.post(
        f"/api/v1/workshop-steps/{step_id}/submissions",
        json={"content": "more", "request_id": "s2"},
        headers=HEADERS,
    )
    assert again.status_code == 409  # the last one is still waiting for review
    listed = client.get(f"/api/v1/workspaces/{workspace}/workshops").json()["items"]
    assert [w["title"] for w in listed] == ["Outbox"]
