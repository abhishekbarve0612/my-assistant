# ruff: noqa: F811 - pytest fixtures imported from test_letters
"""Letters step 2: commitments, check-ins, the follow-up note, Telegram line, and the
Talk / study session / experiment P.S. Fake models only."""

from __future__ import annotations

from datetime import timedelta

from assistant.letters.follow_through import FollowThrough, telegram_lines
from test_letters import (  # noqa: F401 - fixtures
    NEXT_STEP,
    OFF_DAY,
    app,
    client,
    ctx,
    live,
    reply,
    services,
)
from v3_support import run_jobs

TALK = {
    "kind": "talk_it_through",
    "title": "Talk through the interview fear",
    "body": "What exactly feels scary about the interviews, and what one prep step helps.",
    "items": [],
    "minutes": 0,
    "due": "none",
}
STUDY = {
    "kind": "study_session",
    "title": "Spring bean scopes",
    "body": "It came up twice this week.",
    "items": [],
    "minutes": 0,
    "due": "none",
}
EXPERIMENT = {
    "kind": "experiment",
    "title": "One problem after morning tea",
    "body": "After morning tea, open one easy problem. Smaller: just read it.",
    "items": [],
    "minutes": 0,
    "due": "none",
}


def _accept_step(app, client, services, clock, ctx, proposals=(NEXT_STEP,)):
    live(app, clock, ctx, reply(proposals=list(proposals)))
    letter = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "s"}).json()
    run_jobs(services)
    got = client.get(f"/api/v1/letters/{letter['id']}").json()
    return letter["id"], got["messages"][-1]["proposals"]


def _use(client, letter_id, proposal, **body):
    return client.post(
        f"/api/v1/letters/{letter_id}/proposals/{proposal['id']}/use",
        json={"request_id": f"use-{proposal['id']}", **body},
    )


def test_an_accepted_step_becomes_a_commitment_due_tomorrow(app, client, services, clock, ctx):
    letter_id, [step] = _accept_step(app, client, services, clock, ctx)
    used = _use(client, letter_id, step).json()
    [action_id] = used["result"]["action_ids"]
    got = client.get(f"/api/v1/letters/{letter_id}").json()
    assert [c["action_id"] for c in got["commitments"]] == [action_id]
    # Due tomorrow: not on Today yet.
    assert client.get("/api/v1/letters/commitments").json()["items"] == []
    clock.set(clock.now() + timedelta(days=1, hours=2))
    due = client.get("/api/v1/letters/commitments").json()["items"]
    assert [d["action_id"] for d in due] == [action_id]
    assert due[0]["correspondent"] == "the old teacher"


def test_a_check_in_records_his_words_finishes_the_task_and_reaches_the_next_letter(
    app, client, services, clock, ctx
):
    letter_id, [step] = _accept_step(app, client, services, clock, ctx)
    [action_id] = _use(client, letter_id, step).json()["result"]["action_ids"]
    clock.set(clock.now() + timedelta(days=1, hours=2))
    body = {"outcome": "done", "words": "Did it in seven minutes.", "request_id": "c1"}
    url = f"/api/v1/letters/commitments/{action_id}/check-in"
    first = client.post(url, json=body)
    assert first.status_code == 200, first.text
    assert client.post(url, json=body).json() == first.json()
    assert services.coaching.get_action(ctx, action_id)["state"] == "completed"
    assert client.get("/api/v1/letters/commitments").json()["items"] == []
    model = live(app, clock, ctx, reply())
    client.post("/api/v1/letters", json={"body": "Next day.", "request_id": "n"})
    run_jobs(services)
    pack = model.requests[-1].messages[0].plain_text()
    assert "Checked in: done." in pack and "Did it in seven minutes." in pack


def test_one_follow_up_note_a_day_about_a_missed_step_with_an_off_switch(
    app, client, services, clock, ctx
):
    letter_id, [step] = _accept_step(app, client, services, clock, ctx)
    [action_id] = _use(client, letter_id, step).json()["result"]["action_ids"]
    client.post(f"/api/v1/letters/{letter_id}/wrap", json={"request_id": "w"})
    follow = FollowThrough(app.state.db, clock, services.coaching)
    # Not before it was due.
    assert follow.tick(ctx) is None
    # The day after it was due, late morning: one short note, no model call.
    clock.set(clock.now() + timedelta(days=2))
    now = clock.now()
    clock.set(now.replace(hour=6))  # 11:30 in Asia/Kolkata, or later in UTC-based zones
    message_id = follow.tick(ctx)
    assert message_id is not None
    assert follow.tick(ctx) is None  # at most one a day
    got = client.get(f"/api/v1/letters/{letter_id}").json()
    note = got["messages"][-1]
    assert note["id"] == message_id and note["wording"] == "follow_up"
    assert "Solve one easy array problem" in note["body"]
    assert note["signature"] == "the old teacher"
    assert got["state"] == "ongoing" and got["unread"]
    assert got["commitments"][0]["follow_up_message_id"] == message_id
    # Telegram gets one line without letter text.
    with app.state.db.read() as conn:
        lines = telegram_lines(conn, ctx, clock)
    assert lines and "Solve one" not in lines[0] and "the old teacher" in lines[0]
    # The off switch stops the notes and the Telegram line.
    off = client.put("/api/v1/letters/settings", json={"follow_ups": False, "telegram": False})
    assert off.json() == {"follow_ups": False, "telegram": False}
    with app.state.db.read() as conn:
        assert telegram_lines(conn, ctx, clock) == []
    _ = action_id


def test_talk_study_session_and_experiment_ps(app, client, services, clock, ctx):
    workspace = services.workspaces.create(ctx, "Java Springboot", "w1")["id"]
    letter_id, (talk, study, experiment) = _accept_step(
        app, client, services, clock, ctx, proposals=(TALK, STUDY, EXPERIMENT)
    )
    brief = _use(client, letter_id, talk).json()
    assert brief["result"]["brief"].startswith("What exactly")

    opened = _use(client, letter_id, study, mode="drill")
    assert opened.status_code == 200, opened.text
    result = opened.json()["result"]
    assert result["workspace_id"] == workspace and result["mode"] == "drill"
    thread = services.workspaces.get_thread(ctx, result["thread_id"])
    assert thread["title"] == "Spring bean scopes"

    refused = _use(client, letter_id, experiment, cue="", smaller="")
    assert refused.status_code == 422
    proposed = _use(
        client,
        letter_id,
        experiment,
        cue="After morning tea",
        action="Open one easy problem",
        smaller="Just read it",
    )
    assert proposed.status_code == 200, proposed.text
    experiment_id = proposed.json()["result"]["experiment_id"]
    [habit] = [h for h in services.habits.list(ctx) if h["id"] == experiment_id]
    assert habit["cue"] == "After morning tea" and habit["state"] == "proposed"
