"""Tasks the assistant writes itself: a codebase map to write them from, one model call per
task, structural checks only (nothing compiled), a second try with the problems listed, and a
ready draft started like a catalogue task. Reviews of every project task judge the design and
the plumbing by reading; stubs are fine."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.practice import catalog as C
from assistant.practice import maps
from assistant.practice.drafts import card_of, draft_problems, inputs_for
from assistant.practice.service import JUDGING, review_extra
from v3_support import HEADERS, live, run_jobs

PAY = "src/main/java/dev/bazaar/payments/"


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
def models():
    from assistant.agent import jobs as agent_jobs

    agent_jobs.configure({})
    yield agent_jobs
    agent_jobs.configure({})


def _bazaar():
    catalog = C.load(C.DEFAULT_ROOT)
    return catalog.project("bazaar"), catalog.module("bazaar.payments")


def _card(**changes) -> dict:
    """The factory task as a drafted card, under another title."""
    _, module = _bazaar()
    card = card_of(module.tasks[0])
    card["title"] = "Pick a gateway from a registry of beans"
    return {**card, **changes}


NAIVE = """package dev.bazaar.payments;

/** Picks a gateway with a switch, the naive way. */
public class PaymentGatewayFactory {
    public PaymentGateway forMethod(PaymentMethod method) {
        return switch (method) {
            case CARD -> new CardGateway();
            default -> throw new UnsupportedPaymentMethodException(method);
        };
    }
}
"""


def _refactor_card() -> dict:
    return {
        "title": "Swap the switch for a map of beans",
        "kind": "refactor",
        "brief": "The factory names each gateway. Make adding one a new class and nothing else.",
        "minutes": 25,
        "teaches": ["open/closed", "registry"],
        "original_is_answer": False,
        "edits": [
            {
                "op": "replace",
                "path": PAY + "PaymentGatewayFactory.java",
                "step": 1,
                "content": NAIVE,
            },
        ],  # fmt: skip
        "steps": [
            {
                "title": "No more switch",
                "task": "Rewrite PaymentGatewayFactory so it never names a gateway class.",
                "files": [PAY + "PaymentGatewayFactory.java"],
                "hints": [
                    "Who already knows every gateway?",
                    "Spring can hand you all PaymentGateway beans.",
                    "Keep a Map<PaymentMethod, PaymentGateway> built in the constructor.",
                ],
                "checks": ["No gateway class is named", "PaymentService still calls forMethod"],
            }
        ],
        "ask": ["What would you change to add Net Banking now?"],
    }


# The map


def test_the_map_reads_modules_links_flows_and_seams_from_the_code_and_map_json():
    project, module = _bazaar()
    text = maps.render(project, module)
    assert text.startswith("# Bazaar")
    assert "- payments:" in text and "used by checkout" in text
    assert "## Flows" in text and "Checkout:" in text
    assert f"- {PAY}PaymentGatewayFactory.java:" in text  # the focused module's files
    assert "## Seams" in text
    assert len(text) < 12_000
    whole = maps.render(project)
    assert f"{PAY}PaymentGatewayFactory.java" not in whole  # files only for the focus
    assert "Checkout" in maps.plumbing(project, module)


def test_every_module_of_both_projects_has_a_map_entry():
    for project in C.load(C.DEFAULT_ROOT).projects:
        assert project.map.get("about") and project.map.get("flows")
        text = maps.render(project)
        for module in project.modules:
            assert f"- {module.key}:" in text


# Checking a drafted card


def test_a_card_in_the_catalogue_format_passes_and_broken_ones_say_why():
    project, module = _bazaar()
    inputs = inputs_for(project, module)
    assert draft_problems(_card(), inputs) == []
    assert draft_problems(_refactor_card(), inputs) == []

    outside = _card()
    outside["edits"] = [{**outside["edits"][0], "path": "src/main/java/dev/bazaar/cart/Cart.java"}]
    assert any("outside the module" in p for p in draft_problems(outside, inputs))

    no_method = _card()
    no_method["edits"] = [{**no_method["edits"][1], "method": "refund"}]
    assert any("no method" in p for p in draft_problems(no_method, inputs))

    run_it = _card()
    run_it["steps"][0]["checks"] = ["Run the tests and they pass"]
    assert any("judge by reading" in p for p in draft_problems(run_it, inputs))

    same_hints = _card()
    same_hints["steps"][0]["hints"] = ["Look at the list."] * 3
    assert any("three different hints" in p for p in draft_problems(same_hints, inputs))

    no_replace = {**_refactor_card(), "edits": []}
    assert draft_problems(no_replace, inputs)

    missing = _card()
    missing["edits"] = [
        {"op": "cut", "path": PAY + "PaymentService.java", "step": 1, "text": "no such line"}
    ]
    assert any("don't apply" in p for p in draft_problems(missing, inputs))

    escape = _card()
    escape["edits"] = [{"op": "remove", "path": "../etc/passwd", "step": 1}]
    assert any("not a path inside" in p for p in draft_problems(escape, inputs))


# The draft job


def test_a_drafted_task_is_written_checked_kept_and_started_like_any_other(
    app, services, ctx, clock, workspace, models
):
    draft = services.practice.draft(
        ctx, workspace, "bazaar.payments", "payments with a registry of beans", "d1"
    )
    assert draft["state"] == "preparing" and draft["task_id"].startswith("bazaar.payments.mine-")
    assert services.practice.draft(ctx, workspace, "bazaar.payments", "again", "d1") == draft
    model = live(app, clock, ctx, models, _card())
    run_jobs(services)

    ready = services.practice.get_draft(ctx, draft["id"])
    assert ready["state"] == "ready", ready["problem"]
    assert ready["task"]["title"] == "Pick a gateway from a registry of beans"
    assert ready["task"]["written_by"] == "assistant"
    sent = json.dumps([str(m) for m in model.requests[0].messages])
    assert "# Bazaar" in sent and "PaymentGatewayFactory.java" in sent
    assert "An example task in this format" in sent and "payments with a registry" in sent

    found = services.practice.find(ctx, "registry beans gateway")
    assert found[0]["id"] == draft["task_id"]
    signal = services.practice.signal_line(ctx, workspace)
    assert "The task you wrote for him is ready" in signal

    session = services.practice.start(ctx, workspace, draft["task_id"], "s1")
    assert session["written_by"] == "assistant" and not session["stale"]
    folder = Path(session["folder"])
    assert not (folder / PAY / "PaymentGatewayFactory.java").exists()
    assert "Pick a gateway from a registry of beans" in (folder / "TASK.md").read_text()
    block = services.practice.context_block(ctx, session["thread_id"])
    assert "Plumbing: payments uses" in block and JUDGING in block


def test_a_refused_card_is_asked_for_once_more_with_its_problems(
    app, services, ctx, clock, workspace, models
):
    bad = _card()
    bad["edits"] = [{**bad["edits"][0], "path": "src/main/java/dev/bazaar/cart/Cart.java"}]
    draft = services.practice.draft(ctx, workspace, "bazaar.payments", "a registry", "d1")
    model = live(app, clock, ctx, models, bad, _card())
    run_jobs(services)
    assert services.practice.get_draft(ctx, draft["id"])["state"] == "ready"
    second = json.dumps([str(m) for m in model.requests[-1].messages])
    assert "corrected JSON" in second and "outside the module" in second
    assert len(model.requests) == 2


def test_two_refused_cards_leave_the_draft_rejected_and_out_of_the_catalogue(
    app, services, ctx, clock, workspace, models
):
    bad = _card()
    bad["steps"][0]["checks"] = ["Run it and see the payment go through"]
    draft = services.practice.draft(ctx, workspace, "bazaar.payments", "a registry", "d1")
    live(app, clock, ctx, models, bad, bad)
    run_jobs(services)
    row = services.practice.get_draft(ctx, draft["id"])
    assert row["state"] == "rejected" and "judge by reading" in row["problem"]
    assert all(t["id"] != draft["task_id"] for t in services.practice.find(ctx, "registry"))
    with pytest.raises(DomainError):
        services.practice.start(ctx, workspace, draft["task_id"], "s1")


def test_without_a_model_the_draft_says_so(services, ctx, workspace, models):
    draft = services.practice.draft(ctx, workspace, "bazaar.payments", "a registry", "d1")
    run_jobs(services)
    assert services.practice.get_draft(ctx, draft["id"])["state"] == "no_model"


def test_a_dropped_draft_cant_be_started_but_its_session_keeps_working(
    app, services, ctx, clock, workspace, models
):
    draft = services.practice.draft(ctx, workspace, "bazaar.payments", "a registry", "d1")
    live(app, clock, ctx, models, _card())
    run_jobs(services)
    session = services.practice.start(ctx, workspace, draft["task_id"], "s1")
    services.practice.drop_draft(ctx, draft["id"])
    assert services.practice.drafts(ctx) == []
    assert services.practice.get(ctx, session["id"])["scope"] == [PAY]
    services.practice.end(ctx, session["id"])
    with pytest.raises(DomainError):
        services.practice.start(ctx, workspace, draft["task_id"], "s2")


def test_a_draft_with_another_design_reviews_with_the_original_as_context_only(
    app, services, ctx, clock, workspace, models
):
    draft = services.practice.draft(ctx, workspace, "bazaar.payments", "drop the switch", "d1")
    live(app, clock, ctx, models, _refactor_card())
    run_jobs(services)
    ready = services.practice.get_draft(ctx, draft["id"])
    assert ready["state"] == "ready" and ready["original_is_answer"] is False
    session = services.practice.start(ctx, workspace, draft["task_id"], "s1")
    folder = Path(session["folder"])
    assert "switch (method)" in (folder / PAY / "PaymentGatewayFactory.java").read_text()
    workshop = services.workshops.get(ctx, session["workshop"]["id"])
    with app.state.db.read() as conn:
        extra = review_extra(conn, workshop["id"], workshop["steps"][0]["id"])
    assert JUDGING in extra and "context only" in extra and "not the answer" in extra
    block = services.practice.context_block(ctx, session["thread_id"])
    assert "not the answer" in block


def test_catalogue_reviews_get_the_judging_rule_too(app, services, ctx, workspace):
    session = services.practice.start(ctx, workspace, "citypass.rooms.overlap", "s1")
    workshop = services.workshops.get(ctx, session["workshop"]["id"])
    with app.state.db.read() as conn:
        extra = review_extra(conn, workshop["id"], workshop["steps"][0]["id"])
    assert JUDGING in extra and "The original code this step was taken from, private" in extra
    assert "Stubs are fine" in JUDGING


def test_at_most_three_drafts_are_written_at_once(services, ctx, workspace):
    for i in range(3):
        services.practice.draft(ctx, workspace, "bazaar.payments", f"ask {i}", f"d{i}")
    with pytest.raises(DomainError):
        services.practice.draft(ctx, workspace, "bazaar.payments", "one more", "d9")


def test_the_draft_tool_and_tour_carry_the_map(services, ctx, workspace):
    from assistant.agent.tools import ROLE_TOOLS, ToolCall, default_registry

    assert "draft_project_task" in ROLE_TOOLS["study"]
    registry = default_registry(services)
    call = ToolCall(ctx=ctx, workspace_id=workspace, call_id="c1")
    out = registry.get("draft_project_task").handler(
        call, {"module_id": "bazaar.payments", "ask": "an adapter per provider"}
    )
    assert out["state"] == "preparing"
    found = registry.get("find_project_task").handler(call, {"about": "payments"})
    assert found["being_written"][0]["ask"] == "an adapter per provider"
    tour = registry.get("tour_module").handler(call, {"module_id": "bazaar.payments"})
    assert "## Seams" in tour["map"]


def test_the_routes_draft_list_drop_and_show_the_map(app, workspace):
    with TestClient(app) as client:
        made = client.post(
            "/api/v1/practice/drafts",
            json={"workspace_id": workspace, "module_id": "bazaar.payments",
                  "ask": "a registry", "request_id": "r1"},
            headers=HEADERS,
        )  # fmt: skip
        assert made.status_code == 201, made.text
        listed = client.get("/api/v1/practice/drafts", headers=HEADERS).json()["items"]
        assert [d["id"] for d in listed] == [made.json()["id"]]
        one = client.get(f"/api/v1/practice/drafts/{made.json()['id']}", headers=HEADERS)
        assert one.json()["state"] == "preparing"
        dropped = client.post(f"/api/v1/practice/drafts/{made.json()['id']}/drop", headers=HEADERS)
        assert dropped.json()["state"] == "dropped"
        shown = client.get(
            "/api/v1/practice/projects/bazaar/map?module=bazaar.payments", headers=HEADERS
        )
        assert "## Seams" in shown.json()["text"]
        wrong = client.get(
            "/api/v1/practice/projects/citypass/map?module=bazaar.payments", headers=HEADERS
        )
        assert wrong.status_code == 404
