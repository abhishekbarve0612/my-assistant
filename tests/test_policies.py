import json

import pytest

from assistant.agent.contracts import ModelEvent, ModelMessage
from assistant.agent.policies import (
    POLICY_NAMES,
    OutputRejected,
    check_output,
    parse_output,
    policy,
)
from assistant.agent.providers.anthropic import AnthropicModel
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError
from assistant.usage.service import BudgetService, StudySessions
from model_fakes import PAID_MODEL, GatedModel, set_budget, text, usage

REQUIRED = {
    "study",
    "tutor",
    "interviewer",
    "thinking_partner",
    "coach",
    "mentor",
    "daily_proposal",
    "feedback",
    "repair",
    "recall",
    "bookmark",
    "study_guide",
    "note_review",
    "notebook_assist",
    "onboarding",
    "suggestion",
    "question_extract",
    "interview_feedback",
    "misconceptions",
    "exercise",
    "exercise_grade",
    "activity",
    "activity_grade",
    "rehearsal_debrief",
    "answer_rewrite",
    "workshop_plan",
    "workshop_review",
    "thread_summary",
    "mail_extract",
    "day_note",
    "week_note",
    "guide_outline",
    "map_outline",
    "map_expand",
    "guide_section",
    "dsa_tutor",
    "dsa_brief",
    "dsa_recap",
    "dsa_code_guess",
    "dsa_code_review",
    "dsa_starter",
    "study_coach_chat",
    "study_reply_read",
    "study_request_read",
    "study_note_review",
    "study_evening_grounding",
    "study_message_filter",
    "study_teacher",
    "study_milestone_extract",
    "debrief",
    "ide_nudge",
    "practice_draft",
    "job_skills",
    "note_points",
    "notes_outline",
    "notes_section",
    "notes_finish",
    "notes_compose",
    "notes_brief",
    "memory_pass",
    "memory_pass_me",
    "memory_week",
    "memory_week_me",
    "episode_rollup",
    "episode_rollup_me",
    "chunk_context",
    "section_summaries",
    "drill_set",
    "drill_grade",
    "letter",
}


def test_every_planned_policy_exists_with_the_right_tier():
    assert set(POLICY_NAMES) == REQUIRED
    tiers = {name: policy(name).tier for name in POLICY_NAMES}
    assert {n for n, t in tiers.items() if t == "background"} == {
        "thread_summary",
        "suggestion",
        "question_extract",
        "exercise",
        "activity",
        "workshop_plan",
    }
    # Small structured jobs run on the light tier (V4 H4).
    assert {n for n, t in tiers.items() if t == "light"} == {
        "recall",
        "bookmark",
        "misconceptions",
        "mail_extract",
        "debrief",
        "job_skills",
        "day_note",
        "week_note",
        "ide_nudge",
        "note_points",
        "notes_brief",
        "memory_pass",
        "memory_pass_me",
        "memory_week",
        "memory_week_me",
        "episode_rollup",
        "episode_rollup_me",
        "chunk_context",
        "section_summaries",
        "study_milestone_extract",
        "study_reply_read",
        "study_request_read",
        "study_note_review",
        "study_evening_grounding",
        "study_message_filter",
    }
    efforts = {name: policy(name).effort for name in POLICY_NAMES}
    assert {n for n, e in efforts.items() if e == "medium"} == {
        "note_review",
        "workshop_review",
        "interview_feedback",
        "exercise_grade",
        "dsa_brief",
        "dsa_recap",
        "dsa_code_guess",
        "practice_draft",
        "letter",
    }
    assert efforts["tutor"] is None and policy("note_review").request([]).effort == "medium"
    for name in POLICY_NAMES:
        p = policy(name)
        assert all(b.layer == "stable" for b in p.system_blocks)
        assert p.system_blocks[-1].cache is True
        conversation = {
            "study",
            "tutor",
            "coach",
            "mentor",
            "interviewer",
            "thinking_partner",
            "dsa_tutor",
        }
        assert (p.output_schema is None) == (name in conversation)


def test_stable_layer_depends_only_on_policy_and_settings():
    a = policy("tutor", {"directness": "gentle"})
    b = policy("tutor", {"directness": "gentle"})
    c = policy("tutor", {"directness": "blunt", "language": "hinglish"})
    assert a.system_blocks == b.system_blocks
    assert a.system_blocks[0] == c.system_blocks[0]  # the long block is shared
    assert "never about the person" in c.system_blocks[1].text
    assert "Latin letters" in c.system_blocks[1].text


def test_personal_records_reach_only_mentor_policies():
    personal = {name for name in POLICY_NAMES if policy(name).personal}
    # Mail is the owner's own (V4 J): the extractor reads it as Me data, for the mentor.
    # The evening and weekly notes look back over Me goals too, as the mentor would.
    assert personal == {
        "mentor",
        "onboarding",
        "suggestion",
        "mail_extract",
        "day_note",
        "week_note",
        "rehearsal_debrief",
        # The memory round's Me variants run only on sessions in the Me space.
        "memory_pass_me",
        "memory_week_me",
        "episode_rollup_me",
        # Letters read Me records (letters design, revision 2).
        "letter",
    }


def test_feedback_quote_must_come_from_the_answer():
    p = policy("feedback")
    good = {
        "gap": "No mention of fairness",
        "feedback": "Say who gets the lock next.",
        "quote": "only one thread",
        "rubric": "Mutual exclusion and who waits.",
    }
    data = parse_output(p, json.dumps(good))
    assert check_output(p, data, {"answer": "A mutex means only one thread holds it."}) == good
    with pytest.raises(OutputRejected):
        check_output(p, {**good, "quote": "invented"}, {"answer": "A mutex..."})
    with pytest.raises(OutputRejected):
        parse_output(p, '{"gap": "x"}')
    with pytest.raises(OutputRejected):
        parse_output(p, "not json")


def test_recall_and_review_locations_must_be_given():
    recall = policy("recall")
    items = [{"question": f"q{i}", "answer_hint": "h", "location_id": "s1#2"} for i in range(3)]
    check_output(recall, {"items": items}, {"location_ids": ["s1#2"]})
    with pytest.raises(OutputRejected):
        check_output(recall, {"items": items}, {"location_ids": ["s1#3"]})

    review = policy("note_review")
    mark = {
        "kind": "clarity",
        "quote": "locks are slow",
        "message": "Say when.",
        "suggestion": "",
        "source_id": "",
        "location_id": "",
    }
    data = {"marks": [mark], "polished_html": "<p>x</p>", "rubric": "r"}
    with pytest.raises(OutputRejected) as err:
        check_output(review, data, {"note_text": "I think locks are slow."})
    assert "without a suggestion" in str(err.value.details)


def test_daily_proposal_fits_time_and_has_a_smaller_version():
    p = policy("daily_proposal")
    action = {
        "title": "Read ch. 3",
        "reason": "Next in the course",
        "minutes": 25,
        "finish_condition": "Notes on 3 ideas",
        "smaller_version": "Read 3.1",
        "smaller_minutes": 8,
        "goal_id": "g1",
    }
    data = {"primary": action, "stretch": [], "note": ""}
    check_output(p, data, {"available_minutes": 30, "goal_ids": ["g1"]})
    with pytest.raises(OutputRejected):
        check_output(p, data, {"available_minutes": 20, "goal_ids": ["g1"]})
    with pytest.raises(OutputRejected):
        check_output(
            p,
            {**data, "primary": {**action, "smaller_minutes": 25}},
            {"available_minutes": 30, "goal_ids": ["g1"]},
        )


def test_structured_output_reaches_the_anthropic_request():
    model = AnthropicModel(PAID_MODEL, client=object(), fallbacks=False)
    request = policy("bookmark").request([ModelMessage.text("user", "x")], volatile="now")
    params = model.params(request)
    assert params["output_config"]["format"]["schema"] == policy("bookmark").output_schema
    assert [b.get("cache_control") for b in params["system"]] == [None, {"type": "ephemeral"}]


async def test_run_policy_reserves_and_reconciles(db, clock, owner):
    set_budget(db, clock, owner)
    session = StudySessions(db, clock).current(owner)
    budgets = BudgetService(db, clock)
    reply = {
        "resolved": ["mutexes"],
        "difficulty": "",
        "next_step": "Try a semaphore.",
    }
    model = GatedModel(
        [text(json.dumps(reply)), usage(200, 30), ModelEvent("completed")], paid=True
    )
    p = policy("bookmark")
    dispatched = []
    result = await run_policy(
        owner,
        p,
        p.request([ModelMessage.text("user", "summary")]),
        model,
        budgets=budgets,
        study_session_id=session,
        request_id="bm-1",
        on_dispatch=dispatched.append,
    )
    assert result.data == reply
    assert dispatched == [result.reservation_id]
    assert budgets.day_summary(owner)["observed_microusd"] == result.charged_microusd > 0

    bad = GatedModel([text('{"next_step": 3}'), usage(10, 5), ModelEvent("completed")], paid=True)
    with pytest.raises(DomainError) as err:
        await run_policy(
            owner,
            p,
            p.request([ModelMessage.text("user", "s")]),
            bad,
            budgets=budgets,
            study_session_id=session,
            request_id="bm-2",
        )
    assert err.value.code == "output_rejected"
    # The rejected call was still dispatched, so its real cost is still charged.
    with db.read() as conn:
        state = conn.execute(
            "SELECT state FROM budget_reservations WHERE request_id = 'bm-2'"
        ).fetchone()["state"]
    assert state == "observed"


def test_a_voice_changes_tone_only_and_never_the_interviewer():
    plain = policy("tutor", {"voice": "plain"}).system_blocks[1].text
    coach = policy("tutor", {"voice": "coach"}).system_blocks[1].text
    assert "Voice:" not in plain and "Voice: an encouraging coach" in coach
    assert "evidence rules, quoting, and care guardrails stay exactly the same" in coach
    assert policy("tutor", {"voice": "coach"}).system_blocks[0] == policy("tutor").system_blocks[0]
    assert "Voice:" not in policy("interviewer", {"voice": "coach"}).system_blocks[1].text
    assert "Voice:" not in policy("feedback", {"voice": "coach"}).system_blocks[1].text


def test_the_light_tier_uses_the_background_model_unless_one_is_set():
    from assistant.agent.contracts import model_for
    from assistant.agent.providers import build_models
    from assistant.config import Settings

    background = object()
    assert model_for({"background": background}, "light") is background
    live = Settings(provider_mode="live", background_model="b", anthropic_api_key="k")
    models = build_models(live)
    assert models["light"] is models["background"]
    own = build_models(live.model_copy(update={"light_model": "l"}))
    assert own["light"].model == "l" and own["background"].model == "b"


def test_a_policy_effort_reaches_the_provider_and_chat_stays_low():
    model = AnthropicModel("m", api_key="k")
    review = policy("note_review").request([ModelMessage.text("user", "Review this.")])
    chat = policy("tutor").request([ModelMessage.text("user", "Hi")])
    assert model.params(review)["output_config"]["effort"] == "medium"
    assert model.params(chat)["output_config"]["effort"] == "low"


async def test_a_rejected_result_gets_one_repair_round(db, clock, owner):
    set_budget(db, clock, owner)
    session = StudySessions(db, clock).current(owner)
    good = {"resolved": [], "difficulty": "", "next_step": "Try a semaphore."}
    model = GatedModel(
        [text('{"next_step": 3}'), usage(10, 5), ModelEvent("completed")],
        [text(json.dumps(good)), usage(30, 20), ModelEvent("completed")],
        paid=True,
    )
    p = policy("bookmark")
    result = await run_policy(
        owner,
        p,
        p.request([ModelMessage.text("user", "s")]),
        model,
        budgets=BudgetService(db, clock),
        study_session_id=session,
        request_id="bm-r",
    )
    assert result.data == good
    repair = model.requests[1].messages
    assert repair[-2].role == "assistant" and "rejected" in repair[-1].plain_text()
    with db.read() as conn:
        held = conn.execute(
            "SELECT COUNT(*) FROM budget_reservations WHERE request_id LIKE 'bm-r%'"
        ).fetchone()[0]
    assert held == 2  # the repair is reserved like the first call


async def test_list_items_that_fail_their_check_are_dropped(db, clock, owner):
    good = [
        {"question": f"Question {i}?", "answer_hint": "A hint.", "location_id": "loc-1"}
        for i in range(3)
    ]
    bad = {"question": "Made up?", "answer_hint": "No.", "location_id": "nowhere"}
    reply = {"items": [good[0], bad, good[1], good[2]]}
    model = GatedModel([text(json.dumps(reply)), ModelEvent("completed")])
    p = policy("recall")
    result = await run_policy(
        owner,
        p,
        p.request([ModelMessage.text("user", "s")]),
        model,
        budgets=BudgetService(db, clock),
        study_session_id=None,
        request_id="rc-1",
        inputs={"location_ids": ["loc-1"]},
    )
    assert result.data["items"] == good
    assert model.dispatches == 1  # no repair needed
