"""Evidence-based look-backs (V3 task F2): every figure matches its records, disputed scores
stay out of averages, and nothing in it predicts a result."""

import json
import re
import uuid

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.config import Settings
from assistant.core.clock import stamp
from v3_support import HEADERS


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
    return services.workspaces.create(ctx, "Java", "w1")["id"]


@pytest.fixture
def review(app, services, ctx, workspace):
    """A reviewed interview question to hang scores on."""
    services.question_bank.add(ctx, text="Explain HashMap collisions", kind="java_spring",
                               topic="Collections", request_id="q1")  # fmt: skip
    session = services.interviews.start(ctx, workspace, kind="java_spring", request_id="s1")
    services.interviews.end(ctx, session["id"], "e1")
    review_id = uuid.uuid4().hex
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO interview_reviews (id, owner_id, session_id, question_id, position,"
            " state, summary, gap, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 0, 'ready', 'ok', '', '2026-10-22', '2026-10-22')",
            (review_id, ctx.owner_id, session["id"], session["question"]["id"]),
        )
    return review_id, session["id"], session["question"]["id"]


def score(app, ctx, clock, review, dimension, value, at=None):
    score_id = uuid.uuid4().hex
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO interview_scores (id, owner_id, review_id, session_id, question_id, kind,"
            " dimension, position, score, quote, quote_from, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'java_spring', ?, 0, ?, 'x', 'answer', 'n', ?)",
            (score_id, ctx.owner_id, *review, dimension, value, at or stamp(clock.now())),
        )
    return score_id


def by_key(lookback):
    return {f["key"]: f for f in lookback["figures"]}


def test_every_figure_matches_the_records_behind_it(app, services, ctx, clock, workspace, review):
    fixed = services.misconceptions.create(ctx, workspace, "HashMap keeps order", "", "m1")
    services.misconceptions.decide(ctx, fixed["id"], "resolve", "d1")
    services.misconceptions.create(ctx, workspace, "Strings are mutable", "", "m2")
    (item,) = services.recall.propose(
        ctx, workspace, [{"question": "What does LinkedHashMap keep?", "answer_hint": "Order"}],
        {"kind": "attempt", "id": "a"}, "r1",
    )  # fmt: skip
    services.recall.accept(ctx, item.id, "a1")
    services.recall.record_result(ctx, item.id, True, "rr1")
    draft = ActionDraft(
        kind="todo", goal_id=None, title="Read about TreeMap", reason="r", minutes=10,
        finish_condition="f", smaller_version=None, origin_message_id=None,
    )  # fmt: skip
    action = services.coaching.create(ctx, workspace, draft, "c1")
    services.coaching.transition(ctx, action["id"], "completed", action["revision"], "t1")

    score(
        app, ctx, clock, review, "correctness", 2, at="2026-09-01T10:00:00.000000+00:00"
    )  # before
    score(app, ctx, clock, review, "correctness", 3)
    disputed = score(app, ctx, clock, review, "correctness", 1)
    services.interview_feedback.dispute_score(ctx, disputed, "It misread my answer", "x1")

    made = services.lookbacks.create(ctx, 30)
    with app.state.db.read() as conn:
        print(
            "DBG",
            by_key(made)["actions_completed"],
            [dict(r) for r in conn.execute("select personal, state from actions")],
            made["period_start"],
        )
    figures = by_key(made)
    assert figures["misconceptions_resolved"]["value"] == 1
    assert figures["misconceptions_resolved"]["records"][0]["id"] == fixed["id"]
    assert figures["misconceptions_opened"]["value"] == 2  # his own open at once
    assert figures["recall_answered"]["value"] == 1 == figures["recall_remembered"]["value"]
    assert figures["actions_completed"]["records"][0]["id"] == action["id"]
    interview = figures["interview_correctness"]
    assert interview["value"] == 3.0 and interview["disputed"] == 1
    assert interview["previous"] == 2.0  # the 30 days before
    assert [r["label"] for r in interview["records"]] == ["Scored 3 of 4"]

    text = json.dumps(made).lower()
    assert not re.search(r"\b(will|likely|on track|predict|expect)\w*", text)


def test_the_schedule_is_his_and_empty_periods_make_nothing(app, services, ctx, clock, workspace):
    client = TestClient(app)
    assert client.get("/api/v1/lookbacks/settings").json() == {"every_days": 30}
    changed = client.put("/api/v1/lookbacks/settings", json={"every_days": 7}, headers=HEADERS)
    assert changed.json() == {"every_days": 7}
    assert services.lookbacks.due(ctx) is None  # nothing happened yet
    fixed = services.misconceptions.create(ctx, workspace, "HashMap keeps order", "", "m1")
    services.misconceptions.decide(ctx, fixed["id"], "resolve", "d1")
    made = services.lookbacks.due(ctx)
    assert made and made["origin"] == "schedule"
    assert services.lookbacks.due(ctx) is None  # not again within the week
    clock.advance(days=8)
    services.misconceptions.create(ctx, workspace, "Strings are mutable", "", "m2")
    assert services.lookbacks.due(ctx)
    client.put("/api/v1/lookbacks/settings", json={"every_days": 0}, headers=HEADERS)
    clock.advance(days=40)
    assert services.lookbacks.due(ctx) is None
    listed = client.get("/api/v1/lookbacks").json()["items"]
    assert len(listed) == 2
