import json

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity.profile import ProfileService
from assistant.core.contracts import DomainError
from assistant.mentor import ports
from assistant.mentor.onboarding import DONE as ONBOARDING_DONE
from assistant.mentor.onboarding import QUESTIONS, Onboarding
from assistant.mentor.service import CARE_RESPONSE, MentorService
from assistant.mentor.wording import SuggestionWording
from assistant.usage.service import BudgetService
from model_fakes import DONE, GatedModel, text, usage

THURSDAY = "2026-10-22"


@pytest.fixture(autouse=True)
def fake_goals():
    saved = ports._personal_goals, ports._accept_suggestion
    ports.register_personal_goals(lambda conn, ctx: [{"id": "goal-move", "state": "active"}])
    ports.register_accept_suggestion(None)
    yield
    ports.register_personal_goals(saved[0])
    ports.register_accept_suggestion(saved[1])


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app, headers={"X-Assistant-Request": "1"}) as client:
        yield client


@pytest.fixture
def budget(db, clock, owner):
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1_000_000, day_microusd=2_000_000, request_id="b1"
    )


def reply(body: dict) -> list:
    return [text(json.dumps(body)), usage(), DONE]


def onboarding(db, clock, model):
    return Onboarding(db, clock, ProfileService(db, clock), {"conversation": model})


async def test_demo_mode_walks_the_topics_and_proposes_nothing(db, clock, owner):
    flow = onboarding(db, clock, GatedModel())
    first = await flow.turn(owner, "Hi", "t1")
    second = await flow.turn(owner, "Nine to six, weekdays", "t2")
    assert (first["topic"], first["reply"]) == QUESTIONS[0]
    assert second["topic"] == QUESTIONS[1][0]
    assert first["proposals"] == []
    for i in range(2, len(QUESTIONS)):
        await flow.turn(owner, "ok", f"t{i + 1}")
    last = await flow.turn(owner, "ok", "t-last")
    assert last["reply"] == ONBOARDING_DONE
    assert [t["topic"] for t in flow.history(owner)][: len(QUESTIONS)] == [q[0] for q in QUESTIONS]
    assert ProfileService(db, clock).view(owner)["proposals"] == []


async def test_a_paid_turn_proposes_fields_and_never_writes_the_profile(db, clock, owner, budget):
    model = GatedModel(
        reply(
            {
                "reply": "Got it. When do you usually wake up?",
                "proposals": [
                    {
                        "field": "goals",
                        "value": json.dumps(["Get better at system design"]),
                        "reason": "You said you want to get better at system design.",
                    },
                    {"field": "work_hours", "value": '{"funday": 3}', "reason": "Bad day."},
                    {"field": "directness", "value": '"blunt"', "reason": "You asked for it."},
                ],
            }
        ),
        paid=True,
    )
    flow = onboarding(db, clock, model)
    profiles = ProfileService(db, clock)
    before = profiles.get(owner)
    turn = await flow.turn(owner, "I want to get better at system design. Be blunt.", "t1")
    assert turn["reply"].startswith("Got it")
    # The invalid work_hours proposal is skipped; the other two wait for the owner.
    assert [p["field"] for p in turn["proposals"]] == ["goals", "directness"]
    assert {p["origin_message_id"] for p in turn["proposals"]} == {turn["id"]}
    view = profiles.view(owner)
    assert [p["field"] for p in view["proposals"]] == ["goals", "directness"]
    assert profiles.get(owner) == before
    request = model.requests[0]
    assert request.role == "mentor"
    assert any("About me so far" in block.text for block in request.system)


async def test_a_retried_turn_returns_the_stored_one_without_a_second_call(
    db, clock, owner, budget
):
    model = GatedModel(reply({"reply": "Hello.", "proposals": []}), paid=True)
    flow = onboarding(db, clock, model)
    first = await flow.turn(owner, "Hi", "t1")
    again = await flow.turn(owner, "Hi", "t1")
    assert again == first and model.dispatches == 1
    with pytest.raises(DomainError) as err:
        await flow.turn(owner, "Something else", "t1")
    assert err.value.code == "request_id_conflict"


async def test_history_goes_to_the_model_on_later_turns(db, clock, owner, budget):
    model = GatedModel(
        reply({"reply": "Hello.", "proposals": []}),
        reply({"reply": "Noted.", "proposals": []}),
        paid=True,
    )
    flow = onboarding(db, clock, model)
    await flow.turn(owner, "Hi", "t1")
    await flow.turn(owner, "I work from home", "t2")
    texts = [m.plain_text() for m in model.requests[1].messages]
    assert texts == ["Hi", "Hello.", "I work from home"]


async def test_crisis_language_gets_the_care_response(db, clock, owner, budget):
    model = GatedModel(reply({"reply": "I'm here with you.", "proposals": []}), paid=True)
    flow = onboarding(db, clock, model)
    turn = await flow.turn(owner, "I want to end my life", "t1")
    assert turn["care_response"] == CARE_RESPONSE
    assert any(block.layer == "volatile" for block in model.requests[0].system)
    demo = await onboarding(db, clock, GatedModel()).turn(owner, "I want to end my life", "t2")
    assert demo["care_response"] == CARE_RESPONSE


async def test_a_rejected_model_answer_stores_no_turn(db, clock, owner, budget):
    model = GatedModel([text("not json"), usage(), DONE], paid=True)
    flow = onboarding(db, clock, model)
    with pytest.raises(DomainError) as err:
        await flow.turn(owner, "Hi", "t1")
    assert err.value.code == "output_rejected"
    assert flow.history(owner) == []


def test_onboarding_routes(client):
    made = client.post("/api/v1/onboarding/turns", json={"message": "Hi", "request_id": "t1"})
    assert made.status_code == 201
    assert made.json()["topic"] == QUESTIONS[0][0]
    listed = client.get("/api/v1/onboarding/turns").json()["items"]
    assert [t["id"] for t in listed] == [made.json()["id"]]


# Suggestion wording


def wording(db, clock, model):
    return SuggestionWording(db, clock, {"background": model})


def practice_suggestions(db, clock, owner, signal=None):
    mentor = MentorService(db, clock)
    mentor.add_practice(owner, "goal-move", "A 20-minute walk", 20, "A 5-minute walk", 5, "p1")
    if signal:
        mentor.report(owner, signal, "goal-move", None, "s1")
    return mentor, mentor.suggest(owner, THURSDAY)


async def test_a_paid_model_words_a_suggestion_once(db, clock, owner, budget):
    model = GatedModel(
        reply(
            {
                "text": "Take a 15-minute walk after lunch.",
                "minutes": 15,
                "smaller_version": "Walk to the end of the street.",
                "adapted_for": "none",
            }
        ),
        paid=True,
    )
    mentor, items = practice_suggestions(db, clock, owner)
    worded = await wording(db, clock, model).reword(owner, items)
    assert (worded[0].text, worded[0].minutes) == ("Take a 15-minute walk after lunch.", 15)
    again = await wording(db, clock, model).reword(owner, mentor.suggest(owner, THURSDAY))
    assert again[0].text == worded[0].text and model.dispatches == 1
    brief = json.loads(model.requests[0].messages[0].plain_text())
    assert brief["adapted_for"] == "none" and brief["minutes"] == 20


async def test_wording_never_grows_a_suggestion(db, clock, owner, budget):
    body = {"text": "A long hike", "minutes": 60, "smaller_version": "x", "adapted_for": "none"}
    model = GatedModel(reply(body), paid=True)
    _, items = practice_suggestions(db, clock, owner)
    worded = await wording(db, clock, model).reword(owner, items)
    assert (worded[0].text, worded[0].minutes) == ("A 20-minute walk", 20)


async def test_a_tired_day_tells_the_model_and_demo_mode_is_untouched(db, clock, owner, budget):
    body = {"text": "Just 5 minutes.", "minutes": 5, "smaller_version": "x", "adapted_for": "tired"}
    model = GatedModel(reply(body), paid=True)
    _, items = practice_suggestions(db, clock, owner, signal="tired")
    demo = GatedModel()
    assert await wording(db, clock, demo).reword(owner, items) == items
    assert demo.dispatches == 0
    await wording(db, clock, model).reword(owner, items)
    assert json.loads(model.requests[0].messages[0].plain_text())["adapted_for"] == "tired"


def test_suggestion_route_still_answers_in_demo_mode(client):
    response = client.post(
        "/api/v1/me/suggestions", json={"request_id": "s1", "local_date": THURSDAY}
    )
    assert response.status_code == 200
    assert response.json() == {"local_date": THURSDAY, "items": []}
