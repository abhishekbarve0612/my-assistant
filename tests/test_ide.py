"""The IDE link: an editor pairs with a one-time code, links one folder to a practice session,
and the tutor or interviewer reads it (never writes it). Checks go through the reviews that
already exist and come back as notes on his lines; stuck signals become an offer, not an
interruption; nothing is kept from paths that must never leave the folder."""

import json

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.ide import files as F
from assistant.ide import watch
from v3_support import HEADERS, live, run_jobs

SPOT = """package model;

public class ParkingSpot {
    private final SpotSize size;
    private Vehicle vehicle;

    public boolean canFit(Vehicle v) {
        return v.getSize() == size;
    }
}
"""


@pytest.fixture
def app(tmp_path, clock):
    return create_app(
        Settings(data_dir=tmp_path / "data", allowed_hosts=["testserver"]), clock=clock
    )


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "LLD", "w1")["id"]


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def models():
    from assistant.agent import jobs as agent_jobs

    agent_jobs.configure({})
    yield agent_jobs
    agent_jobs.configure({})


def paired(client, name="Cursor") -> dict:
    code = client.post("/api/v1/ide/devices", json={"name": name}, headers=HEADERS).json()
    key = client.post(
        "/api/v1/ide/pair", json={"code": code["code"], "editor": "cursor"}, headers=HEADERS
    ).json()
    return {**HEADERS, "Authorization": f"Bearer {key['token']}"}


def workshop(services, ctx, workspace, files=None) -> dict:
    steps = [
        {
            "title": "Spots",
            "task": "A spot knows its size and whether a vehicle fits.",
            "checks": ["The spot keeps its size", "canFit lets a smaller vehicle in"],
            "files": files if files is not None else [{"path": "model/ParkingSpot.java"}],
        },
        {"title": "Lot", "task": "A lot of floors.", "checks": ["Has floors"]},
    ]
    return services.workshops.create(ctx, workspace, "ws1", title="Parking lot", steps=steps)


def link(client, key, kind, target, **extra) -> dict:
    body = {"target_kind": kind, "target_id": target, "label": "parking-lot", "request_id": "l1"}
    response = client.post("/api/v1/ide/links", json={**body, **extra}, headers=key)
    assert response.status_code == 201, response.text
    return response.json()


def sync(client, key, link_id, **body):
    response = client.post(f"/api/v1/ide/links/{link_id}/sync", json=body, headers=key)
    assert response.status_code == 200, response.text
    return response.json()


# Pairing


def test_pairing_trades_a_one_time_code_for_a_key_and_unpairing_stops_it(client, clock):
    code = client.post("/api/v1/ide/devices", json={"name": "Cursor"}, headers=HEADERS).json()
    assert len(code["code"]) == 9 and "token" not in code
    body = {"code": code["code"].lower().replace("-", ""), "editor": "cursor"}
    key = client.post("/api/v1/ide/pair", json=body, headers=HEADERS).json()["token"]
    # The code works once.
    again = client.post("/api/v1/ide/pair", json=body, headers=HEADERS)
    assert again.status_code == 401
    bearer = {**HEADERS, "Authorization": f"Bearer {key}"}
    assert client.get("/api/v1/ide/targets", headers=bearer).status_code == 200
    (device,) = client.get("/api/v1/ide/devices", headers=HEADERS).json()
    assert device["editor"] == "cursor" and "token" not in device
    client.delete(f"/api/v1/ide/devices/{device['id']}", headers=HEADERS)
    refused = client.get("/api/v1/ide/targets", headers=bearer)
    assert refused.status_code == 401 and "unpaired" in refused.json()["message"]


def test_an_expired_code_is_refused(client, clock):
    code = client.post("/api/v1/ide/devices", json={}, headers=HEADERS).json()["code"]
    clock.advance(minutes=11)
    response = client.post("/api/v1/ide/pair", json={"code": code}, headers=HEADERS)
    assert response.status_code == 401


def test_an_editor_reaches_only_its_own_links(client, services, ctx, workspace):
    first, second = paired(client, "VS Code"), paired(client, "Cursor")
    made = workshop(services, ctx, workspace)
    linked = link(client, first, "workshop", made["id"])
    assert client.get(f"/api/v1/ide/links/{linked['id']}/state", headers=second).status_code == 404
    assert client.get(f"/api/v1/ide/links/{linked['id']}/state", headers=first).status_code == 200
    # The web app (the signed-in owner) reaches every link.
    assert client.get(f"/api/v1/ide/links/{linked['id']}", headers=HEADERS).status_code == 200


# Linking


def test_a_workshop_link_gets_its_own_tutor_chat_and_relinking_picks_it_up(
    client, services, ctx, workspace
):
    key = paired(client)
    made = workshop(services, ctx, workspace)
    first = link(client, key, "workshop", made["id"])
    assert first["state"] == "linked" and first["thread_id"] and first["view"] == "shared"
    with services.ide.db.read() as conn:
        role = conn.execute(
            "SELECT role FROM threads WHERE id = ?", (first["thread_id"],)
        ).fetchone()["role"]
    assert role == "tutor"
    again = client.post(
        "/api/v1/ide/links",
        json={"target_kind": "workshop", "target_id": made["id"], "label": "x", "request_id": "l2"},
        headers=key,
    ).json()
    assert again["id"] == first["id"]
    targets = client.get("/api/v1/ide/targets", headers=key).json()
    assert {"kind": "workshop", "id": made["id"]}.items() <= targets[0].items()


def test_the_personal_mentor_chat_and_missing_targets_cannot_be_linked(
    client, services, ctx, workspace
):
    key = paired(client)
    mentor = services.workspaces.create_thread(ctx, workspace, "Me?", "mentor", "t1")["id"]
    body = {"target_kind": "thread", "target_id": mentor, "label": "x", "request_id": "m"}
    assert client.post("/api/v1/ide/links", json=body, headers=key).status_code == 422
    missing = {"target_kind": "workshop", "target_id": "nope", "label": "x", "request_id": "n"}
    assert client.post("/api/v1/ide/links", json=missing, headers=key).status_code == 404


# What is kept


def test_only_safe_text_inside_the_folder_is_kept_and_unchanged_files_cost_nothing(
    client, services, ctx, workspace
):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    sent = sync(
        client, key, linked["id"],
        files=[
            {"path": "model/ParkingSpot.java", "text": SPOT},
            {"path": ".env", "text": "SECRET=1"},
            {"path": "config/.env.local", "text": "SECRET=1"},
            {"path": "node_modules/x/index.js", "text": "x"},
            {"path": "../outside.txt", "text": "x"},
            {"path": "/etc/passwd", "text": "x"},
            {"path": "keys/server.pem", "text": "x"},
            {"path": "big.txt", "text": "x" * (F.MAX_FILE_BYTES + 1)},
        ],
        problems=[
            {"path": "model/ParkingSpot.java", "line": 4, "severity": "error",
             "message": "SpotSize cannot be resolved to a type"},
            {"path": ".env", "line": 1, "severity": "error", "message": "secret"},
        ],
    )  # fmt: skip
    assert sent["stored"] == ["model/ParkingSpot.java"]
    reasons = {s["path"]: s["reason"] for s in sent["skipped"]}
    assert reasons[".env"] == reasons["config/.env.local"] == "excluded"
    assert reasons["node_modules/x/index.js"] == reasons["keys/server.pem"] == "excluded"
    assert reasons["big.txt"] == "too_large" and "outside" in reasons.values()
    again = sync(
        client, key, linked["id"], files=[{"path": "model/ParkingSpot.java", "text": SPOT}]
    )
    assert again["stored"] == []
    shown = client.get(f"/api/v1/ide/links/{linked['id']}", headers=key).json()
    assert shown["files"] == 1
    assert [p["path"] for p in shown["problems"]] == ["model/ParkingSpot.java"]


def test_a_paused_link_keeps_nothing_and_old_versions_are_trimmed(client, services, ctx, workspace):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    for n in range(25):
        sync(
            client,
            key,
            linked["id"],
            files=[{"path": "A.java", "text": f"class A {{ int v = {n}; }}"}],
        )
    with services.ide.db.read() as conn:
        revisions = [r[0] for r in conn.execute(
            "SELECT revision FROM ide_files WHERE link_id = ? ORDER BY revision", (linked["id"],)
        )]  # fmt: skip
    assert revisions[0] == 1 and len(revisions) == 21  # the baseline and the latest twenty
    client.post(f"/api/v1/ide/links/{linked['id']}/pause", headers=key)
    paused = sync(client, key, linked["id"], files=[{"path": "B.java", "text": "class B {}"}])
    assert paused == {"state": "paused", "stored": [], "skipped": []}


def test_diffs_show_changes_since_linking_and_since_the_last_check(
    client, services, ctx, workspace
):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace, files=[])["id"])
    sync(client, key, linked["id"], files=[{"path": "A.java", "text": "class A {}\n"}])
    sync(client, key, linked["id"], files=[{"path": "B.java", "text": "class B {}\n"}])
    sync(client, key, linked["id"], files=[{"path": "A.java", "text": "class A { int x; }\n"}])
    with services.ide.db.read() as conn:
        since_link = services.ide.diff(conn, linked["id"], "link", None)
    assert "-class A {}" in since_link and "+class A { int x; }" in since_link
    assert "+class B {}" in since_link  # made after linking, so all of it is new


# Reading it back


def test_a_linked_thread_sees_its_folder_and_an_unlinked_one_does_not(
    client, services, ctx, workspace
):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    sync(
        client, key, linked["id"],
        files=[{"path": "model/ParkingSpot.java", "text": SPOT}],
        tree=["model/ParkingSpot.java", "model/Vehicle.java"],
        active={"path": "model/ParkingSpot.java", "line": 8},
        problems=[{"path": "model/ParkingSpot.java", "line": 4, "severity": "error",
                   "message": "SpotSize cannot be resolved"}],
    )  # fmt: skip
    block = services.ide.context_block(ctx, linked["thread_id"])
    assert "model/ParkingSpot.java, model/Vehicle.java" in block
    assert "done model/ParkingSpot.java" in block
    assert "error model/ParkingSpot.java:4 SpotSize cannot be resolved" in block
    assert "8 |         return v.getSize() == size;" in block
    assert "never change it" in block
    other = services.workspaces.create_thread(ctx, workspace, "Other", "tutor", "t9")["id"]
    assert services.ide.context_block(ctx, other) == ""
    assert services.ide.linked(ctx, linked["thread_id"]) and not services.ide.linked(ctx, other)


def test_the_read_tools_read_only_a_linked_folder(client, services, ctx, workspace):
    import asyncio

    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    sync(client, key, linked["id"], files=[{"path": "model/ParkingSpot.java", "text": SPOT}])
    registry = services.conversations.runner.registry

    def call(name, arguments, thread):
        return asyncio.run(
            registry.execute(ctx, workspace, "c1", name, arguments, thread_id=thread, role="tutor")
        )

    read = call(
        "ide_read_file",
        {"path": "model/ParkingSpot.java", "start_line": 7, "end_line": 9},
        linked["thread_id"],
    )
    assert read["ok"] and read["result"]["text"].startswith("7 |     public boolean canFit")
    other = services.workspaces.create_thread(ctx, workspace, "Other", "tutor", "t9")["id"]
    refused = call("ide_files", {}, other)
    assert refused["ok"] is False and refused["error"]["code"] == "not_found"
    escape = call("ide_read_file", {"path": "../secrets.txt"}, linked["thread_id"])
    assert escape["ok"] is False
    # No tool can write: every IDE tool is read-only.
    assert all(registry.read_only(name) for name in ("ide_files", "ide_read_file", "ide_diff"))


# Checks


def test_checking_a_step_submits_its_files_and_the_review_lands_on_his_lines(
    app, client, services, ctx, clock, workspace, models
):
    live(
        app, clock, ctx, models,
        {"summary": "Close.", "checks": [
            {"index": 0, "result": "met", "quote": "private final SpotSize size;",
             "message": "The spot keeps its size."},
            {"index": 1, "result": "partly", "quote": "return v.getSize() == size;",
             "message": "A bike should fit a large spot too."},
        ]},
    )  # fmt: skip
    key = paired(client)
    made = workshop(services, ctx, workspace)
    linked = link(client, key, "workshop", made["id"])
    sync(client, key, linked["id"], files=[
        {"path": "model/ParkingSpot.java", "text": SPOT},
        {"path": "notes.md", "text": "not part of the step"},
    ])  # fmt: skip
    state = client.get(f"/api/v1/ide/links/{linked['id']}/state", headers=key).json()
    assert state["step"]["files"] == [
        {"path": "model/ParkingSpot.java", "purpose": "", "exists": True}
    ]
    checked = client.post(
        f"/api/v1/ide/links/{linked['id']}/checks", json={"request_id": "c1"}, headers=key
    )
    assert checked.status_code == 201, checked.text
    submission = services.workshops.get(ctx, made["id"])["steps"][0]["submissions"][0]
    assert submission["kind"] == "file" and submission["filename"] == "model/ParkingSpot.java"
    assert submission["content"].startswith("=== model/ParkingSpot.java ===\npackage model;")
    assert "not part of the step" not in submission["content"]
    run_jobs(services)
    state = client.get(f"/api/v1/ide/links/{linked['id']}/state", headers=key).json()
    assert state["check"]["state"] == "reviewed" and state["check"]["met"] == 1
    met, partly = state["notes"]
    assert (met["path"], met["line"], met["result"]) == ("model/ParkingSpot.java", 4, "met")
    assert (partly["line"], partly["end_line"], partly["result"]) == (8, 8, "partly")
    assert partly["message"] == "A bike should fit a large spot too."


def test_checking_one_class_sends_only_that_class(client, services, ctx, workspace, models):
    two = SPOT + "\nclass Floor {\n    int number;\n}\n"
    key = paired(client)
    made = workshop(services, ctx, workspace, files=[])
    linked = link(client, key, "workshop", made["id"])
    sync(client, key, linked["id"], files=[{"path": "model/ParkingSpot.java", "text": two}])
    response = client.post(
        f"/api/v1/ide/links/{linked['id']}/checks",
        json={
            "scope": "class",
            "path": "model/ParkingSpot.java",
            "symbol": "Floor",
            "request_id": "c",
        },
        headers=key,
    )
    assert response.status_code == 201, response.text
    content = services.workshops.get(ctx, made["id"])["steps"][0]["submissions"][0]["content"]
    assert content == "=== model/ParkingSpot.java ===\nclass Floor {\n    int number;\n}"


def test_an_interview_kept_until_the_end_sees_the_code_only_when_he_is_done(
    client, services, ctx, workspace
):
    services.question_bank.add(
        ctx,
        text="Return the indices of two numbers adding to a target.",
        kind="dsa",
        topic="arrays",
        request_id="q1",
    )
    session = services.interviews.start(ctx, workspace, kind="dsa", request_id="i1")
    key = paired(client)
    linked = link(client, key, "interview", session["id"])
    assert linked["view"] == "at_end" and not linked["revealed"]
    sync(client, key, linked["id"], files=[{"path": "Solution.java", "text": "class Solution {}"}])
    client.post(
        f"/api/v1/ide/links/{linked['id']}/activity",
        json={
            "pastes": [
                {"path": "Solution.java", "lines": 40},
                {"path": "Solution.java", "lines": 2},
            ]
        },
        headers=key,
    )
    block = services.ide.context_block(ctx, session["thread_id"])
    assert "can't see it until they say they're done" in block and "class Solution" not in block
    assert "40 lines into Solution.java" in block and "2 lines" not in block
    assert not services.ide.linked(ctx, session["thread_id"])
    done = client.post(
        f"/api/v1/ide/links/{linked['id']}/checks", json={"request_id": "d1"}, headers=key
    )
    assert done.status_code == 201, done.text
    assert services.ide.linked(ctx, session["thread_id"])
    messages = services.conversations.messages(ctx, session["thread_id"])["items"]
    first = next(m for m in messages if m["role"] == "user")
    assert first["text"].startswith("I'm done. Here's my code from my editor:")
    assert "class Solution {}" in first["text"]


# Stuck signals and nudges


def test_stuck_signals_become_a_capped_offer_that_backs_off_when_ignored(
    client, services, ctx, clock, workspace
):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    url = f"/api/v1/ide/links/{linked['id']}"

    def report(*signals):
        return client.post(f"{url}/activity", json={"signals": list(signals)}, headers=key).json()

    assert report()["offer"] is None  # making progress: nothing
    offer = report("idle")["offer"]
    assert offer["signal"] == "idle"
    assert report("churn")["offer"]["id"] == offer["id"]  # one open offer at a time
    client.post(f"{url}/offers/{offer['id']}", json={"take": False}, headers=key)
    clock.advance(minutes=4)
    assert report("idle")["offer"] is None  # at least ten minutes between offers
    clock.advance(minutes=7)
    second = report("same_error")["offer"]
    client.post(f"{url}/offers/{second['id']}", json={"take": False}, headers=key)
    clock.advance(minutes=11)
    assert report("idle")["offer"] is None  # two ignored in a row: wait longer
    clock.advance(minutes=20)
    assert report("idle")["offer"] is not None


def test_a_taken_offer_writes_a_nudge_without_code(
    app, client, services, ctx, clock, workspace, models
):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    url = f"/api/v1/ide/links/{linked['id']}"
    sync(client, key, linked["id"], files=[{"path": "model/ParkingSpot.java", "text": SPOT}],
         active={"path": "model/ParkingSpot.java", "line": 8})  # fmt: skip
    # Without a live model: a plain question for the signal.
    offer = client.post(f"{url}/activity", json={"signals": ["churn"]}, headers=key).json()["offer"]
    client.post(f"{url}/offers/{offer['id']}", json={"take": True}, headers=key)
    run_jobs(services)
    nudge = client.get(f"{url}/state", headers=key).json()["nudge"]
    assert nudge["wording"] == "template" and nudge["question"].endswith("how to write it?")
    # A model nudge with code in it is refused, and the plain question stands.
    model = live(
        app, clock, ctx, models, {"question": "Try ```return v.fits(size);```?", "rung": "pointer"}
    )
    client.post(f"{url}/nudges", headers=key)
    run_jobs(services)
    assert client.get(f"{url}/state", headers=key).json()["nudge"]["wording"] == "template"
    assert "He is in model/ParkingSpot.java" in model.requests[0].messages[0].content[0]["text"]
    live(
        app,
        clock,
        ctx,
        models,
        {"question": "What does a spot need to know about a vehicle to decide?", "rung": "nudge"},
    )
    client.post(f"{url}/nudges", headers=key)
    run_jobs(services)
    nudge = client.get(f"{url}/state", headers=key).json()["nudge"]
    assert nudge["wording"] == "model" and nudge["question"].startswith("What does a spot")
    assert "Last nudge you gave in the editor (nudge)" in services.ide.context_block(
        ctx, linked["thread_id"]
    )


def test_no_offers_in_an_interview_or_with_nudges_off(client, services, ctx, workspace):
    key = paired(client)
    services.question_bank.add(
        ctx, text="Design a parking lot.", kind="lld", topic="design", request_id="q1"
    )
    session = services.interviews.start(ctx, workspace, kind="lld", request_id="i1")
    linked = link(client, key, "interview", session["id"])
    assert linked["view"] == "shared" and linked["revealed"]  # LLD: watched as you go
    url = f"/api/v1/ide/links/{linked['id']}/activity"
    assert client.post(url, json={"signals": ["idle"]}, headers=key).json()["offer"] is None
    client.put("/api/v1/ide/settings", json={"nudges": False}, headers=HEADERS)
    other = link(client, key, "workshop", workshop(services, ctx, workspace)["id"], request_id="l2")
    url = f"/api/v1/ide/links/{other['id']}/activity"
    assert client.post(url, json={"signals": ["idle"]}, headers=key).json()["offer"] is None


def test_settings_are_bounded(client):
    assert (
        client.put("/api/v1/ide/settings", json={"stuck_minutes": 1}, headers=HEADERS).status_code
        == 422
    )
    saved = client.put(
        "/api/v1/ide/settings", json={"hourly_cap": 2, "excludes": ["*.csv"]}, headers=HEADERS
    ).json()
    assert saved["hourly_cap"] == 2 and saved["excludes"] == ["*.csv"] and saved["nudges"]


# Watched folders and retention


def test_a_watched_folder_sends_saved_files_and_never_follows_links_out(
    tmp_path, client, services, ctx, workspace
):
    root = tmp_path / "practice"
    (root / "model").mkdir(parents=True)
    (root / "node_modules").mkdir()
    (root / "model" / "ParkingSpot.java").write_text(SPOT)
    (root / "node_modules" / "x.js").write_text("x")
    (root / ".env").write_text("SECRET=1")
    (tmp_path / "secret.txt").write_text("outside")
    (root / "escape.txt").symlink_to(tmp_path / "secret.txt")
    made = workshop(services, ctx, workspace)
    body = {"target_kind": "workshop", "target_id": made["id"], "label": "practice",
            "root_path": str(root), "request_id": "watch1"}  # fmt: skip
    response = client.post("/api/v1/ide/watch", json=body, headers=HEADERS)
    assert response.status_code == 201, response.text
    linked = response.json()
    assert linked["mode"] == "watch"
    owner = services.identity.local_context()
    first = watch.scan(services.ide, owner, linked["id"], root, [])
    assert first["stored"] == ["model/ParkingSpot.java"]
    assert watch.scan(services.ide, owner, linked["id"], root, []) == {"stored": [], "skipped": []}
    (root / "model" / "ParkingSpot.java").unlink()
    watch.scan(services.ide, owner, linked["id"], root, [])
    with services.ide.db.read() as conn:
        assert services.ide.tree(conn, linked["id"]) == []
    home = client.post(
        "/api/v1/ide/watch", json={**body, "root_path": "relative/path"}, headers=HEADERS
    )
    assert home.status_code == 422


def test_file_text_is_dropped_after_the_keep_days(client, services, ctx, clock, workspace):
    key = paired(client)
    linked = link(client, key, "workshop", workshop(services, ctx, workspace)["id"])
    sync(client, key, linked["id"], files=[{"path": "A.java", "text": "class A {}"}])
    client.post(f"/api/v1/ide/links/{linked['id']}/end", headers=key)
    assert services.ide.forget_old() == 0
    clock.advance(days=31)
    assert services.ide.forget_old() == 1


# Small helpers


def test_quotes_are_found_on_their_lines_and_classes_by_name():
    assert F.locate(SPOT, "return v.getSize() == size;") == (8, 8)
    assert F.locate(SPOT, "private final SpotSize size; private Vehicle vehicle;") == (4, 5)
    assert F.locate(SPOT, "AtomicInteger") is None
    assert F.symbol_range(SPOT, "ParkingSpot") == (3, 10)
    assert F.symbol_range(SPOT, "canFit") == (7, 9)
    assert F.symbol_range("class A:\n    def go(self):\n        pass\nx = 1\n", "go") == (2, 3)


def test_paths_must_stay_inside_the_folder():
    assert F.clean_path("./model\\Vehicle.java") == "model/Vehicle.java"
    for bad in ("../x", "/etc/passwd", "~/x", "C:/x", "a/../../b", ""):
        with pytest.raises(DomainError):
            F.clean_path(bad)
    assert F.excluded("src/.env.production") and F.excluded("target/classes/A.class")
    assert not F.excluded("src/main/java/Env.java")
    assert json.loads(json.dumps(F.NEVER))  # a plain list of patterns
