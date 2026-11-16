# ruff: noqa: F811 - pytest fixtures imported from test_letters
"""Letters step 3: a voice per correspondent and the Correspondents page. Fake models only."""

from __future__ import annotations

from assistant.letters.service import LETTER_VOICES
from test_letters import (  # noqa: F401 - fixtures
    OFF_DAY,
    app,
    client,
    ctx,
    live,
    reply,
    services,
)
from v3_support import run_jobs


def _other(name):
    return {
        "id": "",
        "signature": name,
        "style": "Warm and quick.",
        "notices": "small wins",
        "why": "A lighter voice fits.",
    }


def test_each_new_correspondent_gets_its_own_voice_and_replies_carry_it(
    app, client, services, clock, ctx
):
    live(app, clock, ctx, reply(), reply(correspondent=_other("an old friend")))
    first = client.post("/api/v1/letters", json={"body": OFF_DAY, "request_id": "a"}).json()
    run_jobs(services)
    second = client.post("/api/v1/letters", json={"body": "Good day.", "request_id": "b"}).json()
    run_jobs(services)
    cast = {c["signature"]: c for c in client.get("/api/v1/letters/correspondents").json()["items"]}
    teacher, friend = cast["the old teacher"], cast["an old friend"]
    assert teacher["voice"] in LETTER_VOICES and friend["voice"] in LETTER_VOICES
    assert teacher["voice"] != friend["voice"]
    got = client.get(f"/api/v1/letters/{first['id']}").json()
    assert got["messages"][-1]["voice"] == teacher["voice"]
    assert got["messages"][0]["voice"] is None  # his own letter is never voiced by them

    page = client.get(f"/api/v1/letters/correspondents/{friend['id']}").json()
    assert [x["id"] for x in page["letters_list"]] == [second["id"]]

    changed = client.patch(
        f"/api/v1/letters/correspondents/{teacher['id']}", json={"voice": "bm_george"}
    )
    assert changed.status_code == 200 and changed.json()["voice"] == "bm_george"
    bad = client.patch(
        f"/api/v1/letters/correspondents/{teacher['id']}", json={"voice": "../../etc"}
    )
    assert bad.status_code == 422
    got = client.get(f"/api/v1/letters/{first['id']}").json()
    assert got["messages"][-1]["voice"] == "bm_george"
    assert client.get("/api/v1/letters/correspondents/nope").status_code == 404
