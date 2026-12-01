"""Owner directions through the ordinary discussion and track endpoints, entirely offline."""

import asyncio
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.study_coach.chat import StudyCoachChat
from assistant.study_coach.practice_lists import parse_practice_list
from assistant.usage.service import BudgetService
from model_fakes import DONE, GatedModel, text
from test_study_coach_service import initialized, service

ROOT = "/api/v1/study-coach"
HEADERS = {"X-Assistant-Request": "1"}


@pytest.fixture
def chat(db, clock, owner):
    coach = service(db, clock)
    initialized(coach, owner)
    return StudyCoachChat(coach, {}, BudgetService(db, clock))


def existing(chat, owner, title):
    return chat.service.create_track(
        owner,
        {
            "title": title,
            "goal": title,
            "target_date": "2026-12-22",
        },
        title,
    )


def use_model(chat, *replies):
    model = GatedModel(*([coach_event(**reply), DONE] for reply in replies))
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    return model


def coach_event(*, reply, direction=None, subscription=None, decision=None, **fields):
    if decision is None:
        decision = "direction" if direction else "subscription" if subscription else "discuss"
    return text(json.dumps({
        "decision": decision, "reply": reply, "directions": [direction] if direction else [],
        "subscription": subscription or {}, **fields,
    }))


async def test_discussion_delivers_a_contextual_reply_without_forcing_a_question(chat, owner):
    track = existing(chat, owner, "DSA")
    first = "This is a one-week experiment to stop reaching for AI or solutions too early."
    second = (
        "Session length is flexible. I have 30–40 familiar problems, and I want to see "
        "how well I can reason through them independently."
    )
    correction = "You're asking about session length again. I already answered."
    acknowledgment = (
        "You did. The experiment is about working through familiar DSA problems on your own "
        "before reaching for help. The length of the sessions can follow the problem."
    )
    model = use_model(
        chat,
        {"reply": "Which familiar problems do you want to use?"},
        {"reply": "What session length would you prefer?"},
        {"reply": acknowledgment},
    )
    for index, message in enumerate((first, second, correction)):
        reply = await chat.respond(owner, message, f"discussion-{index}", track["id"])
    assert reply == {"reply": acknowledgment, "wording": "model"}
    assert [item.plain_text() for item in model.requests[-1].messages if item.role == "user"] == [
        first, second, correction,
    ]


async def test_discussion_without_a_live_model_reports_an_error_without_a_reply(chat, owner):
    track = existing(chat, owner, "DSA")
    with pytest.raises(DomainError) as failed:
        await chat.respond(
            owner, "I want to practice reasoning independently.", "offline", track["id"],
        )
    assert failed.value.code == "model_not_configured"
    assert chat.service.discussion(owner) == []


async def test_discussion_grounds_choices_in_the_selected_tracks_practice_list(chat, owner):
    selected = existing(chat, owner, "DSA")
    other = existing(chat, owner, "Other practice")
    for track, title in ((selected, "My binary search variant"), (other, "Private graph exercise")):
        chat.service.add_practice_list(
            owner, track_id=track["id"], discussion_id=None, title=title, url=None,
            problems=parse_practice_list("text", title.encode()), request_id=track["id"],
        )
    model = use_model(chat, {"reply": "Try your binary search variant."})
    reply = await chat.respond(owner, "Pick a problem from my list.", "choose", selected["id"])
    context = model.requests[0].system_text("volatile")
    assert "My binary search variant" in context
    assert "Private graph exercise" not in context
    assert reply["reply"] == "Try your binary search variant."


async def test_initial_coaching_direction_stays_ready_during_follow_up(chat, owner):
    use_model(
        chat,
        {"reply": "Here’s a direction for your reminders.", "direction": {
            "title": "Independent DSA practice",
            "goal": "Retry familiar problems unaided for a week",
            "pace": "balanced",
            "target_date": "",
            "weekly_minutes": 0,
            "study_preferences": "Try brute force first and mark incomplete attempts.",
        }},
        {"reply": "The important part is noticing when you would usually reach for a hint."},
    )
    message = (
        "Can I set up a reminder email for this? I want to retry familiar DSA problems on my own "
        "for a week, starting with brute force and marking unfinished attempts."
    )
    first = await chat.respond(owner, message, "reminders")
    proposal = chat.service.discussion(owner)[-1]["direction_draft"]
    assert first.get("actions") is None
    assert proposal["study_preferences"] == "Try brute force first and mark incomplete attempts."
    await chat.respond(owner, "What should I pay attention to?", "go-deeper")
    assert chat.service.discussion(owner)[-1]["direction_draft"] == proposal


async def test_model_can_ask_for_and_refine_a_partial_subscription(chat, owner):
    question = "What part of the Algorithms course are you using most right now?"
    initial = "Keep a record of the Algorithms course I've been working through at Example Academy."
    clarify = "Mostly revisiting graph problems."
    refine = "Can you make the notes clearer about how I'll use it?"
    refined = "Use the course for graph practice and review the reasoning after each attempt."
    model = use_model(
        chat,
        {"reply": question, "actions": ["add_subscription"],
         "subscription": {"name": "Algorithms", "provider": "Example Academy"}},
        {"reply": "I’ve drafted that for graph practice.", "actions": ["add_subscription"],
         "subscription": {"subject": "Graph practice", "notes": "Revisit graph problems."}},
        {"reply": "I’ve clarified the notes in your draft.", "actions": ["add_subscription"],
         "subscription": {"notes": refined}},
    )
    first = await chat.respond(owner, initial, "start-model-sub")
    assert first["reply"] == question
    assert first["actions"][0]["draft"] == {"name": "Algorithms", "provider": "Example Academy"}
    second = await chat.respond(owner, clarify, "clarify-model-sub")
    last = await chat.respond(owner, refine, "refine-model-sub")
    assert second["actions"][0]["id"] == last["actions"][0]["id"] == first["actions"][0]["id"]
    assert last["actions"][0]["draft"] == {
        "name": "Algorithms", "provider": "Example Academy", "subject": "Graph practice",
        "notes": refined,
    }
    assert "Revisit graph problems." in model.requests[-1].system_text("volatile")
    assert chat.service.data(owner)["subscriptions"] == []


@pytest.mark.parametrize(
    "approval", ["Start a subscription.", "I am okay with it.", "I approve."],
)
async def test_contextual_approval_saves_the_reviewed_subscription(chat, owner, approval):
    use_model(
        chat,
        {"reply": "Here’s the subscription draft for your review.",
         "actions": ["add_subscription"],
         "subscription": {"provider": "Example Academy", "subject": "DSA"}},
        {"reply": "I saved it to your subscriptions.", "decision": "save",
         "subscription": {"subject": "An unreviewed rewrite"}},
    )
    draft = await chat.respond(owner, "Save the DSA course I use at Example Academy.", "draft")
    result = await chat.respond(owner, approval, "approval")
    (reviewed,) = draft["actions"]
    (saved,) = result["actions"]
    assert saved["id"] == reviewed["id"]
    assert saved["saved"] is True
    (subscription,) = chat.service.data(owner)["subscriptions"]
    for field in ("name", "provider", "subject"):
        assert subscription[field] == reviewed["draft"][field]
    assert await chat.respond(owner, approval, "approval") == result
    assert chat.service.create_subscription(
        owner, reviewed["draft"], f"chat-subscription:{reviewed['id']}"
    ) == subscription
    assert len(chat.service.data(owner)["subscriptions"]) == 1


async def test_model_cannot_save_a_subscription_before_a_complete_draft_is_shown(chat, owner):
    model = use_model(
        chat,
        {"reply": "I saved it.", "decision": "save",
         "subscription": {"provider": "Example Academy", "subject": "DSA"}},
        {"reply": "Here’s a draft you can review.", "actions": ["add_subscription"],
         "subscription": {"provider": "Example Academy", "subject": "DSA"}},
    )
    reply = await chat.respond(owner, "Set up DSA from Example Academy.", "first-draft")
    assert reply["reply"] == "Here’s a draft you can review."
    assert model.dispatches == 2
    assert chat.service.data(owner)["subscriptions"] == []


async def test_approval_in_flight_cannot_save_a_revised_subscription_draft(chat, owner):
    use_model(chat, {"reply": "Here’s a draft to review.", "subscription": {
        "provider": "Example Academy", "subject": "DSA",
    }})
    await chat.respond(owner, "Track my DSA course from Example Academy.", "prepare")
    dispatched, release = asyncio.Event(), asyncio.Event()

    class ApprovalGate(asyncio.Event):
        async def wait(self):
            dispatched.set()
            await release.wait()

    model = GatedModel(
        [ApprovalGate(), coach_event(reply="Saved.", decision="save"), DONE],
        [coach_event(reply="I updated the draft.", subscription={"subject": "Graphs"}), DONE],
    )
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    approval = asyncio.create_task(chat.respond(owner, "I approve.", "stale-approval"))
    try:
        await asyncio.wait_for(dispatched.wait(), timeout=3)
        await chat.respond(owner, "Change the subject to Graphs.", "revise")
        release.set()
        with pytest.raises(DomainError, match="subscription draft changed"):
            await approval
    finally:
        if not approval.done():
            approval.cancel()
    assert chat.service.data(owner)["subscriptions"] == []


async def test_chat_offers_fresh_email_without_sending(chat, owner):
    track = existing(chat, owner, "DSA")
    use_model(chat, {"reply": "I can send the next DSA step by email.", "actions": ["send_note"]})
    reply = await chat.respond(
        owner, "Can you send me a fresh study email now?", "send", track["id"]
    )
    action = {"kind": "send_note"}
    assert reply["actions"] == [action]
    assert chat.service.discussion(owner)[-1]["actions"] == [action]
    assert chat.service.track(owner, track["id"]) == track
    assert chat.service.deliveries(owner) == []


async def test_chat_offers_a_subscription_draft_without_adding_it(chat, owner):
    subscription = {"name": "Algorithms", "provider": "Example Academy", "subject": "DSA"}
    model = GatedModel(
        [
            text(
                json.dumps(
                    {
                        "decision": "subscription",
                        "directions": [],
                        "reply": "I can save that subscription for you.",
                        "actions": ["add_subscription"],
                        "subscription": subscription,
                    }
                )
            ),
            DONE,
        ]
    )
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    reply = await chat.respond(
        owner, "I'd like to add my Algorithms subscription from Example Academy for DSA.", "add"
    )
    (action,) = reply["actions"]
    assert action["kind"] == "add_subscription"
    assert action["draft"] == subscription
    assert action["id"]
    assert await chat.respond(owner, "Add my subscription.", "add") == reply
    assert chat.service.discussion(owner)[-1]["actions"] == reply["actions"]
    assert chat.service.data(owner)["subscriptions"] == []

    request_id = f"chat-subscription:{action['id']}"
    saved = chat.service.create_subscription(
        owner, {**subscription, "name": "DSA course"}, request_id
    )
    assert chat.service.create_subscription(owner, subscription, request_id) == saved
    assert chat.service.data(owner)["subscriptions"] == [saved]
    assert chat.service.discussion(owner)[-1]["actions"][0]["saved"] is True


async def test_subscription_draft_uses_the_exact_url_the_owner_supplied(chat, owner):
    model = GatedModel(
        [
            text(
                json.dumps(
                    {
                        "decision": "subscription",
                        "directions": [],
                        "reply": "I can save that subscription for you.",
                        "actions": ["add_subscription"],
                        "subscription": {
                            "name": "Algorithms",
                            "provider": "Example Academy",
                            "subject": "DSA",
                            "url": "https://example.org/course",
                        },
                    }
                )
            ),
            DONE,
        ]
    )
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    reply = await chat.respond(
        owner,
        "Add Algorithms from Example Academy for DSA at https://example.org/course-python.",
        "add",
    )
    (action,) = reply["actions"]
    assert action["draft"] == {
        "name": "Algorithms",
        "provider": "Example Academy",
        "subject": "DSA",
    }


async def test_chat_carries_optional_subscription_details_through_approval(chat, owner):
    use_model(
        chat,
        {"reply": "Here’s the system design subscription draft.", "subscription": {
            "name": "HelloInterview", "provider": "HelloInterview", "subject": "system design",
        }},
        {"reply": "I’ve added the link, expiry, and how you want to use it.", "subscription": {
            "url": "https://example.org/system-design", "expires_on": "2027-01-15",
            "notes": "Use their system design course first.",
        }},
        {"reply": "Saved the updated subscription.", "decision": "save"},
    )
    await chat.respond(
        owner, "I already have a HelloInterview subscription for system design.", "mention"
    )
    await chat.respond(
        owner,
        "Here’s the course link https://example.org/system-design\n"
        "It expires on 2027-01-15.\nNotes: Use their system design course first.",
        "details",
    )
    approved = await chat.respond(owner, "Sure, that's right. Go ahead.", "approved")
    (action,) = approved["actions"]
    assert action["draft"] == {
        "name": "HelloInterview",
        "provider": "HelloInterview",
        "subject": "system design",
        "url": "https://example.org/system-design",
        "expires_on": "2027-01-15",
        "notes": "Use their system design course first.",
    }
    assert action["saved"] is True
    assert chat.service.data(owner)["subscriptions"][0]["notes"] == action["draft"]["notes"]


async def test_partial_subscription_survives_and_asks_only_for_the_missing_field(chat, owner):
    use_model(
        chat,
        {"reply": "Who is the provider for Algorithms?", "subscription": {
            "name": "Algorithms", "subject": "DSA",
        }},
        {"reply": "Here is the draft with Example Academy added.", "subscription": {
            "provider": "Example Academy",
        }},
        {"reply": "Saved.", "decision": "save"},
    )
    first = await chat.respond(
        owner, "Set up a subscription.\nName: Algorithms\nSubject: DSA", "start-subscription"
    )
    (partial,) = first["actions"]
    assert partial["draft"] == {"name": "Algorithms", "subject": "DSA"}
    assert "provider" in first["reply"].casefold()
    assert "subject" not in first["reply"].casefold()

    await chat.respond(owner, "Example Academy", "supply-provider")
    approved = await chat.respond(owner, "Yes, go ahead.", "confirm-subscription")
    (action,) = approved["actions"]
    assert action["draft"] == {
        "name": "Algorithms",
        "subject": "DSA",
        "provider": "Example Academy",
    }
    assert action["id"] == partial["id"]
    assert action["saved"] is True


async def test_chat_names_a_subscription_without_asking_for_a_label(chat, owner):
    use_model(
        chat,
        {"reply": "Which provider do you use?", "actions": ["add_subscription"]},
        {"reply": "What are you using Example Academy to study?", "subscription": {
            "provider": "Example Academy",
        }},
        {"reply": "Here’s the draft for DSA.", "subscription": {"subject": "DSA"}},
        {"reply": "I’ve updated the subject to Algorithms.", "subscription": {
            "subject": "Algorithms",
        }},
    )
    opening = await chat.respond(owner, "Set up a subscription", "open-subscription")
    assert "provider" in opening["reply"].casefold()

    await chat.respond(owner, "Example Academy", "give-provider")
    reply = await chat.respond(owner, "DSA", "give-subject")
    (action,) = reply["actions"]
    assert action["draft"] == {
        "name": "Example Academy · DSA",
        "provider": "Example Academy",
        "subject": "DSA",
    }

    correction = await chat.respond(owner, "Subject: Algorithms", "refine-subject")
    assert correction["actions"][0]["id"] == action["id"]
    assert correction["actions"][0]["draft"]["name"] == "Example Academy · Algorithms"
    assert chat.service.data(owner)["subscriptions"] == []


async def test_model_subscription_offer_does_not_require_a_display_name(chat, owner):
    model = GatedModel(
        [
            text(
                json.dumps(
                    {
                        "decision": "subscription",
                        "directions": [],
                        "reply": "Here’s the subscription to review.",
                        "actions": ["add_subscription"],
                        "subscription": {"provider": "Example Academy", "subject": "DSA"},
                    }
                )
            ),
            DONE,
        ]
    )
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    reply = await chat.respond(
        owner, "Save the subscription I use for DSA. The provider is Example Academy.", "offer"
    )
    assert reply["actions"][0]["draft"]["name"] == "Example Academy · DSA"
    assert reply["reply"] == "Here’s the subscription to review."


async def test_an_older_subscription_draft_gets_a_name_when_reopened(chat, owner):
    use_model(chat, {"reply": "Here’s a draft.", "subscription": {
        "provider": "Example Academy", "subject": "DSA",
    }})
    await chat.respond(
        owner, "Set up a subscription.\nProvider: Example Academy\nSubject: DSA", "old-draft"
    )

    def remove_suggestion(document):
        action = document["discussion"][-1]["actions"][0]
        action["draft"].pop("name")
        action.pop("name_suggested")
        return document

    chat.service.vault.update(owner.owner_id, remove_suggestion)
    assert (
        chat.service.discussion(owner)[-1]["actions"][0]["draft"]["name"] == "Example Academy · DSA"
    )


@pytest.mark.parametrize(
    ("message", "intervening_turn"),
    [("I approve everything.", False)],
)
async def test_approval_recovers_fields_for_an_existing_unfilled_action(
    chat, owner, message, intervening_turn
):
    chat.service.save_discussion(
        owner,
        user_text="I have a subscription to Example Academy for DSA. https://example.org/dsa",
        assistant_text="What would you like to study?",
        wording="template",
        request_id="old-turn",
        actions=[{"kind": "add_subscription"}],
    )
    if intervening_turn:

        def remove_legacy_id(document):
            document["discussion"][-1]["actions"][0].pop("id", None)
            return document

        chat.service.vault.update(owner.owner_id, remove_legacy_id)
        chat.service.save_discussion(
            owner,
            user_text="My study time varies.",
            assistant_text="Is there a deadline?",
            wording="template",
            request_id="old-follow-up",
        )
        existing(chat, owner, "DSA")
    use_model(chat, {"reply": "I recovered the details for review.", "subscription": {
        "name": "Example Academy", "provider": "Example Academy", "subject": "DSA",
        "url": "https://example.org/dsa",
    }})
    result = await chat.respond(owner, message, "recover")
    assert result["actions"][0]["draft"] == {
        "name": "Example Academy",
        "provider": "Example Academy",
        "subject": "DSA",
        "url": "https://example.org/dsa",
    }
    assert chat.service.data(owner)["subscriptions"] == []


async def test_corrections_update_separate_fields_in_the_same_pending_subscription(chat, owner):
    use_model(
        chat,
        {"reply": "Here’s the subscription draft.", "subscription": {
            "name": "Example Academy", "provider": "Example Academy", "subject": "DSA",
        }},
        {"reply": "I’ve revised the provider and subject.", "subscription": {
            "provider": "Graph School", "subject": "Graphs",
        }},
    )
    first = await chat.respond(owner, "I have a subscription to Example Academy for DSA.", "first")
    reply = await chat.respond(
        owner, "Actually, the provider is Graph School, Subject: Graphs", "correction"
    )
    (action,) = reply["actions"]
    assert action["id"] == first["actions"][0]["id"]
    assert action["draft"] == {
        "name": "Example Academy",
        "provider": "Graph School",
        "subject": "Graphs",
    }


def change(kind, explicit=True, **values):
    return {
        "kind": kind, "detail": "", "explicit": explicit, "goal": "", "title": "", "date": "",
        "pace": "", "tone": "", "minutes": 0, "weekday": "", **values,
    }


async def test_setup_proposes_topics_and_starts_on_a_clear_yes(chat, owner):
    direction = {
        "title": "HLD interviews", "goal": "Be ready for system design rounds", "pace": "balanced",
        "target_date": "", "weekly_minutes": 120, "study_preferences": "",
        "topics": ["Load balancing", "Caching", "Sharding"],
    }
    use_model(
        chat,
        {"reply": "I'd start with load balancing, caching and sharding.", "direction": direction},
        {"reply": "Great, starting now.", "decision": "start"},
    )
    message = "I want to prepare for HLD interviews."
    draft = await chat.respond(owner, message, "setup")
    assert await chat.respond(owner, message, "setup") == draft
    assert chat.service.data(owner)["tracks"] == []

    started = await chat.respond(owner, "Looks good, give it a go.", "go")

    assert started["started"] is True
    (track,) = chat.service.data(owner)["tracks"]
    assert (track["title"], track["status"]) == ("HLD interviews", "active")
    assert [item["topic"] for item in track["outline"]] == ["Load balancing", "Caching", "Sharding"]


async def test_discussion_keeps_model_explanations_with_numbered_points(chat, owner):
    answer = "1. Write down what you know.\n2. Identify the exact point where you get stuck."
    use_model(chat, {"reply": answer})
    reply = await chat.respond(owner, "How can I tell where I get stuck on DSA?", "help")
    assert reply == {"wording": "model", "reply": answer}
    assert chat.service.data(owner)["tracks"] == []


async def test_discussion_draft_requires_a_start_action(chat, owner):
    result = {
        "reply": "A short DSA session sounds workable. **Should we start there?**",
        "direction": {
            "title": "DSA practice",
            "goal": "Build confidence with one pattern at a time",
            "pace": "sustainable",
            "target_date": "",
            "weekly_minutes": 90,
            "study_preferences": "Short sessions",
        },
    }
    use_model(
        chat, {"reply": "How much time do you want to spend practicing?"}, result,
        {"reply": "Here’s the option to send a note.", "actions": ["send_note"]},
    )
    await chat.respond(owner, "I keep getting stuck on DSA.", "first")
    await chat.respond(owner, "I can do about 90 minutes a week.", "second")
    draft = chat.service.discussion(owner)[-1]["direction_draft"]
    assert chat.service.data(owner)["tracks"] == []

    await chat.respond(owner, "Send me a fresh study email now.", "offer-note")
    assert chat.service.discussion(owner)[-1]["direction_draft"]["id"] == draft["id"]
    assert chat.service.deliveries(owner) == []

    result = chat.service.start_coaching(
        owner,
        track_id=None,
        proposal_id=draft["id"],
        request_id="start",
    )
    assert result["status"] == "active"
    assert result["scheduled_from"] == "2026-10-23"
    assert chat.service.today(owner)["track"] is None
    assert (
        chat.service.start_coaching(
            owner,
            track_id=None,
            proposal_id=draft["id"],
            request_id="start-again",
        )
        == result
    )
    model = use_model(chat, {"reply": "Let’s build on what was getting you stuck."})
    await chat.respond(owner, "How do I begin?", "after-start", result["id"])
    owner_messages = [m.plain_text() for m in model.requests[0].messages if m.role == "user"]
    assert owner_messages == [
        "I keep getting stuck on DSA.", "I can do about 90 minutes a week.",
        "Send me a fresh study email now.", "How do I begin?",
    ]


async def test_explicit_overview_preserves_markdown_without_setting_direction(chat, owner):
    markdown = "**Focus**\n\n- Practice examples\n- Review what felt hard"
    model = GatedModel([coach_event(reply=markdown), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    reply = await chat.respond(owner, "Show me a brief overview of the plan.", "overview")
    assert reply["reply"] == markdown
    assert chat.service.data(owner)["tracks"] == []


async def test_only_explicit_changes_apply_to_the_selected_track(chat, owner):
    dsa = existing(chat, owner, "DSA")
    other = existing(chat, owner, "Networks")
    use_model(chat, {"reply": "Noted.", "changes": [
        change("pace", explicit=False, pace="intensive"),
        change("goal", goal="Networks only", title="Networks"),
        change("deadline", date="2026-12-15"),
        change("tone", tone="direct"),
    ]})

    await chat.respond(owner, "Deadline 15 Dec, be direct.", "update", dsa["id"])

    revised = chat.service.track(owner, dsa["id"])
    assert (revised["target_date"], revised["tone"]) == ("2026-12-15", "direct")
    assert (revised["pace"], revised["goal"]) == (dsa["pace"], dsa["goal"])
    assert chat.service.track(owner, other["id"]) == other


async def test_pause_discuss_then_explicit_resume(chat, owner):
    track = existing(chat, owner, "System Design")
    use_model(
        chat,
        {"reply": "I paused it.", "changes": [change("pause")]},
        {"reply": "What changed?", "changes": [change("resume", explicit=False)]},
        {"reply": "I resumed it.", "changes": [change("resume")]},
    )
    await chat.respond(owner, "Please pause my track.", "pause", track["id"])
    assert chat.service.track(owner, track["id"])["status"] == "paused"
    await chat.respond(owner, "Maybe I have more time now.", "talk", track["id"])
    assert chat.service.track(owner, track["id"])["status"] == "paused"
    await chat.respond(owner, "Resume my track.", "resume", track["id"])
    assert chat.service.track(owner, track["id"])["status"] == "active"


async def test_a_report_in_chat_is_recorded_for_the_teacher(chat, owner):
    track = existing(chat, owner, "HLD")
    use_model(chat, {"reply": "That's fine, we'll pick it up.", "report": {
        "outcome": "not_done", "reason": "time", "reason_text": "busy at work",
    }})

    await chat.respond(owner, "Didn't get to it, work ate my day.", "report", track["id"])

    (report,) = chat.service.data(owner)["checkins"]
    assert (report["outcome"], report["reason"], report["note"]) == (
        "not_done", "time", "busy at work",
    )


async def test_model_dialogue_is_scoped_to_selected_subject(chat, owner):
    selected = existing(chat, owner, "HLD")
    other = existing(chat, owner, "My unrelated writing track")
    chat.service.capture_source(
        owner,
        other["id"],
        url="https://example.org",
        title="Private course title",
        text="Private lesson",
        selection=False,
        request_id="capture",
    )
    model = use_model(chat, {"reply": "Which part of HLD feels least familiar?"})
    reply = await chat.respond(owner, "How should I narrow my focus?", "talk", selected["id"])
    assert reply["wording"] == "model"
    request = model.requests[0]
    assert "HLD" in request.system_text("volatile")
    assert "unrelated writing" not in request.system_text("volatile")
    assert "Private course" not in request.system_text("volatile")
    assert chat.service.track(owner, selected["id"]) == selected


async def test_bad_model_output_reports_an_error_without_saving_a_fake_reply(chat, owner):
    model = GatedModel([text("invalid"), DONE], [text("invalid"), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    with pytest.raises(DomainError, match="usable reply") as failed:
        await chat.respond(owner, "How do I get started?", "help")
    assert failed.value.retryable is True
    assert chat.service.discussion(owner) == []


def test_track_and_discussion_routes_accept_new_direction_fields(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], provider_mode="demo"), clock=clock
    )
    services = app.state.services
    coach = service(app.state.db, clock)
    initialized(coach, services.identity.local_context())
    services.study_coach = coach
    services.study_coach_chat = StudyCoachChat(coach, {}, BudgetService(app.state.db, clock))
    use_model(services.study_coach_chat, {"reply": "I updated your deadline.", "changes": [
        change("deadline", date="2026-12-15"),
    ]})
    with TestClient(app, headers=HEADERS) as client:
        response = client.post(
            f"{ROOT}/tracks",
            json={
                "title": "DSA",
                "goal": "Study DSA",
                "pace": "sustainable",
                "tone": "direct",
                "study_preferences": "Vary the exercises",
                "request_id": "create",
            },
        )
        assert response.status_code == 201, response.text
        track = response.json()
        assert track["target_date"] is None
        assert track["pace"] == "sustainable"
        assert track["tone"] == "direct"
        assert track["study_preferences"] == "Vary the exercises"
        path = f"{ROOT}/tracks/{track['id']}"
        response = client.patch(
            path,
            json={
                "request_id": "patch",
                "pace": "intensive",
                "tone": "warm",
                "study_preferences": None,
            },
        )
        assert response.json()["pace"] == "intensive"
        assert response.json()["study_preferences"] is None
        assert client.patch(path, json={"pace": "unknown", "request_id": "bad"}).status_code == 422
        response = client.post(
            f"{ROOT}/discuss",
            json={
                "track_id": track["id"],
                "text": "My deadline is 2026-12-15.",
                "request_id": "date",
            },
        )
        assert response.status_code == 200
        assert client.get(f"{ROOT}/data").json()["tracks"][0]["target_date"] == "2026-12-15"


async def test_start_my_subscription_repairs_a_legacy_command_as_name(chat, owner):
    chat.service.save_discussion(
        owner,
        user_text="I use Example Academy to study DSA.",
        assistant_text="What name should I use for the subscription?",
        wording="template",
        request_id="legacy-draft",
        actions=[{"kind": "add_subscription", "draft": {
            "provider": "Example Academy", "subject": "DSA",
        }}],
    )

    def store_old_label(document):
        action = document["discussion"][-1]["actions"][0]
        action["draft"]["name"] = "Start my subscription"
        action.pop("name_suggested", None)
        return document

    chat.service.vault.update(owner.owner_id, store_old_label)
    old = chat.service.discussion(owner)[-1]["actions"][0]
    assert old["draft"]["name"] == "Example Academy · DSA"
    use_model(chat, {"reply": "I saved your subscription.", "decision": "save"})
    reply = await chat.respond(owner, "Start my subscription", "start-pending")
    (action,) = reply["actions"]
    assert action["id"] == old["id"]
    assert action["draft"] == {
        "name": "Example Academy · DSA", "provider": "Example Academy", "subject": "DSA",
    }
    assert action["saved"] is True


async def test_fresh_subscription_does_not_recover_earlier_details(chat, owner):
    use_model(
        chat,
        {"reply": "Here’s the old draft.", "subscription": {
            "provider": "Example Academy", "subject": "DSA",
        }},
        {"reply": "What are you subscribed to this time?", "decision": "new"},
        {"reply": "Tell me which subscription you mean.", "actions": ["add_subscription"]},
        {"reply": "What do you use New Academy for?", "subscription": {"provider": "New Academy"}},
        {"reply": "The Cryptography draft is ready.", "subscription": {"subject": "Cryptography"}},
    )
    first = await chat.respond(
        owner, "Set up a subscription.\nProvider: Example Academy\nSubject: DSA", "old-sub"
    )
    fresh = await chat.respond(owner, "Start a fresh subscription", "fresh-sub")
    assert fresh["reply"] == "What are you subscribed to this time?"
    assert fresh["actions"][0]["id"] != first["actions"][0]["id"]
    assert fresh["actions"][0].get("draft", {}) == {}
    await chat.respond(owner, "Start my subscription", "resume-fresh")
    provider = await chat.respond(owner, "New Academy", "fresh-provider")
    assert provider["actions"][0]["draft"] == {"name": "New Academy", "provider": "New Academy"}
    finished = await chat.respond(owner, "Cryptography", "fresh-subject")
    assert finished["actions"][0]["draft"] == {
        "name": "New Academy · Cryptography", "provider": "New Academy", "subject": "Cryptography",
    }


async def test_fresh_subscription_model_uses_only_the_new_subscription_messages(chat, owner):
    use_model(chat, {"reply": "Here’s the first draft.", "subscription": {
        "provider": "Old Academy", "subject": "DSA",
    }})
    await chat.respond(
        owner, "Set up a subscription.\nProvider: Old Academy\nSubject: DSA", "old-sub"
    )
    model = GatedModel(
        [text(json.dumps({
            "decision": "new",
            "directions": [],
            "reply": "Where are you learning cryptography?",
            "subscription": {"subject": "Cryptography", "provider": "Old Academy"},
        })), DONE],
        [text(json.dumps({
            "decision": "subscription",
            "directions": [],
            "reply": "The new draft is ready to review.",
            "subscription": {"provider": "New Academy", "name": "Start a fresh subscription"},
        })), DONE],
    )
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model
    opening = await chat.respond(
        owner, "Start a fresh subscription for Cryptography", "fresh-sub"
    )
    assert opening["actions"][0]["draft"] == {"subject": "Cryptography"}
    reply = await chat.respond(owner, "New Academy", "fresh-provider")
    assert all("Old Academy" not in message.plain_text() for message in model.requests[1].messages)
    assert reply["actions"][0]["draft"] == {
        "name": "New Academy · Cryptography", "provider": "New Academy", "subject": "Cryptography",
    }
    assert reply["reply"] == "The new draft is ready to review."


async def test_reply_in_flight_cannot_enter_a_new_discussion(chat, owner):
    dispatched = asyncio.Event()

    class DispatchGate(asyncio.Event):
        async def wait(self):
            dispatched.set()
            return await super().wait()

    gate = DispatchGate()
    model = GatedModel([
        gate, coach_event(reply="What are you learning?"), DONE,
    ])
    model.capabilities = replace(model.capabilities, live=True)
    chat.models["conversation"] = model

    async def reset_while_waiting():
        await dispatched.wait()
        chat.service.new_discussion(owner, "reset")
        gate.set()

    reset = asyncio.create_task(reset_while_waiting())
    try:
        with pytest.raises(DomainError, match="A new discussion has started"):
            await asyncio.wait_for(chat.respond(owner, "Help me study maths", "old"), timeout=3)
    finally:
        reset.cancel()
    assert chat.service.discussion(owner) == []


def test_new_discussion_api_keeps_saved_study_data_and_starts_without_context(tmp_path, clock):
    app = create_app(
        Settings(data_dir=tmp_path, allowed_hosts=["testserver"], provider_mode="demo"), clock=clock
    )
    services = app.state.services
    coach = service(app.state.db, clock)
    owner = services.identity.local_context()
    initialized(coach, owner)
    services.study_coach = coach
    services.study_coach_chat = StudyCoachChat(coach, {}, BudgetService(app.state.db, clock))
    model = use_model(
        services.study_coach_chat,
        {"reply": "Here’s the old draft.", "subscription": {
            "provider": "Old Academy", "subject": "DSA",
        }},
        {
            "reply": "Which subscription would you like to start with?",
            "actions": ["add_subscription"],
        },
    )
    track = existing(services.study_coach_chat, owner, "DSA")
    subscription = coach.create_subscription(
        owner, {"name": "Existing course", "provider": "Saved Academy", "subject": "Math"}, "saved"
    )
    with TestClient(app, headers=HEADERS) as client:
        old = client.post(f"{ROOT}/discuss", json={
            "text": "Set up a subscription.\nProvider: Old Academy\nSubject: DSA",
            "track_id": track["id"], "request_id": "old-turn",
        }).json()
        assert old["actions"][0]["draft"]["provider"] == "Old Academy"
        reset = client.post(f"{ROOT}/discussion/new", json={"request_id": "fresh"})
        assert reset.status_code == 200, reset.text
        thread_id = reset.json()["discussion_id"]
        assert client.post(f"{ROOT}/discussion/new", json={"request_id": "fresh"}).json() == {
            "discussion_id": thread_id,
        }
        assert client.get(f"{ROOT}/discussion").json() == []
        data = client.get(f"{ROOT}/data").json()
        assert data["discussion"] == []
        assert data["tracks"] == [track]
        assert data["subscriptions"] == [subscription]
        stale = client.post(f"{ROOT}/discuss", json={
            "discussion_id": None, "text": "Yes", "request_id": "late",
        })
        assert stale.status_code == 409, stale.text
        result = client.post(f"{ROOT}/discuss", json={
            "discussion_id": thread_id, "track_id": None,
            "text": "Start my subscription", "request_id": "old-turn",
        }).json()
        assert result["reply"] == "Which subscription would you like to start with?"
        assert all("Old Academy" not in m.plain_text() for m in model.requests[-1].messages)
        assert result["actions"][0].get("draft", {}) == {}
        messages = client.get(f"{ROOT}/discussion").json()
        assert len(messages) == 2
        assert all(message["track_id"] is None for message in messages)
