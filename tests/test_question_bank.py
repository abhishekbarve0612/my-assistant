"""The interview question bank (V2 task B7): import with duplicate detection, versions, bulk
approval, and questions added by hand."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.interview.extract import classify, extract_questions, normalize, similarity
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.worker import run_once
from assistant.sources.html import extract_markdown, extract_text
from assistant.sources.models import SourceInput

HEADERS = {"X-Assistant-Request": "1"}

JAVA = b"""# Java interview questions

## Collections

1. What is the difference between HashMap and ConcurrentHashMap?
2. How does HashMap work internally?
   A: buckets, hashing, and treeification after 8 entries.
3. Explain fail-fast vs fail-safe iterators

## Spring Boot

- Q: What does @SpringBootApplication do?
- What is dependency injection
- Notes about my prep week
"""

DSA = b"""DSA practice

Q1. Reverse a linked list in place.
Q2) Find the longest substring without repeating characters.
Answer: sliding window with a hash set.
Given an array of integers, return indices of the two numbers that add up to a target?
"""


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
    return services.workspaces.create(ctx, "Interview prep", "w1")["id"]


def upload(services, ctx, workspace, name, data, request_id):
    kind = "markdown" if name.endswith(".md") else "text"
    return services.sources.ingest(
        ctx, workspace, SourceInput(kind, name, data), request_id
    ).source_id


def run_jobs(services) -> None:
    async def drain():
        while await run_once(services.jobs, HANDLERS, "test-worker"):
            pass

    asyncio.run(drain())


def import_files(services, app, ctx, source_ids, request_id) -> dict:
    from assistant.interview.imports import enqueue_import

    job = enqueue_import(
        app.state.db,
        services.jobs,
        ctx,
        source_ids=source_ids,
        folder_id=None,
        request_id=request_id,
    )
    run_jobs(services)
    finished = services.jobs.get(ctx, job.id)
    assert finished.state == "succeeded", finished
    return finished.result


# The parser


def test_the_parser_finds_marked_listed_and_asked_questions():
    found = [c.text for c in extract_questions(extract_markdown(JAVA))]
    assert found == [
        "What is the difference between HashMap and ConcurrentHashMap?",
        "How does HashMap work internally?",
        "Explain fail-fast vs fail-safe iterators",
        "What does @SpringBootApplication do?",
        "What is dependency injection",
    ]
    dsa = [c.text for c in extract_questions(extract_text(DSA))]
    assert dsa == [
        "Reverse a linked list in place.",
        "Find the longest substring without repeating characters.",
        "Given an array of integers, return indices of the two numbers that add up to a target?",
    ]


def test_matching_ignores_numbering_punctuation_and_filler_words():
    a = normalize("1. What is the difference between HashMap and ConcurrentHashMap?")
    b = normalize("Q: Difference between HashMap & ConcurrentHashMap")
    assert similarity(a, b) == 1.0
    reworded = normalize("What is the difference between HashMap, Hashtable and ConcurrentHashMap?")
    assert 0.6 <= similarity(a, reworded) < 0.85
    assert similarity(a, normalize("How does garbage collection work in the JVM?")) < 0.6


def test_kinds_come_from_the_file_heading_then_the_question():
    assert (
        classify("Explain fail-fast iterators", "java-questions.md", "Collections") == "java_spring"
    )
    assert classify("Design a URL shortener", "notes.md", "") == "hld"
    assert classify("Design a parking lot", "notes.md", "") == "lld"
    assert classify("Tell me about a time you disagreed with your manager", "x", "") == "hr"
    assert classify("Reverse a linked list", "x", "") == "dsa"
    assert classify("Something unrelated entirely", "x", "") == "unsorted"


# Imports


def test_import_adds_new_questions_as_pending_and_reimporting_adds_nothing(
    services, app, ctx, workspace
):
    java = upload(services, ctx, workspace, "java.md", JAVA, "u1")
    dsa = upload(services, ctx, workspace, "dsa.txt", DSA, "u2")
    report = import_files(services, app, ctx, [java, dsa], "i1")
    assert (report["new"], report["versions"], report["duplicates"]) == (8, 0, 0)
    questions = services.question_bank.list(ctx)
    assert {q["state"] for q in questions} == {"pending"}
    kinds = {q["text"]: (q["kind"], q["topic"]) for q in questions}
    assert kinds["How does HashMap work internally?"] == ("java_spring", "Collections")
    assert kinds["Reverse a linked list in place."][0] == "dsa"
    assert questions[0]["sources"][0]["name"] in {"java.md", "dsa.txt"}

    again = import_files(services, app, ctx, [java, dsa], "i2")
    assert (again["new"], again["versions"], again["duplicates"]) == (0, 0, 8)
    assert len(services.question_bank.list(ctx)) == 8


def test_a_grown_file_adds_only_its_new_questions_and_rewording_makes_a_version(
    services, app, ctx, workspace
):
    java = upload(services, ctx, workspace, "java.md", JAVA, "u1")
    import_files(services, app, ctx, [java], "i1")
    grown = (
        JAVA.replace(
            b"1. What is the difference between HashMap and ConcurrentHashMap?",
            b"1. What is the difference between HashMap, Hashtable and ConcurrentHashMap?",
        )
        + b"- Why are Strings immutable in Java?\n"
    )
    upload(services, ctx, workspace, "java.md", grown, "u2")  # a new revision of the same file
    report = import_files(services, app, ctx, [java], "i2")
    assert (report["new"], report["versions"], report["duplicates"]) == (1, 1, 4)
    [versioned] = [q for q in services.question_bank.list(ctx) if q["pending_version"]]
    assert versioned["text"].startswith("What is the difference between HashMap and")
    assert "Hashtable" in versioned["pending_version"]["text"]


def test_a_question_in_two_files_is_stored_once_with_both(services, app, ctx, workspace):
    first = upload(services, ctx, workspace, "a.md", b"- How does HashMap work internally?\n", "u1")
    second = upload(
        services, ctx, workspace, "b.txt", b"Q: how does a HashMap work internally\n", "u2"
    )
    import_files(services, app, ctx, [first, second], "i1")
    [question] = services.question_bank.list(ctx)
    assert [s["name"] for s in question["sources"]] == ["a.md", "b.txt"]


def test_deleting_a_file_keeps_its_approved_questions(services, app, ctx, workspace):
    java = upload(services, ctx, workspace, "java.md", JAVA, "u1")
    import_files(services, app, ctx, [java], "i1")
    ids = [q["id"] for q in services.question_bank.list(ctx)]
    services.question_bank.decide(ctx, [{"question_id": i, "action": "approve"} for i in ids], "d1")
    services.sources.delete_source(ctx, java, "del")
    kept = services.question_bank.list(ctx, state="approved")
    assert len(kept) == 5 and all(q["sources"] == [] for q in kept)


# Approval and sessions


def test_only_approved_questions_reach_sessions_unless_allowed(services, app, ctx, workspace):
    dsa = upload(services, ctx, workspace, "dsa.txt", DSA, "u1")
    import_files(services, app, ctx, [dsa], "i1")
    bank = services.question_bank
    assert bank.approved(ctx, "dsa") == []
    assert len(bank.approved(ctx, "dsa", include_pending=True)) == 3
    first, second, third = bank.list(ctx)
    bank.decide(
        ctx,
        [
            {"question_id": first["id"], "action": "approve"},
            {"question_id": second["id"], "action": "retire"},
        ],
        "d1",
    )
    assert [q["id"] for q in bank.approved(ctx, "dsa")] == [first["id"]]
    assert bank.get(ctx, second["id"])["state"] == "retired"
    assert bank.get(ctx, third["id"])["state"] == "pending"
    # A retired question is still recognised, so re-importing does not bring it back.
    report = import_files(services, app, ctx, [dsa], "i2")
    assert report["new"] == 0


def test_pending_versions_can_be_approved_rejected_or_separated(services, app, ctx, workspace):
    bank = services.question_bank
    base = bank.add(
        ctx,
        text="Reverse a singly linked list",
        kind="dsa",
        topic="Linked lists",
        request_id="a1",
    )
    assert base["state"] == "approved"

    def offer(text: str, name: str, request_id: str) -> None:
        source = upload(services, ctx, workspace, name, f"- {text}\n".encode(), f"u-{request_id}")
        import_files(services, app, ctx, [source], request_id)

    offer("Reverse a singly linked list recursively", "v1.md", "i1")
    assert bank.get(ctx, base["id"])["pending_version"]["version"] == 2
    bank.decide(ctx, [{"question_id": base["id"], "action": "approve"}], "d1")
    approved = bank.get(ctx, base["id"])
    assert (approved["version"], approved["text"]) == (
        2,
        "Reverse a singly linked list recursively",
    )

    offer("Reverse a singly linked list iteratively in place", "v2.md", "i2")
    bank.decide(ctx, [{"question_id": base["id"], "action": "reject_version"}], "d2")
    assert bank.get(ctx, base["id"])["pending_version"] is None
    offer("Reverse a singly linked list iteratively in place", "v2b.md", "i3")
    assert bank.get(ctx, base["id"])["pending_version"] is None  # rejected wording stays known

    offer("Reverse a doubly linked list recursively", "v3.md", "i4")
    result = bank.decide(ctx, [{"question_id": base["id"], "action": "separate"}], "d3")
    separate = next(q for q in result["questions"] if q["id"] != base["id"])
    assert separate["state"] == "pending"
    assert separate["text"] == "Reverse a doubly linked list recursively"
    assert [s["name"] for s in separate["sources"]] == ["v3.md"]
    assert bank.get(ctx, base["id"])["pending_version"] is None
    with pytest.raises(DomainError):
        bank.decide(ctx, [{"question_id": base["id"], "action": "separate"}], "d4")


def test_adding_by_hand_refuses_a_duplicate_and_editing_makes_a_version(services, ctx):
    bank = services.question_bank
    made = bank.add(
        ctx, text="Design a rate limiter for an API", kind="hld", topic="Basics", request_id="a1"
    )
    with pytest.raises(DomainError) as refused:
        bank.add(
            ctx,
            text="design a rate-limiter for an API?",
            kind="hld",
            topic="Basics",
            request_id="a2",
        )
    assert refused.value.details == {"question_id": made["id"]}
    with pytest.raises(DomainError):
        bank.add(ctx, text="Short?", kind="hld", topic="Basics", request_id="a3")
    with pytest.raises(DomainError):
        bank.add(ctx, text="A long enough question here", kind="poetry", topic="x", request_id="a4")
    edited = bank.update(
        ctx,
        made["id"],
        {"text": "Design a distributed rate limiter", "level": "intermediate"},
        "e1",
    )
    assert (edited["version"], edited["level"]) == (2, "intermediate")


def test_routes_scope_to_the_owner_and_import_through_the_api(app, services, ctx, workspace):
    with TestClient(app) as client:
        java = upload(services, ctx, workspace, "java.md", JAVA, "u1")
        started = client.post(
            "/api/v1/interview/imports",
            json={"source_ids": [java], "request_id": "r1"},
            headers=HEADERS,
        )
        assert started.status_code == 202
        assert (
            client.post(
                "/api/v1/interview/imports",
                json={"source_ids": ["nope"], "request_id": "r2"},
                headers=HEADERS,
            ).status_code
            == 404
        )
        run_jobs(services)
        assert client.get(f"/api/v1/jobs/{started.json()['id']}").json()["result"]["new"] == 5
        pending = client.get("/api/v1/interview/questions", params={"state": "pending"}).json()
        ids = [q["id"] for q in pending["items"]]
        decided = client.post(
            "/api/v1/interview/questions/decide",
            json={
                "decisions": [{"question_id": i, "action": "approve"} for i in ids],
                "request_id": "r3",
            },
            headers=HEADERS,
        )
        assert decided.status_code == 200
        added = client.post(
            "/api/v1/interview/questions",
            json={
                "text": "Explain the bean lifecycle in Spring",
                "kind": "java_spring",
                "topic": "Spring Boot",
                "request_id": "r4",
            },
            headers=HEADERS,
        )
        assert added.status_code == 201
        changed = client.patch(
            f"/api/v1/interview/questions/{added.json()['id']}",
            json={"kind": "lld", "request_id": "r5"},
            headers=HEADERS,
        )
        assert changed.json()["kind"] == "lld"
        assert len(client.get("/api/v1/interview/questions").json()["items"]) == 6


# The model pass, for files the rules can't read

MESSY = (
    b"Interview with Acme, round 2. They started with the difference between an abstract "
    b"class and an interface in Java, then moved to designing a URL shortener for a "
    b"million users a day.\n"
)


@pytest.fixture
def no_models():
    from assistant.agent import jobs as agent_jobs

    yield agent_jobs
    agent_jobs.configure({})


def live(agent_jobs, *calls):
    from model_fakes import GatedModel

    model = GatedModel(*calls, paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


def reply(data: dict) -> list:
    import json

    from model_fakes import DONE, text, usage

    return [text(json.dumps(data)), usage(300, 60), DONE]


def test_without_a_model_a_messy_file_is_reported_not_guessed(services, app, ctx, workspace):
    messy = upload(services, ctx, workspace, "acme.txt", MESSY, "u1")
    report = import_files(services, app, ctx, [messy], "i1")
    assert report["new"] == 0 and report["no_questions_found"] == ["acme.txt"]


def test_the_model_reads_a_messy_file_in_its_own_words_only(
    services, app, ctx, workspace, clock, no_models
):
    from model_fakes import set_budget

    set_budget(app.state.db, clock, ctx)
    messy = upload(services, ctx, workspace, "acme.txt", MESSY, "u1")
    model = live(
        no_models,
        reply(
            {
                "questions": [
                    {
                        "text": "the difference between an abstract class and an interface in Java",
                        "location_id": "top",
                    },
                    {
                        "text": "designing a URL shortener for a million users a day",
                        "location_id": "top",
                    },
                ]
            }
        ),
        reply(
            {
                "questions": [
                    {"text": "How would you shard the URL table?", "location_id": "top"},
                ]
            }
        ),
    )
    report = import_files(services, app, ctx, [messy], "i1")
    assert report["new"] == 2 and model.dispatches == 1
    kinds = sorted(q["kind"] for q in services.question_bank.list(ctx))
    assert kinds == ["hld", "java_spring"]

    # An invented question is rejected, and nothing from that answer is stored.
    report = import_files(services, app, ctx, [messy], "i2")  # rules find nothing again
    assert report["new"] == 0 and report["duplicates"] == 0
    assert report["model_problems"][0]["source"] == "acme.txt"
    assert len(services.question_bank.list(ctx)) == 2
