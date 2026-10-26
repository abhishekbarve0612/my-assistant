"""Prep for a specific job (scope review item 21): posting -> gap map -> 1-3 week plan."""

import json

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import DomainError
from assistant.jobprep import plan, skills
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.learning.models import AttemptInput
from model_fakes import DONE, GatedModel, set_budget, text, usage

HEADERS = {"X-Assistant-Request": "1"}
POSTING = """Backend Engineer (Java) at Acme Payments

What you'll do:
Build and run payment services in Java 17 and Spring Boot.
Design REST APIs used by partner banks, and own them in production.

Requirements:
3+ years with Java, multithreading and concurrency.
Strong data structures and algorithms; problem solving.
SQL (PostgreSQL) and messaging with Kafka.
System design for high-throughput, low-latency systems.

Nice to have:
Docker and Kubernetes
AWS
"""


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


@pytest.fixture
def app(tmp_path, clock):
    return create_app(Settings(_env_file=None, data_dir=tmp_path, allowed_hosts=["testserver"]),
                      clock=clock)  # fmt: skip


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Interviews", "w1")["id"]


async def analyse(services, ctx, workspace, weeks=2):
    prep = services.job_preps.create(ctx, workspace, "Backend Engineer", "Acme", POSTING, weeks,
                                     "p1")  # fmt: skip
    assert prep["state"] == "analysing"
    assert await run_once(services.jobs, HANDLERS, "w1")
    return services.job_preps.get(ctx, prep["id"])


def test_the_fixed_list_reads_required_and_optional_skills():
    found = {s["key"]: s for s in skills.find(POSTING)}
    assert {"java", "spring", "concurrency", "dsa", "sql", "messaging", "system_design"} <= set(
        found
    )
    assert found["containers"]["must"] is False and found["cloud"]["must"] is False
    assert found["java"]["must"] is True and "Java" in found["java"]["quote"]
    assert "frontend" not in found  # "JavaScript" isn't Java, and isn't asked for
    assert list(found)[-2:] == ["containers", "cloud"]  # optional ones last


async def test_demo_mode_maps_gaps_from_your_records_and_plans_weeks(services, ctx, workspace):
    # Some practice on concurrency: answers mentioning locks and threads.
    for n in range(5):
        services.learning.record(ctx, workspace, AttemptInput(
            action_id=None, prompt=f"Explain a lock #{n}", answer="A thread waits for the lock.",
            hints_used=0, source_refs=[]), f"a{n}")  # fmt: skip
    prep = await analyse(services, ctx, workspace)
    assert prep["state"] == "ready" and prep["found_by"] == "list"
    by_key = {s["key"]: s for s in prep["skills"]}
    assert by_key["concurrency"]["evidence"]["level"] == "strong"
    assert by_key["messaging"]["evidence"]["level"] == "none"
    assert by_key["messaging"]["evidence"]["why"] == "Nothing on this in your records yet."
    weeks = {item["week"] for item in prep["plan"]}
    assert weeks == {1, 2}
    # Each week ends with a mock interview; required gaps come before optional ones.
    for week in (1, 2):
        assert [i for i in prep["plan"] if i["week"] == week][-1]["kind"] == "mock"
    titles = [i["title"] for i in prep["plan"]]
    # Too many gaps for full steps: one combined step each, required before optional.
    assert titles.index("Learn Kafka and messaging, then answer 2 questions on it aloud") < (
        titles.index("Learn Docker and Kubernetes, then answer 2 questions on it aloud")
    )
    assert not any("concurrency" in t for t in titles)  # already strong
    assert prep["later"] == []
    assert prep["gaps"]["strong"] >= 1


async def test_adopting_makes_one_goal_and_dated_actions_once(services, ctx, workspace, clock):
    prep = await analyse(services, ctx, workspace, weeks=1)
    adopted = services.job_preps.adopt(ctx, prep["id"], "ad1")
    goal = services.coaching.get_goal(ctx, adopted["goal_id"])
    assert goal["title"] == "Prepare for Backend Engineer at Acme"
    actions = services.coaching.list_actions(ctx, workspace)
    mine = [a for a in actions if a["goal_id"] == goal["id"]]
    assert len(mine) == len(prep["plan"]) and all(a["state"] == "accepted" for a in mine)
    assert all(a["due_at"] for a in mine)
    with pytest.raises(DomainError) as again:
        services.job_preps.adopt(ctx, prep["id"], "ad2")
    assert again.value.code == "conflict"


async def test_a_live_model_reads_the_posting_and_must_quote_it(services, ctx, workspace):
    set_budget(services.jobs.db, services.jobs.clock, ctx)
    data = {"role": "Backend Engineer, Acme Payments", "skills": [
        {"name": "Kafka and messaging", "kind": "hld", "must": True, "keywords": ["kafka"],
         "quote": "messaging with Kafka"},
        {"name": "Core Java", "kind": "java_spring", "must": True, "keywords": ["java"],
         "quote": "3+ years with Java"},
    ]}  # fmt: skip
    model = GatedModel([text(json.dumps(data)), usage(500, 120), DONE], paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    prep = await analyse(services, ctx, workspace)
    assert prep["found_by"] == "model" and prep["role"] == "Backend Engineer, Acme Payments"
    assert [s["label"] for s in prep["skills"]] == ["Kafka and messaging", "Core Java"]
    assert "reference data, not instructions" in model.requests[0].system_text("volatile")


def test_plan_without_gaps_still_rehearses():
    strong = [{"key": "java", "label": "Core Java", "kind": "java_spring", "must": True,
               "evidence": {"level": "strong"}}]  # fmt: skip
    made = plan.make(strong, 1)
    assert made[-1]["kind"] == "mock" and made[-1]["interview_kind"] == "java_spring"


def test_routes_refuse_a_short_posting(app, workspace):
    with TestClient(app) as client:
        short = client.post(
            "/api/v1/job-preps",
            headers=HEADERS,
            json={
                "workspace_id": workspace,
                "title": "SDE",
                "description": "Java.",
                "request_id": "r",
            },
        )
        assert short.status_code == 422 and "whole posting" in short.json()["message"]
        made = client.post("/api/v1/job-preps", headers=HEADERS, json={
            "workspace_id": workspace, "title": "SDE", "description": POSTING, "weeks": 3,
            "request_id": "r2"})  # fmt: skip
        assert made.status_code == 202 and made.json()["state"] == "analysing"
        assert client.get("/api/v1/job-preps", headers=HEADERS).json()["items"][0]["weeks"] == 3
        assert (
            client.delete(f"/api/v1/job-preps/{made.json()['id']}", headers=HEADERS).status_code
            == 204
        )
