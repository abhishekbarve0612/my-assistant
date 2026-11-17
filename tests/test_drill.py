"""Drill me: the server holds the question, the grader marks, the reply quotes the source."""

import json

import pytest

from assistant.agent.contracts import ModelEvent
from assistant.agent.loop import agent_runner
from assistant.agent.tools import ToolRegistry
from assistant.core.contracts import DomainError
from assistant.drill.engine import Engine
from assistant.drill.service import DrillService, classify, parse_request
from assistant.workspaces.service import WorkspaceService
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

PASSAGE_ONE = "A Spring bean is an object that the Spring container creates and manages."
PASSAGE_TWO = "Singleton scope means one shared instance per container, which is the default scope."
PASSAGE_THREE = "Prototype scope creates a new instance each time the bean is requested."


class Material:
    """Stands in for retrieval: the same passages for any subject, or none."""

    def __init__(self, passages=(PASSAGE_ONE, PASSAGE_TWO, PASSAGE_THREE), weak=False) -> None:
        self.passages = list(passages)
        self.weak = weak
        self.queries: list[str] = []

    def context_chunks(self, ctx, workspace_id, query, **kwargs):
        self.queries.append(query)
        return [
            {
                "source_id": f"s{i}",
                "revision": "r1",
                "location_id": f"l{i}",
                "title": "Spring Core",
                "heading": f"Part {i + 1}",
                "text": passage,
                "weak": self.weak,
            }
            for i, passage in enumerate(self.passages)
        ]


class Learning:
    def __init__(self) -> None:
        self.recorded: list[dict] = []

    def record_reviewed(self, ctx, workspace_id, attempt, feedback, rubric, request_id):
        self.recorded.append(
            {
                "prompt": attempt.prompt,
                "answer": attempt.answer,
                "feedback": feedback,
                "id": request_id,
            }
        )

        class Made:
            id = f"attempt-{len(self.recorded)}"

        return Made()


def reply_json(data: dict) -> list:
    return [text(json.dumps(data)), usage(500, 200), DONE]


def question_set(n: int = 3) -> dict:
    quotes = [PASSAGE_ONE, PASSAGE_TWO, PASSAGE_THREE]
    return {
        "questions": [
            {
                "question": f"Question number {i + 1} about Spring beans?",
                "key_points": [f"point {i + 1}a", f"point {i + 1}b"],
                "passage": i,
                "quote": quotes[i],
            }
            for i in range(n)
        ]
    }


def marked(result: str, feedback: str = "Good.", missed=()) -> list:
    return reply_json({"result": result, "feedback": feedback, "missed": list(missed)})


class Drill:
    """A conversation service in Drill mode with scripted model calls."""

    def __init__(self, db, clock, owner, *calls, material=None, learning=None, tid="t1"):
        set_budget(db, clock, owner)
        self.model = GatedModel(*calls, paid=True)
        self.service = make_service(db, clock, self.model, runner=agent_runner(ToolRegistry()))
        self.material = material or Material()
        self.learning = learning or Learning()
        self.engine = Engine(db, clock)
        self.drill = DrillService(self.engine, self.material, self.learning)
        self.service.drill = self.drill
        self.owner, self.db, self.clock = owner, db, clock
        self.thread = make_thread(db, clock, owner, "workspace-a", tid)
        WorkspaceService(db, clock).set_thread_mode(owner, self.thread, "drill")
        self.n = 0

    async def say(self, message: str) -> str:
        self.n += 1
        turn = self.service.start(self.owner, self.thread, message, f"{self.thread}-r{self.n}")
        await finished(self.service, turn["turn_id"])
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT m.text FROM messages m JOIN turns t ON t.assistant_message_id = m.id"
                " WHERE t.id = ?",
                (turn["turn_id"],),
            ).fetchone()
        return row["text"]


async def test_a_drill_starts_with_the_first_question_and_no_chat_model(db, clock, owner):
    d = Drill(db, clock, owner, reply_json(question_set()))
    first = await d.say("Drill me on Spring beans, 3 questions")
    assert "Question 1 of 3" in first and "Question number 1 about Spring beans?" in first
    assert "Question number 2" not in first
    assert d.model.dispatches == 1  # the question set, nothing else
    assert d.material.queries == ["Spring beans"]
    state = d.drill.state(d.owner, d.thread)
    assert state["state"] == "active" and state["total"] == 3 and state["position"] == 1


async def test_each_answer_is_marked_with_the_passage_before_the_next_question(db, clock, owner):
    d = Drill(
        db,
        clock,
        owner,
        reply_json(question_set()),
        marked(
            "partly", "You have the container but not who manages it.", ["the container manages it"]
        ),
        marked("correct", "Yes, one shared instance."),
    )
    await d.say("drill me on beans, 3 questions")
    reply = await d.say("A bean is an object")
    assert reply.index("Partly right") < reply.index("> A Spring bean is an object")
    assert reply.index("> A Spring bean is an object") < reply.index("Question 2 of 3")
    assert "— Spring Core, Part 1" in reply
    # A shaky answer is kept as an attempt; a correct one is not.
    assert [r["answer"] for r in d.learning.recorded] == ["A bean is an object"]
    reply = await d.say("One shared instance per container")
    assert "Correct" in reply and "Question 3 of 3" in reply
    assert len(d.learning.recorded) == 1
    assert d.model.dispatches == 3


async def test_the_last_answer_ends_the_drill_with_what_to_revisit(db, clock, owner):
    d = Drill(
        db,
        clock,
        owner,
        reply_json(question_set(3)),
        marked("correct"),
        marked("wrong", "Prototype is not shared.", ["a new instance each request"]),
        marked("correct"),
    )
    await d.say("drill me on beans, 3 questions")
    await d.say("one")
    await d.say("two")
    done = await d.say("three")
    assert "That was the last question." in done
    assert "2 correct, 0 partly right, 1 not yet" in done
    assert "Worth another look" in done and "a new instance each request" in done
    assert d.drill.state(d.owner, d.thread)["state"] == "done"
    assert d.engine.active(d.owner, d.thread, "drill") is None


async def test_a_missed_question_comes_back_in_the_next_warm_up(db, clock, owner):
    from datetime import date, timedelta

    from assistant.coaching.session import warm_up

    d = Drill(
        db,
        clock,
        owner,
        reply_json(question_set(3)),
        marked("correct"),
        marked("wrong", "Prototype is not shared.", ["a new instance each request"]),
        marked("partly", "Half of it.", ["the container"]),
    )
    await d.say("drill me on beans, 3 questions")
    await d.say("one")
    await d.say("two")
    await d.say("three")
    await d.say("drill me on beans, 3 questions")  # the same questions again add nothing
    with db.read() as conn:
        items = conn.execute(
            "SELECT question, state, due_on FROM recall_items WHERE owner_id = ?",
            (owner.owner_id,),
        ).fetchall()
        assert len(items) == 2 and {i["state"] for i in items} == {"active"}
        tomorrow = date.fromisoformat(items[0]["due_on"])
        workspace = conn.execute(
            "SELECT workspace_id FROM recall_items LIMIT 1"
        ).fetchone()[0]
        assert warm_up(conn, owner, workspace, tomorrow, 30)
        assert not warm_up(conn, owner, workspace, tomorrow - timedelta(days=1), 30)


async def test_hint_skip_and_dont_know_need_no_grader(db, clock, owner):
    d = Drill(db, clock, owner, reply_json(question_set()))
    await d.say("drill me on beans, 3 questions")
    hint = await d.say("hint")
    assert hint.startswith("Hint: look at Spring Core, Part 1.")
    assert "Question 1 of 3" in hint
    second = await d.say("hint please")
    assert "starts with “point 1a" in second
    assert "all the hints" in await d.say("hint")

    unknown = await d.say("I don't know")
    assert "Not quite" in unknown and "point 1a; point 1b" in unknown
    assert "Question 2 of 3" in unknown
    assert d.learning.recorded[0]["answer"] == "I don't know."

    skipped = await d.say("skip")
    assert skipped.startswith("Skipped.") and "point 2a; point 2b" in skipped
    assert "Question 3 of 3" in skipped
    assert len(d.learning.recorded) == 1  # a skip is not a miss
    assert d.model.dispatches == 1


async def test_ending_early_summarises_what_was_marked(db, clock, owner):
    d = Drill(db, clock, owner, reply_json(question_set()), marked("correct"))
    await d.say("drill me on beans, 3 questions")
    await d.say("an answer")
    ended = await d.say("end")
    assert "Drill ended." in ended and "1 correct" in ended
    assert d.drill.state(d.owner, d.thread)["state"] == "ended"
    # The next message starts a new drill.
    d.model.calls.append(reply_json(question_set()))
    again = await d.say("drill me on prototype scope")
    assert "Question 1 of" in again


async def test_repeat_restates_the_question_without_a_model_call(db, clock, owner):
    d = Drill(db, clock, owner, reply_json(question_set()))
    await d.say("drill me on beans, 3 questions")
    assert "Question number 1 about Spring beans?" in await d.say("repeat")
    assert d.model.dispatches == 1


async def test_no_material_means_no_invented_questions(db, clock, owner):
    d = Drill(db, clock, owner, material=Material(passages=[]))
    reply = await d.say("drill me on quantum gravity")
    assert "couldn't find material about “quantum gravity”" in reply
    assert d.model.dispatches == 0 and d.drill.state(d.owner, d.thread) is None
    weak = Drill(db, clock, owner, material=Material(weak=True), tid="t2")
    assert "couldn't find material" in await weak.say("drill me on something")


async def test_a_bare_start_asks_what_to_drill(db, clock, owner):
    d = Drill(db, clock, owner)
    assert "What should I drill you on?" in await d.say("drill me")
    assert d.model.dispatches == 0


async def test_questions_with_invented_quotes_are_dropped(db, clock, owner):
    data = question_set(3)
    data["questions"][1]["quote"] = "This sentence is not in the passage at all."
    d = Drill(db, clock, owner, reply_json(data))
    await d.say("drill me on beans, 3 questions")
    state = d.drill.state(d.owner, d.thread)
    assert state["total"] == 2
    steps = d.engine.steps(d.owner, state["id"])
    assert [s["prompt"] for s in steps] == [
        "Question number 1 about Spring beans?",
        "Question number 3 about Spring beans?",
    ]


async def test_a_question_set_with_no_valid_question_is_refused(db, clock, owner):
    data = question_set(1)
    data["questions"][0]["quote"] = "Not in the passage."
    d = Drill(db, clock, owner, reply_json(data), reply_json(data))
    reply = await d.say("drill me on beans, 3 questions")
    assert reply.startswith("I couldn't do that just now")
    assert d.drill.state(d.owner, d.thread) is None


async def test_a_marking_failure_keeps_the_question_and_the_answer_can_be_resent(db, clock, owner):
    failed = [
        ModelEvent("failed", {"code": "provider_error", "message": "busy", "retryable": False})
    ]
    d = Drill(db, clock, owner, reply_json(question_set()), failed, marked("correct"))
    await d.say("drill me on beans, 3 questions")
    broken = await d.say("my answer")
    assert "Your answer is kept" in broken
    state = d.drill.state(d.owner, d.thread)
    assert state["position"] == 1 and state["tally"]["correct"] == 0
    retried = await d.say("my answer")
    assert "Correct" in retried and "Question 2 of 3" in retried


async def test_drill_mode_offers_the_chat_model_no_tools(db, clock, owner):
    from assistant.agent.modes import MODES

    assert MODES["drill"].tools == frozenset() and MODES["drill"].extras is False


def test_requests_and_replies_are_read_the_way_people_write_them():
    assert parse_request("Drill me on Spring Core, 8 questions") == ("Spring Core", 8)
    assert parse_request("quiz me about the first 10 questions on HashMap") == ("HashMap", 10)
    assert parse_request("test me on transactions") == ("transactions", 6)
    assert parse_request("drill me on beans, 50 questions")[1] == 12
    assert parse_request("drill me")[0] == ""
    assert {classify(m) for m in ["end", "Stop the drill", "that's enough"]} == {"end"}
    assert classify("skip") == "skip" and classify("idk") == "unknown"
    assert classify("I don't know") == "unknown" and classify("a hint please") == "hint"
    assert classify("Repeat") == "repeat"
    assert classify("A bean is a managed object") == "answer"
    assert classify("I don't know why singletons are the default") == "answer"


def test_a_session_holds_one_active_run_per_thread(db, clock, owner):
    engine = Engine(db, clock)
    thread = make_thread(db, clock, owner, "workspace-a")
    steps = [{"prompt": "q", "expected": {"key_points": ["a"]}}]
    engine.start(owner, "workspace-a", thread, "drill", "x", steps)
    with pytest.raises(DomainError):
        engine.start(owner, "workspace-a", thread, "drill", "y", steps)


def test_the_drill_routes_show_progress_and_end_a_run(tmp_path):
    from fastapi.testclient import TestClient

    from assistant.app import create_app
    from assistant.config import Settings

    headers = {"X-Assistant-Request": "1"}
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=headers
        ).json()["id"]
        thread = client.post(
            f"/api/v1/workspaces/{workspace}/threads",
            json={"title": "Beans", "request_id": "t1"},
            headers=headers,
        ).json()["id"]
        assert client.get(f"/api/v1/threads/{thread}/drill").json() == {"drill": None}
        ctx = app.state.services.identity.local_context()
        app.state.services.drill.engine.start(
            ctx,
            workspace,
            thread,
            "drill",
            "Beans",
            [{"prompt": "q1", "expected": {"key_points": ["a"]}}] * 2,
        )
        shown = client.get(f"/api/v1/threads/{thread}/drill").json()["drill"]
        assert shown["state"] == "active" and shown["total"] == 2 and shown["position"] == 1
        ended = client.post(
            f"/api/v1/threads/{thread}/drill/end", json={"request_id": "e1"}, headers=headers
        ).json()["drill"]
        assert ended["state"] == "ended"
