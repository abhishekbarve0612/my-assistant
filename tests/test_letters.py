"""Letters (letters design, revision 2): drafts, Send, the reply job and its context pack,
correspondents, care, P.S. proposals, wrap up, privacy and deletion. Fake models only."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from assistant.agent import jobs as agent_jobs
from assistant.app import create_app
from assistant.config import Settings
from assistant.letters import follow_through
from assistant.letters.reply import problems
from model_fakes import DONE, GatedModel, set_budget, text, usage
from v3_support import HEADERS, run_jobs

OFF_DAY = (
    "Wasted the whole day again. Nervous about interviews. From tomorrow I'll do DSA, system"
    " design and Spring Boot every day, 4 hours minimum."
)


@pytest.fixture
def app(tmp_path, clock):
    agent_jobs.configure({})
    yield create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    agent_jobs.configure({})


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def client(app):
    return TestClient(app, headers=HEADERS)


def reply(
    letter="Dear Abhishek,\n\nFour hours a day from tomorrow is the plan of a bad day.",
    *,
    correspondent=None,
    patterns=(),
    proposals=(),
    risk="none",
    subject="An off day and a big plan",
):
    return {
        "reading": {
            "about": "An off day followed by an all-or-nothing plan.",
            "underneath": "Fear about interviews turned into a plan too big to start.",
            "needs": ["an honest push towards something small"],
            "asked_for": "",
            "patterns": [{"text": t, "refs": list(r)} for t, r in patterns],
            "not_shown": "",
            "risk": risk,
        },
        "correspondent": correspondent
        or {
            "id": "",
            "signature": "the old teacher",
            "style": "Unhurried, plain, a little stern, kind underneath.",
            "notices": "plans bigger than the day",
            "why": "He needs someone who has seen this many times.",
        },
        "letter": letter,
        "proposals": list(proposals),
        "note": "Off day, planned everything from tomorrow. Suggested one problem, 5 minutes.",
        "subject": subject,
    }


NEXT_STEP = {
    "kind": "next_step",
    "title": "Solve one easy array problem",
    "body": "Five minutes, then stop.",
    "items": [],
    "minutes": 5,
    "due": "tomorrow",
    "space": "",
    "mode": "none",
    "cue": "",
    "smaller": "",
}
PLAN = {
    "kind": "small_plan",
    "title": "Tomorrow, small",
    "body": "Three small things.",
    "items": [
        {"title": "One easy problem", "minutes": 5},
        {"title": "Read one Spring Boot page", "minutes": 10},
        {"title": "Walk", "minutes": 15},
    ],
    "minutes": 0,
    "due": "tomorrow",
    "space": "",
    "mode": "none",
    "cue": "",
    "smaller": "",
}


def live(app, clock, ctx, *replies):
    set_budget(app.state.db, clock, ctx)
    calls = [[text(json.dumps(r)), usage(3000, 600), DONE] for r in replies]
    model = GatedModel(*calls, paid=True)
    agent_jobs.configure({"conversation": model, "background": model})
    return model


def prompt_of(model, i=-1) -> str:
    return model.requests[i].messages[0].plain_text()


# Drafts and Send


def test_a_draft_is_saved_and_a_send_clears_only_the_revision_it_came_from(client):
    saved = client.put("/api/v1/letters/draft", json={"body": "Dear me"}).json()
    assert saved["revision"] == 1
    later = client.put(
        "/api/v1/letters/draft", json={"body": "Dear me, today", "base_revision": 1}
    ).json()
    assert later["revision"] == 2
    stale = client.put("/api/v1/letters/draft", json={"body": "old tab", "base_revision": 1})
    assert stale.status_code == 409
    assert stale.json()["details"]["draft"]["body"] == "Dear me, today"
    # Sent from revision 2, but he kept typing (revision 3): the newer words survive.
    client.put("/api/v1/letters/draft", json={"body": "Dear me, today. And", "base_revision": 2})
    sent = client.post(
        "/api/v1/letters",
        json={"body": "Dear me, today", "request_id": "s1", "draft_revision": 2},
    )
    assert sent.status_code == 201
    assert client.get("/api/v1/letters/draft").json()["body"] == "Dear me, today. And"
    # From the current revision, the draft is cleared.
    draft = client.get("/api/v1/letters/draft").json()
    client.post(
        "/api/v1/letters",
        json={"body": draft["body"], "request_id": "s2", "draft_revision": draft["revision"]},
    )
    assert client.get("/api/v1/letters/draft").json()["body"] == ""


def test_a_retried_send_returns_the_same_letter(client):
    first = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "same"}).json()
    again = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "same"}).json()
    assert first["id"] == again["id"]
    assert len(client.get("/api/v1/letters").json()["items"]) == 1
    clash = client.post("/api/v1/letters", json={"body": "other", "request_id": "same"})
    assert clash.status_code == 409


def test_an_empty_letter_is_refused(client):
    assert (
        client.post("/api/v1/letters", json={"body": " \n ", "request_id": "e"}).status_code == 422
    )


def test_demo_mode_says_plainly_that_nobody_read_it(client, services):
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "d"}).json()
    assert letter["reply_state"] == "writing" and letter["subject"].startswith("Wasted")
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    answer = got["messages"][-1]
    assert answer["wording"] == "demo" and "demo mode" in answer["body"].lower()
    assert answer["signature"] is None and got["reply_state"] == "idle"


# The reply


def test_a_reply_comes_from_a_chosen_correspondent_with_its_reading(
    app, client, services, clock, ctx
):
    model = live(app, clock, ctx, reply(proposals=[NEXT_STEP]))
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "r"}).json()
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    answer = got["messages"][-1]
    assert answer["wording"] == "model" and answer["signature"] == "the old teacher"
    assert answer["reading"]["why"].startswith("He needs someone")
    assert answer["proposals"][0]["kind"] == "next_step"
    assert (
        got["subject"] == "An off day and a big plan" and got["correspondent"] == "the old teacher"
    )
    assert got["unread"] and client.get("/api/v1/letters/unread-count").json() == {"count": 1}
    assert client.post(
        f"/api/v1/letters/{letter['id']}/read", json={"seq": answer["seq"]}
    ).json() == {"count": 0}
    request = model.requests[0]
    assert request.attribution["policy"] == "letter"
    pack = prompt_of(model)
    assert OFF_DAY in pack and "## Correspondents" in pack and "Records note" in pack
    cast = client.get("/api/v1/letters/correspondents").json()["items"]
    assert [c["signature"] for c in cast] == ["the old teacher"] and cast[0]["letters"] == 1


def test_the_next_letter_sees_the_cast_and_earlier_letters_and_can_bring_one_back(
    app, client, services, clock, ctx
):
    first = reply()
    model = live(app, clock, ctx, first)
    client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "a"})
    run_jobs(services)
    teacher = client.get("/api/v1/letters/correspondents").json()["items"][0]
    with app.state.db.read() as conn:
        letter_id = conn.execute("SELECT id FROM letters").fetchone()[0]
    again = reply(
        "You did the five minutes. Good.",
        correspondent={
            "id": teacher["id"],
            "signature": "",
            "style": "",
            "notices": "",
            "why": "He asked for the teacher.",
        },  # fmt: skip
        patterns=[("Second plan-everything letter", [f"letter:{letter_id[:8]}"])],
    )
    agent_jobs.configure({"conversation": model, "background": model})
    model.calls.append([text(json.dumps(again)), usage(3000, 600), DONE])
    clock.advance(days=1)
    client.post("/api/v1/letters", json={"body": "Dear teacher, I did it.", "request_id": "b"})
    run_jobs(services)
    pack = prompt_of(model)
    assert teacher["id"] in pack and f"letter:{letter_id[:8]}" in pack and OFF_DAY in pack
    cast = client.get("/api/v1/letters/correspondents").json()["items"]
    assert len(cast) == 1 and cast[0]["letters"] == 2


def test_a_pattern_without_records_is_rejected_and_only_he_retries(
    app, client, services, clock, ctx
):
    bad = reply(patterns=[("You never finish anything", ["day:1999-01-01"])])
    model = live(app, clock, ctx, bad, bad)
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "x"}).json()
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    assert got["reply_state"] == "failed" and "letter rules" in got["reply_error"]
    assert len(model.requests) == 2  # the call and its one repair round, nothing more
    assert [m["author"] for m in got["messages"]] == ["owner"]
    run_jobs(services)
    assert len(model.requests) == 2  # nothing retries on its own
    model.calls.append([text(json.dumps(reply())), usage(3000, 600), DONE])
    client.post(f"/api/v1/letters/{letter['id']}/retry", json={"request_id": "x2"})
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    assert got["reply_state"] == "idle" and got["messages"][-1]["author"] == "assistant"


def test_the_checks_name_each_problem():
    data = reply(
        "As a licensed therapist I think you have depression.",
        correspondent={"id": "nobody", "signature": "", "style": "", "notices": "", "why": "x"},
        patterns=[("Unbacked", [])],
        proposals=[
            {**NEXT_STEP, "due": "none"},
            {**PLAN, "items": []},
            {**NEXT_STEP, "kind": "experiment"},
        ],
    )
    found = problems(data, {"refs": [], "correspondents": [], "kinds": ["next_step", "small_plan"]})
    joined = " | ".join(found)
    assert "no records under it" in joined
    assert "not one of the correspondents" in joined
    assert "needs due" in joined and "needs 1 to 4 items" in joined
    assert "can't be offered yet" in joined
    assert "professional role" in joined
    concern = reply(risk="concern", proposals=[NEXT_STEP])
    assert any("concern" in p for p in problems(concern, {"refs": [], "correspondents": []}))
    step_two = reply(
        "Certainly! Here is my reply.",
        correspondent={"id": "c2", "signature": "", "style": "", "notices": "", "why": "x"},
        proposals=[
            {**NEXT_STEP, "kind": "study_session", "space": "space:nowhere"},
            {**NEXT_STEP, "kind": "experiment"},
            {**NEXT_STEP, "kind": "talk_it_through", "body": "Talk"},
        ],
    )
    found = " | ".join(
        problems(
            step_two,
            {"refs": [], "correspondents": ["c1", "c2"], "spaces": [], "keep_correspondent": "c1"},
        )
    )
    assert "space ref" in found and "mode ask or drill" in found
    assert "a cue and smaller" in found and "the brief in body" in found
    assert "same correspondent" in found and "stock filler" in found


def test_a_crisis_letter_gets_the_care_reply_at_once_without_a_model(
    app, client, services, clock, ctx
):
    model = live(app, clock, ctx)
    letter = client.post(
        "/api/v1/letters", json={"body": "I don't want to be alive anymore.", "request_id": "c"}
    ).json()
    answer = letter["messages"][-1]
    assert answer["wording"] == "care" and "14416" in answer["body"]
    assert letter["reply_state"] == "idle" and not answer["proposals"]
    run_jobs(services)
    assert model.dispatches == 0


# Correspondence


def test_one_reply_at_a_time_and_wrap_up_waits_for_it(app, client, services, clock, ctx):
    live(app, clock, ctx, reply(), reply("Heard you."))
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "o"}).json()
    lid = letter["id"]
    busy = client.post(f"/api/v1/letters/{lid}/replies", json={"body": "and", "request_id": "o2"})
    assert busy.status_code == 409
    assert client.post(f"/api/v1/letters/{lid}/wrap", json={"request_id": "w0"}).status_code == 409
    run_jobs(services)
    got = client.post(
        f"/api/v1/letters/{lid}/replies",
        json={"body": "I only wanted to vent.", "request_id": "o3"},
    ).json()
    assert got["reply_state"] == "writing"
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{lid}").json()
    assert [m["author"] for m in got["messages"]] == ["owner", "assistant", "owner", "assistant"]
    wrapped = client.post(f"/api/v1/letters/{lid}/wrap", json={"request_id": "w1"}).json()
    assert wrapped["state"] == "wrapped"
    assert client.get("/api/v1/letters?view=ongoing").json()["items"] == []
    assert client.get("/api/v1/letters?view=wrapped").json()["items"][0]["id"] == lid
    refused = client.post(f"/api/v1/letters/{lid}/replies", json={"body": "x", "request_id": "o4"})
    assert refused.status_code == 409
    client.post(f"/api/v1/letters/{lid}/reopen", json={"request_id": "w2"})
    assert client.get("/api/v1/letters?view=ongoing").json()["items"][0]["id"] == lid


def test_a_stopped_reply_keeps_his_words_and_can_be_retried(app, client, services, clock, ctx):
    model = live(app, clock, ctx, reply())
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "k"}).json()
    stopped = client.post(f"/api/v1/letters/{letter['id']}/cancel").json()
    assert stopped["reply_state"] == "failed" and stopped["messages"][0]["body"] == OFF_DAY
    run_jobs(services)
    assert model.dispatches == 0


def test_sleep_on_it_writes_the_reply_next_morning(app, client, services, clock, ctx):
    model = live(app, clock, ctx, reply())
    letter = client.post(
        "/api/v1/letters", json={"body": OFF_DAY, "request_id": "z", "sleep_on_it": True}
    ).json()
    assert letter["reply_state"] == "held" and letter["hold_until"].startswith("2026-10-23T01:30")
    run_jobs(services)
    assert model.dispatches == 0
    clock.advance(days=1)
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    assert model.dispatches == 1 and got["reply_state"] == "idle" and got["unread"]


def test_reading_and_listing_make_no_model_calls(app, client, services, clock, ctx):
    model = live(app, clock, ctx, reply())
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "n"}).json()
    run_jobs(services)
    before = model.dispatches
    client.get("/api/v1/letters")
    client.get(f"/api/v1/letters/{letter['id']}")
    client.get("/api/v1/letters/unread-count")
    client.post(f"/api/v1/letters/{letter['id']}/read", json={"seq": 2})
    client.patch(f"/api/v1/letters/{letter['id']}", json={"subject": "Mine"})
    run_jobs(services)
    assert model.dispatches == before
    assert client.get(f"/api/v1/letters/{letter['id']}").json()["subject"] == "Mine"


# P.S. proposals


def test_a_next_step_becomes_one_personal_task_once(app, client, services, clock, ctx):
    live(app, clock, ctx, reply(proposals=[NEXT_STEP, PLAN]))
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "p"}).json()
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    step, plan = got["messages"][-1]["proposals"]
    url = f"/api/v1/letters/{letter['id']}/proposals"
    used = client.post(f"{url}/{step['id']}/use", json={"request_id": "u1"}).json()
    again = client.post(f"{url}/{step['id']}/use", json={"request_id": "u1"}).json()
    assert used["state"] == "used" and used["result"] == again["result"]
    other_tab = client.post(f"{url}/{step['id']}/use", json={"request_id": "u9"}).json()
    assert other_tab["result"] == used["result"]
    [action_id] = used["result"]["action_ids"]
    action = services.coaching.get_action(ctx, action_id)
    assert action["state"] == "accepted" and action["title"] == "Solve one easy array problem"
    space = services.workspaces.find_personal_space(ctx)
    assert action["workspace_id"] == space["workspace_id"]
    chosen = client.post(f"{url}/{plan['id']}/use", json={"request_id": "u2", "items": [0, 2]})
    titles = [
        services.coaching.get_action(ctx, a)["title"] for a in chosen.json()["result"]["action_ids"]
    ]
    assert titles == ["One easy problem", "Walk"]
    # Using a P.S. never sends or wraps the letter, and it counts as "acted" for the voice.
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    assert got["state"] == "ongoing" and len(got["messages"]) == 2
    cast = client.get("/api/v1/letters/correspondents").json()["items"]
    assert cast[0]["signals"] == {"acted": 2}


def test_a_ps_can_be_set_aside_and_a_reply_can_be_marked_how_it_landed(
    app, client, services, clock, ctx
):
    live(app, clock, ctx, reply(proposals=[NEXT_STEP]))
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "q"}).json()
    run_jobs(services)
    answer = client.get(f"/api/v1/letters/{letter['id']}").json()["messages"][-1]
    pid = answer["proposals"][0]["id"]
    dismissed = client.post(f"/api/v1/letters/{letter['id']}/proposals/{pid}/dismiss").json()
    assert dismissed["state"] == "dismissed"
    refused = client.post(
        f"/api/v1/letters/{letter['id']}/proposals/{pid}/use", json={"request_id": "q2"}
    )
    assert refused.status_code == 409
    url = f"/api/v1/letters/{letter['id']}/messages/{answer['id']}/signal"
    client.post(url, json={"kind": "too_harsh"})
    client.post(url, json={"kind": "helped"})
    cast = client.get("/api/v1/letters/correspondents").json()["items"]
    assert cast[0]["signals"] == {"helped": 1, "too_harsh": 0}


# Context, privacy and deletion


def test_the_pack_reads_recorded_activity_and_accepted_steps(app, client, services, clock, ctx):
    workspace = services.workspaces.create(ctx, "Java Springboot", "w1")["id"]
    thread = services.workspaces.create_thread(ctx, workspace, "Beans", "tutor", "t1")["id"]
    with app.state.db.write() as conn:
        for i in range(3):
            at = (clock.now() - timedelta(days=2)).isoformat()
            conn.execute("PRAGMA defer_foreign_keys = ON")
            conn.execute(
                "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role,"
                " state, user_message_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, 'tutor', 'completed', ?, ?)",
                (f"turn{i}", ctx.owner_id, thread, workspace, f"rq{i}", f"msg{i}", at),
            )  # fmt: skip
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, ?, ?, ?, 'user', 'q', 'complete', ?)",
                (f"msg{i}", ctx.owner_id, thread, f"turn{i}", i, at),
            )  # fmt: skip
    model = live(app, clock, ctx, reply(proposals=[NEXT_STEP]), reply())
    first = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "h1"}).json()
    run_jobs(services)
    pid = client.get(f"/api/v1/letters/{first['id']}").json()["messages"][-1]["proposals"][0]["id"]
    action = client.post(
        f"/api/v1/letters/{first['id']}/proposals/{pid}/use", json={"request_id": "h2"}
    ).json()["result"]["action_ids"][0]
    client.post("/api/v1/letters", json={"body": "Another day.", "request_id": "h3"})
    run_jobs(services)
    pack = prompt_of(model)
    assert "3 chat turns in Java Springboot" in pack and "day:2026-10-20" in pack
    assert f"action:{action[:8]}" in pack and "Solve one easy array problem" in pack


def test_a_private_letter_stays_out_of_later_letters(app, client, services, clock, ctx):
    model = live(app, clock, ctx, reply(), reply())
    secret = client.post(
        "/api/v1/letters", json={"body": "Something only for this letter.", "request_id": "v1"}
    ).json()
    client.patch(f"/api/v1/letters/{secret['id']}", json={"private": True})
    run_jobs(services)
    client.post("/api/v1/letters", json={"body": "A new day.", "request_id": "v2"})
    run_jobs(services)
    assert "Something only for this letter." not in prompt_of(model)


def test_letters_never_reach_study_chat_context(app, client, services, clock, ctx):
    live(app, clock, ctx, reply())
    client.post(
        "/api/v1/letters", json={"body": "MARKER-7731 my private letter", "request_id": "m"}
    )
    run_jobs(services)
    workspace = services.workspaces.create(ctx, "Java", "w2")["id"]
    thread = services.workspaces.create_thread(ctx, workspace, "Beans", "tutor", "t2")["id"]
    slow, volatile = services.conversations.context_layers(
        ctx, workspace, thread, "tutor", "What is a bean? my private letter"
    )
    assert "MARKER-7731" not in slow + volatile
    services.workspaces.personal_space(ctx, "me")
    space = services.workspaces.find_personal_space(ctx)
    slow, volatile = services.conversations.context_layers(
        ctx, space["workspace_id"], space["thread"]["id"], "mentor", "my private letter"
    )
    assert "MARKER-7731" not in slow + volatile


def test_deleting_a_letter_removes_it_and_keeps_accepted_tasks(app, client, services, clock, ctx):
    live(app, clock, ctx, reply(proposals=[NEXT_STEP]))
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "del"}).json()
    run_jobs(services)
    pid = client.get(f"/api/v1/letters/{letter['id']}").json()["messages"][-1]["proposals"][0]["id"]
    action = client.post(
        f"/api/v1/letters/{letter['id']}/proposals/{pid}/use", json={"request_id": "del2"}
    ).json()["result"]["action_ids"][0]
    gone = client.post(
        "/api/v1/deletions",
        json={"target_kind": "letter", "target_id": letter["id"], "request_id": "del3"},
    )
    assert gone.status_code in (200, 201), gone.text
    assert client.get(f"/api/v1/letters/{letter['id']}").status_code == 404
    with app.state.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM letter_messages").fetchone()[0] == 0
    assert services.coaching.get_action(ctx, action)["state"] == "accepted"


def test_another_owner_cannot_see_a_letter(app, client, services, clock, ctx, other_owner):
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "iso"}).json()
    with pytest.raises(Exception) as caught:
        services.letters.get(other_owner, letter["id"])
    assert getattr(caught.value, "code", "") == "not_found"


def test_the_live_check_runs_every_sample_letter_under_its_cap(monkeypatch, tmp_path):
    import sys
    from pathlib import Path

    import assistant.app as app_module

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from evals.letters import run as check

    replies = [reply(subject="") for _ in check.LETTERS]
    model = GatedModel(*[[text(json.dumps(r)), usage(3000, 600), DONE] for r in replies], paid=True)
    monkeypatch.setattr(
        app_module, "build_models", lambda *a, **k: {"conversation": model, "background": model}
    )
    out = tmp_path / "report.md"
    assert check.main(["--live", "--budget-usd", "1", "--out", str(out)]) == 0
    report = out.read_text()
    assert "## off-day-big-plan" in report and "the old teacher" in report
    assert "All passed." in report
    # The crisis letter got the care reply without a call; every other letter got one.
    assert model.dispatches == len(check.LETTERS) - 1
    assert check.main(["--live"]) == 2


# Step 2: linked chips, more kinds of P.S., follow-ups and the Telegram ping


def _first_letter_with_a_used_step(app, client, services, clock, ctx, *more):
    model = live(app, clock, ctx, reply(proposals=[NEXT_STEP]), *more)
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "f1"}).json()
    run_jobs(services)
    pid = client.get(f"/api/v1/letters/{letter['id']}").json()["messages"][-1]["proposals"][0]["id"]
    used = client.post(
        f"/api/v1/letters/{letter['id']}/proposals/{pid}/use", json={"request_id": "f2"}
    ).json()
    return model, letter, used["result"]["action_ids"][0]


def test_reading_chips_point_to_the_exact_records(app, client, services, clock, ctx):
    model, first, action_id = _first_letter_with_a_used_step(app, client, services, clock, ctx)
    refs = [f"action:{action_id[:8]}", f"letter:{first['id'][:8]}"]
    model.calls.append(
        [text(json.dumps(reply(patterns=[("Starts small, then stops", refs)]))), usage(1, 1), DONE]
    )
    second = client.post("/api/v1/letters", json={"body": "Again.", "request_id": "f3"}).json()
    run_jobs(services)
    reading = client.get(f"/api/v1/letters/{second['id']}").json()["messages"][-1]["reading"]
    assert reading["targets"] == {
        refs[0]: {"kind": "action", "id": action_id},
        refs[1]: {"kind": "letter", "id": first["id"]},
    }


def test_study_session_experiment_and_talk_ps_do_one_thing_each(app, client, services, clock, ctx):
    space_id = services.workspaces.create(ctx, "Java Springboot", "w1")["id"]
    space = f"space:{space_id[:8]}"
    study = {**NEXT_STEP, "kind": "study_session", "title": "Bean scopes", "due": "none"}
    experiment = {
        **NEXT_STEP,
        "kind": "experiment",
        "title": "Desk after dinner",
        "body": "Open one problem and read it.",
        "cue": "After dinner, at my desk",
        "smaller": "Only read the problem",
        "due": "none",
    }
    talk = {
        **NEXT_STEP,
        "kind": "talk_it_through",
        "body": "Why big plans feel safer than small ones.",
    }
    model = live(
        app,
        clock,
        ctx,
        reply(proposals=[{**study, "space": space, "mode": "drill"}, experiment, talk]),
    )
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "k"}).json()
    run_jobs(services)
    assert f"{space} “Java Springboot”" in prompt_of(model)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()["messages"][-1]["proposals"]
    assert got[0]["detail"] == {"space": space, "workspace_id": space_id, "mode": "drill"}
    url = f"/api/v1/letters/{letter['id']}/proposals"

    opened = client.post(f"{url}/{got[0]['id']}/use", json={"request_id": "k1"}).json()
    assert opened["result"] == {
        "workspace_id": space_id,
        "workspace_title": "Java Springboot",
        "topic": "Bean scopes",
        "mode": "drill",
    }
    # An experiment needs a personal goal; with none it says so and changes nothing.
    no_goal = client.post(f"{url}/{got[1]['id']}/use", json={"request_id": "k2"})
    assert no_goal.status_code == 409 and no_goal.json()["code"] == "goal_required"
    me = services.workspaces.personal_space(ctx, "me")
    goal = services.coaching.create_goal(ctx, me["workspace_id"], "Interview ready", True, "g")
    assert client.get("/api/v1/letters/goals").json()["items"] == [
        {"id": goal["id"], "title": "Interview ready"}
    ]
    tried = client.post(f"{url}/{got[1]['id']}/use", json={"request_id": "k3"}).json()
    habit = next(
        h for h in services.habits.list(ctx) if h["id"] == tried["result"]["experiment_id"]
    )
    assert habit["cue"] == "After dinner, at my desk" and habit["state"] == "proposed"

    brief = client.post(f"{url}/{got[2]['id']}/use", json={"request_id": "k4"}).json()
    assert brief["result"]["brief"].startswith("Why big plans")
    assert (
        brief["result"]["thread_id"] == services.workspaces.find_personal_space(ctx)["thread"]["id"]
    )
    letter = client.get(f"/api/v1/letters/{letter['id']}").json()
    assert len(letter["messages"]) == 2 and letter["state"] == "ongoing"


def test_a_follow_up_comes_once_after_the_step_was_due_from_the_same_voice(
    app, client, services, clock, ctx
):
    model, letter, action_id = _first_letter_with_a_used_step(app, client, services, clock, ctx)
    client.post(f"/api/v1/letters/{letter['id']}/wrap", json={"request_id": "w"})
    db = app.state.db
    # Due tomorrow at 21:00 his time: nothing yet.
    assert follow_through.queue_follow_ups(db, clock) == 0
    clock.set(clock.now() + timedelta(days=2))  # 10:00 his time, the day after it was due
    [cast] = client.get("/api/v1/letters/correspondents").json()["items"]
    same = {"id": cast["id"], "signature": "", "style": "", "notices": "", "why": "Same voice."}
    model.calls.append(
        [text(json.dumps(reply("Dear Abhishek, how did the five minutes go?", correspondent=same)))]
        + [usage(1, 1), DONE]
    )
    assert follow_through.queue_follow_ups(db, clock) == 1
    assert follow_through.queue_follow_ups(db, clock) == 0  # one a day, once per step
    run_jobs(services)
    asked = prompt_of(model)
    assert "you write first" in asked and f"action:{action_id[:8]}" in asked
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    note = got["messages"][-1]
    assert note["wording"] == "follow_up" and note["signature"] == "the old teacher"
    assert got["state"] == "ongoing" and got["subject"] == "An off day and a big plan"
    assert client.get("/api/v1/letters/unread-count").json()["count"] == 1
    clock.set(clock.now() + timedelta(days=1))
    assert follow_through.queue_follow_ups(db, clock) == 0


def test_follow_ups_can_be_turned_off_and_need_no_model(app, client, services, clock, ctx):
    _, letter, _ = _first_letter_with_a_used_step(app, client, services, clock, ctx)
    clock.set(clock.now() + timedelta(days=2))
    off = client.patch("/api/v1/letters/settings", json={"follow_ups": False}).json()
    assert off == {"follow_ups": False, "telegram": True}
    assert follow_through.queue_follow_ups(app.state.db, clock) == 0
    client.patch("/api/v1/letters/settings", json={"follow_ups": True})
    agent_jobs.configure({})  # no model: a plain question, from the same signature
    assert follow_through.queue_follow_ups(app.state.db, clock) == 1
    run_jobs(services)
    note = client.get(f"/api/v1/letters/{letter['id']}").json()["messages"][-1]
    assert note["wording"] == "follow_up" and "How did it go?" in note["body"]
    assert note["signature"] == "the old teacher"


def test_the_telegram_ping_names_the_voice_never_the_words(app, client, services, clock, ctx):
    live(app, clock, ctx, reply())
    with app.state.db.write() as conn:
        conn.execute(
            "INSERT INTO telegram_links (owner_id, chat_id, linked_at) VALUES (?, 42, ?)",
            (ctx.owner_id, clock.now().isoformat()),
        )
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "t"}).json()
    run_jobs(services)
    sent = []
    send = lambda chat, words: sent.append((chat, words))  # noqa: E731
    from assistant.telegram.service import linked_chat

    assert follow_through.send_pings(app.state.db, clock, send, linked_chat) == 1
    assert sent == [(42, "A letter from the old teacher is waiting in Inbox.")]
    assert follow_through.send_pings(app.state.db, clock, send, linked_chat) == 0
    # Turned off: no ping for the next reply.
    client.patch("/api/v1/letters/settings", json={"telegram": False})
    client.post(f"/api/v1/letters/{letter['id']}/replies", json={"body": "ok", "request_id": "t2"})
    assert follow_through.send_pings(app.state.db, clock, send, linked_chat) == 0
