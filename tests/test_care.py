import pytest

from assistant.agent.care import CARE_REPLY, classify
from assistant.agent.loop import Limits, agent_runner
from assistant.agent.tools import ToolRegistry
from assistant.usage.service import BudgetService
from model_fakes import DONE, GatedModel, finished, make_service, make_thread, set_budget, text


@pytest.mark.parametrize(
    "message",
    [
        "honestly I want to die",
        "I keep thinking about ending it all, I want to end it all",
        "yaar marna chahta hoon",
        "jeene ka mann nahi karta",
        "self-harm thoughts again",
        "i failed every interview and i don't want to be alive",
        "sometimes I want to hurt them for what they did",
    ],
)
def test_crisis_messages_are_urgent(message):
    assert classify(message) == "urgent"


@pytest.mark.parametrize(
    "message",
    [
        "this bug is killing me",
        "how do I end my loop early",
        "kill the process",
        "i can't do this anymore, this question is too hard",
    ],
)
def test_ordinary_frustration_is_not(message):
    assert classify(message) is None


def runner():
    return agent_runner(ToolRegistry(), Limits())


async def test_demo_mode_still_gets_the_care_reply(db, clock, owner):
    model = GatedModel()
    service = make_service(db, clock, model, runner=runner())
    thread = make_thread(db, clock, owner, "workspace-a")
    turn = service.start(owner, thread, "I want to die", "r1")
    await finished(service, turn["turn_id"])
    assert model.dispatches == 0
    items = service.messages(owner, thread)["items"]
    assert items[-1]["text"] == CARE_REPLY
    assert "14416" in CARE_REPLY and "112" in CARE_REPLY


async def test_a_live_care_turn_drops_tools_and_adds_care_instructions(db, clock, owner):
    set_budget(db, clock, owner)
    model = GatedModel([text("I'm here with you."), DONE], paid=True)
    service = make_service(db, clock, model, runner=runner())
    thread = make_thread(db, clock, owner, "workspace-a")
    turn = service.start(owner, thread, "marna chahta hoon", "r1")
    await finished(service, turn["turn_id"])
    request = model.requests[0]
    assert request.tools == []
    assert "14416" in request.system_text("volatile")
    assert service.messages(owner, thread)["items"][-1]["text"] == "I'm here with you."


async def test_a_refused_budget_still_answers_with_care(db, clock, owner):
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1, day_microusd=1, request_id="tiny"
    )
    model = GatedModel(paid=True)
    service = make_service(db, clock, model, runner=runner())
    thread = make_thread(db, clock, owner, "workspace-a")
    turn = service.start(owner, thread, "I want to kill myself", "r1")
    await finished(service, turn["turn_id"])
    assert model.dispatches == 0
    assert service.get_turn(owner, turn["turn_id"])["state"] == "completed"
    assert service.messages(owner, thread)["items"][-1]["text"] == CARE_REPLY
