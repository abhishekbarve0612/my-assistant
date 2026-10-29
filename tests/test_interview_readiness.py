"""Interview readiness (V2 task B11): medians from stored scores, honest confidence labels,
and gaps offered as suggestions that only the owner turns into work."""

import re
import statistics
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.clock import stamp
from assistant.sources.models import SourceInput

HEADERS = {"X-Assistant-Request": "1"}
DSA = ["approach", "correctness", "complexity", "edge_cases", "communication"]
# Wording that would predict a hiring result.
PREDICTIONS = re.compile(r"\b(hire|hired|offer|pass|passed|fail|ready for|will get)\b", re.I)


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path, allowed_hosts=["testserver"])


@pytest.fixture
def app(settings, clock):
    return create_app(settings, clock=clock)


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "Interview prep", "w1")["id"]


@pytest.fixture
def questions(services, ctx):
    bank = services.question_bank
    made = [
        ("Reverse a singly linked list", "dsa", "Linked lists"),
        ("Find the middle node of a linked list", "dsa", "Linked lists"),
        ("Merge two sorted arrays", "dsa", "Arrays"),
        ("Explain how a HashMap handles collisions", "java_spring", "Collections"),
    ]
    return [
        bank.add(ctx, text=t, kind=k, topic=topic, request_id=f"q{n}")["id"]
        for n, (t, k, topic) in enumerate(made)
    ]


def scored_session(app, services, ctx, workspace, kind, values, *, days_ago=0, gap="", n=0):
    """An ended session with one reviewed question and its scores, written directly."""
    session = services.interviews.start(ctx, workspace, kind=kind, request_id=f"s{kind}{n}")
    services.interviews.end(ctx, session["id"], f"e{kind}{n}")
    question = session["question"]["id"]
    when = stamp(services.interviews.clock.now() - timedelta(days=days_ago))
    review = uuid.uuid4().hex
    with app.state.db.write() as conn:
        topic = conn.execute(
            "SELECT topic FROM interview_questions WHERE id = ?", (question,)
        ).fetchone()["topic"]
        conn.execute(
            "INSERT INTO interview_reviews (id, owner_id, session_id, question_id, position,"
            " state, summary, gap, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 0, 'ready', 'ok', ?, ?, ?)",
            (review, ctx.owner_id, session["id"], question, gap, when, when),
        )
        for position, (dimension, score) in enumerate(values.items()):
            conn.execute(
                "INSERT INTO interview_scores (id, owner_id, review_id, session_id, question_id,"
                " kind, topic, dimension, position, score, quote, quote_from, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'q', 'answer', 'n', ?)",
                (
                    uuid.uuid4().hex, ctx.owner_id, review, session["id"], question, kind,
                    topic, dimension, position, score, when,
                ),
            )  # fmt: skip
    return session, question, review


def dsa(*values):
    return dict(zip(DSA, values, strict=True))


def words(report) -> str:
    out = [report.get("note", "")]
    for item in report["items"]:
        out.append(item["confidence"]["text"])
        out += [t["confidence"]["text"] for t in item["topics"]]
    out += [s["title"] + " " + s["reason"] for s in report["suggestions"]]
    return " ".join(out)


def test_thin_evidence_is_labelled_and_numbers_match_the_scores(
    app, services, ctx, workspace, questions
):
    scored_session(app, services, ctx, workspace, "dsa", dsa(2, 3, 2, 1, 3), n=1)
    scored_session(app, services, ctx, workspace, "dsa", dsa(3, 3, 3, 2, 4), n=2)
    report = services.interview_readiness.overview(ctx)
    (item,) = report["items"]
    assert item["kind"] == "dsa" and item["sessions"] == 2
    assert item["confidence"]["label"] == "not_enough_evidence"
    assert "Not enough evidence" in item["confidence"]["text"]

    scored_session(app, services, ctx, workspace, "dsa", dsa(4, 4, 3, 2, 4), n=3)
    item = services.interview_readiness.overview(ctx)["items"][0]
    assert item["sessions"] == 3 and item["confidence"]["label"] == "recent"
    with app.state.db.read() as conn:
        for row in item["dimensions"]:
            stored = [
                r["score"]
                for r in conn.execute(
                    "SELECT score FROM interview_scores WHERE dimension = ? AND kind = 'dsa'",
                    (row["dimension"],),
                )
            ]
            assert row["median"] == statistics.median(stored) and row["count"] == len(stored)
    assert [d["dimension"] for d in item["dimensions"]] == DSA
    assert {t["topic"] for t in item["topics"]} == {"Linked lists", "Arrays"}
    assert not PREDICTIONS.search(words(services.interview_readiness.overview(ctx)))


def test_old_evidence_is_labelled_old_and_disputed_scores_are_left_out(
    app, services, ctx, workspace, questions
):
    for n in range(3):
        scored_session(app, services, ctx, workspace, "dsa", dsa(3, 3, 3, 3, 3), days_ago=40, n=n)
    item = services.interview_readiness.overview(ctx)["items"][0]
    assert item["confidence"]["label"] == "old" and "40 days" in item["confidence"]["text"]

    with app.state.db.read() as conn:
        score_id = conn.execute(
            "SELECT id FROM interview_scores WHERE dimension = 'approach' LIMIT 1"
        ).fetchone()["id"]
    services.interview_feedback.dispute_score(ctx, score_id, "Wrongly marked.", "d1")
    item = services.interview_readiness.overview(ctx)["items"][0]
    approach = next(d for d in item["dimensions"] if d["dimension"] == "approach")
    assert approach["count"] == 2


def test_gaps_become_suggestions_that_only_the_owner_accepts(
    app, services, ctx, workspace, questions
):
    services.sources.ingest(
        ctx,
        workspace,
        SourceInput(
            "markdown",
            "lists.md",
            b"# Linked lists\n\nTo reverse a list in place, keep prev, cur and next pointers."
            b" Edge cases: the empty list and a single node.\n",
        ),
        "src1",
    )
    _, question, review = scored_session(
        app,
        services,
        ctx,
        workspace,
        "dsa",
        dsa(2, 2, 2, 1, 3),
        gap="Missed the empty list and single node edge cases.",
    )
    scored_session(app, services, ctx, workspace, "java_spring", {
        "accuracy": 4, "depth": 4, "practical_use": 4, "communication": 4,
    }, gap="")  # fmt: skip
    before = services.coaching.list_actions(ctx, workspace)

    report = services.interview_readiness.overview(ctx)
    (suggestion,) = report["suggestions"]
    assert suggestion["review_id"] == review and suggestion["retry_question_id"] == question
    assert suggestion["material"][0]["title"] == "lists.md"
    assert services.coaching.list_actions(ctx, workspace) == before  # nothing was created

    action = services.interview_readiness.accept(ctx, review, None, "a1")
    assert action["state"] == "accepted" and action["created_by"] == "owner"
    assert "edge cases" in action["title"].lower()
    assert {r["kind"] for r in action["refs"]} == {"source"}
    assert services.interview_readiness.accept(ctx, review, None, "a1")["id"] == action["id"]


def test_readiness_through_the_api(app, services, ctx, workspace, questions):
    scored_session(app, services, ctx, workspace, "dsa", dsa(2, 2, 2, 2, 2), gap="Complexity.")
    with TestClient(app) as client:
        got = client.get("/api/v1/interview/readiness").json()
        assert got["items"][0]["kind"] == "dsa" and "note" in got
        review = got["suggestions"][0]["review_id"]
        made = client.post(
            "/api/v1/interview/suggestions/accept",
            json={"review_id": review, "request_id": "a1"},
            headers=HEADERS,
        )
        assert made.status_code == 201 and made.json()["kind"] == "todo"


def test_a_question_can_be_retried_on_purpose(services, ctx, workspace, questions):
    session = services.interviews.start(
        ctx, workspace, kind="dsa", question_ids=[questions[2]], request_id="r1"
    )
    assert session["question"]["id"] == questions[2] and session["question_count"] == 1


def test_the_judge_is_unchecked_until_he_scores_enough_himself(
    app, services, ctx, workspace, questions
):
    """Whole-app plan R8: blind checks of the judge's scores, and the agreement summary."""
    readiness = services.interview_readiness
    assert readiness.calibration(ctx)["checked"] == 0
    scored_session(app, services, ctx, workspace, "dsa", dsa(3, 3, 3, 3, 3), n=1)
    scored_session(app, services, ctx, workspace, "dsa", dsa(3, 3, 3, 3, 3), n=2)
    first = readiness.to_check(ctx, limit=3)
    assert len(first) == 3 and "score" not in first[0] and first[0]["your_words"] == "q"
    assert first[0]["anchors"]["1"] == "missing or wrong"
    ids = [c["score_id"] for c in readiness.to_check(ctx, limit=50)]
    assert len(ids) == 10
    for n, score_id in enumerate(ids):
        readiness.check(ctx, score_id, 3 if n < 8 else 1, f"c{n}")
    summary = readiness.calibration(ctx)
    assert (summary["checked"], summary["exact"], summary["within_one"]) == (10, 8, 8)
    assert summary["calibrated"] is True and summary["lean"] == 0.4
    assert readiness.to_check(ctx) == []
    assert services.interview_readiness.overview(ctx)["calibration"]["calibrated"] is True
