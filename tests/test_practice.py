"""Project tasks: practice codebases written once, copied with a module's code taken out, and
worked through as a workshop in a watched folder. The original is only ever read; each task
records the code it was written for; reviews read only the module's files, with the original
as a private reference; one task is open at a time."""

import asyncio
import hashlib
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.ide import watch
from assistant.practice import catalog as C
from assistant.practice import java
from assistant.practice.prepare import apply_edits, prepare
from v3_support import HEADERS, live, run_jobs

ROOT = C.DEFAULT_ROOT


def _tree_hash(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = path.relative_to(folder).as_posix()
        if not C._ignored(rel):
            digest.update(rel.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


@pytest.fixture
def app(tmp_path, clock):
    return create_app(
        Settings(
            data_dir=tmp_path / "data",
            allowed_hosts=["testserver"],
            practice_dir=tmp_path / "practice",
        ),
        clock=clock,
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


# Taking code out


def test_every_method_in_both_originals_can_be_found_and_blanked():
    sources = [p for p in ROOT.rglob("code/src/**/*.java")]
    assert len(sources) > 150
    total = 0
    for path in sources:
        text = path.read_text()
        for method in java.methods(text):
            total += 1
            out = java.blank(text, method, ["TODO(step 1): write it"], "TODO step 1")
            body = java.find(out, method.name, method.owner, _nth(text, method)).body(out)
            assert "TODO(step 1): write it" in body
            assert ("UnsupportedOperationException" in body) == method.returns_value
            assert out.count("{") - out.count("}") == text.count("{") - text.count("}")
    assert total > 350


def _nth(text: str, method: java.Method) -> int:
    same = [m for m in java.methods(text) if (m.name, m.owner) == (method.name, method.owner)]
    return same.index(method) + 1


def test_braces_and_names_inside_strings_and_comments_dont_count():
    source = """class A {
    // void fake() { }
    String s = "void alsoFake() {";
    int size() { return "}".length(); }
    void run() {
        if (x) { call(); }
    }
}
"""
    names = [m.name for m in java.methods(source)]
    assert names == ["size", "run"]
    assert java.find(source, "size").returns_value and not java.find(source, "run").returns_value


# The catalogue


def test_the_shipped_catalogue_has_45_tasks_that_all_fit_their_code():
    catalog = C.load(ROOT)
    assert [p.id for p in catalog.projects] == ["bazaar", "citypass"]
    assert len(catalog.tasks()) == 45
    assert {t.kind for t in catalog.tasks()} == {"build", "refactor", "extend"}
    assert C.check(catalog) == []
    for task in catalog.tasks():
        module = catalog.module(task.module_id)
        assert all(module.in_scope(f) for s in task.steps for f in s.files), task.id


def test_changing_the_original_flags_the_tasks_written_for_it(tmp_path):
    copy = tmp_path / "practice"
    shutil.copytree(ROOT / "bazaar", copy / "bazaar", ignore=shutil.ignore_patterns("build"))
    C.load.cache_clear()
    path = copy / "bazaar/code/src/main/java/dev/bazaar/cart/Cart.java"
    path.write_text(path.read_text().replace("MAX_LINES = 20", "MAX_LINES = 25"))
    problems = C.check(C.load(copy))
    stale = {p.split(":")[0] for p in problems}
    assert stale == {"bazaar.cart.encapsulate", "bazaar.cart.rules"}
    assert C.stamp(copy) == ["bazaar.cart.encapsulate", "bazaar.cart.rules"]
    assert C.check(C.load(copy)) == []
    C.load.cache_clear()


def test_an_edit_that_no_longer_applies_is_reported(tmp_path):
    copy = tmp_path / "practice"
    shutil.copytree(ROOT / "citypass", copy / "citypass", ignore=shutil.ignore_patterns("build"))
    C.load.cache_clear()
    path = copy / "citypass/code/src/main/java/dev/citypass/rooms/Slot.java"
    path.write_text(path.read_text().replace("overlaps(", "clashesWith("))
    problems = C.check(C.load(copy))
    assert any("citypass.rooms.overlap: no method overlaps" in p for p in problems)
    C.load.cache_clear()


# Making a starter


def test_a_starter_is_a_committed_copy_with_the_task_taken_out(tmp_path):
    catalog = C.load(ROOT)
    project = catalog.project("bazaar")
    before = _tree_hash(project.code)
    task = catalog.task("bazaar.payments.factory")
    folder = prepare(project, catalog.module(task.module_id), task, tmp_path, date(2026, 10, 24))
    assert folder.name == "2026-10-24-bazaar-payments-factory"
    payments = folder / "src/main/java/dev/bazaar/payments"
    assert not (payments / "PaymentGatewayFactory.java").exists()
    service = (payments / "PaymentService.java").read_text()
    assert "TODO(step 2): Refuse a negative amount" in service
    assert 'throw new UnsupportedOperationException("TODO step 2");' in service
    guide = (folder / "TASK.md").read_text()
    assert "Only the **Payments** module" in guide
    assert "`src/main/java/dev/bazaar/payments/PaymentGatewayFactory.java` (create it)" in guide
    assert json.loads((folder / ".practice.json").read_text())["task"] == task.id
    log = subprocess.run(["git", "log", "--oneline"], cwd=folder, capture_output=True, text=True)
    assert "Starter: Pick a payment gateway with a factory" in log.stdout
    assert _tree_hash(project.code) == before  # the original never drifts
    again = prepare(project, catalog.module(task.module_id), task, tmp_path, date(2026, 10, 24))
    assert again.name.endswith("-2")


def test_each_step_keeps_the_original_code_it_asks_for_as_its_reference():
    catalog = C.load(ROOT)
    task = catalog.task("bazaar.pricing.chain")
    starter = apply_edits(catalog.project("bazaar"), task)
    assert set(starter.references) == {1, 2, 3}
    assert (
        "public final void handle(PricingContext context, PriceTally tally)"
        in (starter.references[1])
    )
    assert "LoyaltyStep.java" in starter.references[2]
    refactor = apply_edits(catalog.project("citypass"), catalog.task("citypass.lifts.state"))
    assert refactor.removed == (
        "src/main/java/dev/citypass/lifts/ElevatorState.java",
        "src/main/java/dev/citypass/lifts/IdleState.java",
        "src/main/java/dev/citypass/lifts/MovingState.java",
        "src/main/java/dev/citypass/lifts/DoorsOpenState.java",
    )
    naive = refactor.files["src/main/java/dev/citypass/lifts/Elevator.java"]
    assert "switch (mode)" in naive and "private ElevatorState state" in refactor.references[3]


# Sessions


def test_starting_a_task_makes_the_folder_workshop_and_watched_link(
    services, ctx, workspace, tmp_path
):
    practice = services.practice
    session = practice.start(ctx, workspace, "citypass.rooms.overlap", "s1")
    folder = Path(session["folder"])
    assert folder.parent == tmp_path / "practice" and (folder / "TASK.md").is_file()
    assert session["state"] == "active" and session["scope"] == [
        "src/main/java/dev/citypass/rooms/"
    ]
    workshop = services.workshops.get(ctx, session["workshop"]["id"])
    assert workshop["state"] == "active" and len(workshop["steps"]) == 2
    first = workshop["steps"][0]
    assert first["hints_total"] == 3 and first["has_reference"] and first["reference"] is None
    assert first["files"] == [{"path": "src/main/java/dev/citypass/rooms/Slot.java", "purpose": ""}]
    link = services.ide.get(ctx, session["link_id"])
    assert link["mode"] == "watch" and link["root_path"] == str(folder.resolve())
    assert link["thread_id"] == session["thread_id"]
    # The same request returns the same session; another task waits until this one is done.
    assert practice.start(ctx, workspace, "citypass.rooms.overlap", "s1")["id"] == session["id"]
    with pytest.raises(DomainError) as refused:
        practice.start(ctx, workspace, "bazaar.cache.lru", "s2")
    assert refused.value.code == "conflict"
    ended = practice.end(ctx, session["id"])
    assert (
        ended["state"] == "ended" and services.ide.get(ctx, session["link_id"])["state"] == "ended"
    )
    assert folder.is_dir()  # his work stays
    assert practice.start(ctx, workspace, "bazaar.cache.lru", "s2")["state"] == "active"


def test_a_task_done_recently_ranks_below_others_that_fit(services, ctx, workspace):
    practice = services.practice
    first = practice.find(ctx, "strategy pattern")
    assert first and all(not t["done_recently"] for t in first)
    session = practice.start(ctx, workspace, first[0]["id"], "s1")
    practice.end(ctx, session["id"])
    again = practice.find(ctx, "strategy pattern", limit=50)
    assert again[-1]["id"] == first[0]["id"] and again[-1]["done_recently"]
    assert practice.find(ctx, "quantum entanglement") == []


def test_the_tutor_chat_sees_the_scope_step_and_changes_outside_it(services, ctx, workspace):
    session = services.practice.start(ctx, workspace, "bazaar.cart.rules", "s1")
    block = services.practice.context_block(ctx, session["thread_id"])
    assert "## Project task" in block and "Scope: only src/main/java/dev/bazaar/cart/" in block
    assert "Now on step 1 of 2: Add and change" in block
    assert "outside the scope" not in block
    folder = Path(session["folder"])
    other = folder / "src/main/java/dev/bazaar/pricing/LoyaltyStep.java"
    other.write_text(other.read_text() + "\n// tweak\n")
    block = services.practice.context_block(ctx, session["thread_id"])
    assert (
        "He changed files outside the scope: src/main/java/dev/bazaar/pricing/LoyaltyStep.java"
        in (block)
    )
    assert services.practice.context_block(ctx, "some-other-thread") == ""


def test_a_step_check_reviews_only_its_files_with_the_original_as_a_private_reference(
    app, services, ctx, clock, workspace, models
):
    session = services.practice.start(ctx, workspace, "citypass.rooms.overlap", "s1")
    folder = Path(session["folder"])
    slot = folder / "src/main/java/dev/citypass/rooms/Slot.java"
    mine = "        return start.isBefore(other.end) && other.start.isBefore(end);"
    text = slot.read_text()
    start = text.index("        // TODO(step 1)")
    end = text.index("    }", start)
    slot.write_text(text[:start] + mine + "\n" + text[end:])
    watch.scan(services.ide, ctx, session["link_id"], folder, [])
    model = live(
        app, clock, ctx, models,
        {"summary": "Right.", "checks": [
            {"index": 0, "result": "met", "quote": "start.isBefore(other.end)", "message": "Yes."},
            {"index": 1, "result": "met", "quote": "other.start.isBefore(end)", "message": "Yes."},
        ]},
    )  # fmt: skip
    asyncio.run(services.ide_actions.check(ctx, session["link_id"], "c1"))
    run_jobs(services)
    sent = json.dumps([str(m) for m in model.requests[-1].messages])
    assert "Review only files under: src/main/java/dev/citypass/rooms/" in sent
    assert "The original code this step was taken from, private" in sent
    assert "RoomCalendar.java" not in sent.split("private")[0]  # only the step's file
    workshop = services.workshops.get(ctx, session["workshop"]["id"])
    assert workshop["steps"][0]["state"] == "done"
    assert workshop["steps"][0]["reference"].startswith(
        "src/main/java/dev/citypass/rooms/Slot.java"
    )


def test_a_finished_workshop_finishes_the_session_and_its_questions_come_up(
    services, ctx, workspace
):
    session = services.practice.start(ctx, workspace, "citypass.alerts.retry", "s1")
    workshop = services.workshops.get(ctx, session["workshop"]["id"])
    with services.practice.db.write() as conn:
        conn.execute("UPDATE workshops SET state = 'finished' WHERE id = ?", (workshop["id"],))
        conn.execute(
            "UPDATE workshop_steps SET state = 'done' WHERE workshop_id = ?", (workshop["id"],)
        )
    assert services.practice.get(ctx, session["id"])["state"] == "finished"
    assert services.ide.get(ctx, session["link_id"])["state"] == "ended"
    block = services.practice.context_block(ctx, session["thread_id"])
    assert "He has finished. Ask, one at a time: Why does jitter matter" in block
    assert "Left out on purpose" in block


def test_study_chats_hear_of_a_fitting_task_once_and_of_an_open_one(services, ctx, workspace):
    practice = services.practice
    assert practice.signal_line(ctx, workspace) == ""
    with practice.db.write() as conn:
        conn.execute(
            "INSERT INTO misconceptions (id, owner_id, workspace_id, statement, topic, state,"
            " origin, created_at, updated_at) VALUES ('m1', ?, ?, ?, 'design patterns', 'open',"
            " 'owner', '2026-10-22', '2026-10-22')",
            (ctx.owner_id, workspace, "Thinks the decorator pattern needs inheritance"),
        )
    line = practice.signal_line(ctx, workspace)
    assert "A hands-on task fits" in line and "decorator" in line.lower()
    session = practice.start(ctx, workspace, "bazaar.pricing.decorator", "s1")
    assert "He has a project task open: Cap discounts with a decorator" in (
        practice.signal_line(ctx, workspace)
    )
    practice.end(ctx, session["id"])
    assert practice.signal_line(ctx, workspace) != "" and "decorator" not in (
        practice.signal_line(ctx, workspace).split("fits")[1].split("(")[0].lower()
    )


# Tools and routes


def test_the_chat_tools_find_start_and_tour(services, ctx, workspace):
    from assistant.agent.tools import GROUPS, ToolCall, allowed, default_registry

    names = ("find_project_task", "start_project_task", "tour_module", "save_practice_wish")
    assert all(allowed("study", name) for name in names)
    assert {"find_project_task", "start_project_task"} <= set(GROUPS["project"][1])
    assert not allowed("mentor", "start_project_task")
    registry = default_registry(services)

    def call(name, arguments, call_id="x"):
        tool = registry.get(name)
        result = tool.handler(ToolCall(ctx=ctx, workspace_id=workspace, call_id=call_id), arguments)
        return result

    found = call("find_project_task", {"about": "rate limiter token bucket"})
    assert found["tasks"][0]["id"] == "bazaar.gateway.token-bucket" and found["open_task"] is None
    started = call("start_project_task", {"task_id": "bazaar.gateway.token-bucket"}, "c1")
    assert started["scope"] == ["src/main/java/dev/bazaar/gateway/"]
    assert (
        call("find_project_task", {})["open_task"]["title"] == "Write a token bucket rate limiter"
    )
    tour = call("tour_module", {"module_id": "citypass.split"})
    assert tour["first_file"]["path"].endswith("Expense.java") and len(tour["tasks"]) == 3
    wish = call(
        "save_practice_wish", {"text": "Saga pattern", "closest_task_id": "bazaar.checkout.facade"}
    )
    assert services.practice.wishes(ctx)[0]["id"] == wish["wish_id"]


def test_the_routes_read_the_catalogue_and_never_leave_the_original(client, workspace):
    projects = client.get("/api/v1/practice/projects", headers=HEADERS).json()["items"]
    assert [(p["id"], p["tasks"]) for p in projects] == [("bazaar", 27), ("citypass", 18)]
    module = client.get("/api/v1/practice/modules/bazaar.payments", headers=HEADERS).json()
    assert [t["id"] for t in module["tasks"]][0] == "bazaar.payments.factory"
    path = "src/main/java/dev/bazaar/payments/PaymentService.java"
    original = client.get(
        "/api/v1/practice/projects/bazaar/file", params={"path": path}, headers=HEADERS
    ).json()
    assert "gateways.forMethod(method)" in original["text"]
    escape = client.get(
        "/api/v1/practice/projects/bazaar/file", params={"path": "../project.json"},
        headers=HEADERS,
    )  # fmt: skip
    assert escape.status_code == 422
    made = client.post(
        "/api/v1/practice/sessions",
        json={"workspace_id": workspace, "task_id": "citypass.split.percent", "request_id": "r1"},
        headers=HEADERS,
    )
    assert made.status_code == 201, made.text
    listed = client.get("/api/v1/practice/sessions", headers=HEADERS).json()
    assert listed["active"]["id"] == made.json()["id"]
    ended = client.post(f"/api/v1/practice/sessions/{made.json()['id']}/end", headers=HEADERS)
    assert ended.json()["state"] == "ended"
    wish = client.post("/api/v1/practice/wishes", json={"text": "CQRS"}, headers=HEADERS).json()
    done = client.put(
        f"/api/v1/practice/wishes/{wish['id']}", json={"state": "done"}, headers=HEADERS
    )
    assert done.json()["state"] == "done"
