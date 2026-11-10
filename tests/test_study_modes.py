"""Study modes, their tools and prompts, the message classifier, and study rules."""

import asyncio
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from assistant.agent import modes
from assistant.agent.context import ContextPacker
from assistant.agent.loop import agent_runner
from assistant.agent.policies import for_role
from assistant.agent.rules import MAX_RULES, StudyRules
from assistant.agent.tools import Tool, ToolRegistry
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError, OwnerContext
from assistant.workspaces.service import WorkspaceService
from model_fakes import DONE, GatedModel, finished, make_service, make_thread, text

HEADERS = {"X-Assistant-Request": "1"}
SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}
# Every tool name a study role can be offered, as plain stand-ins.
NAMES = [
    "material",
    "write",
    "plan",
    "practice",
    "project",
    "learning_map",
    "learn_step",
    "search_web",
    "ide_files",
    "brand_new_tool",
]


def registry() -> ToolRegistry:
    return ToolRegistry(
        [Tool(n, f"{n} tool", SCHEMA, lambda call, args, n=n: {"ran": n}) for n in NAMES]
    )


def names(mode: str | None, role: str = "study") -> list[str]:
    return [t.name for t in registry().definitions(role, mode=mode)]


def test_each_mode_offers_only_its_own_tools():
    assert names("ask") == ["ide_files", "material", "search_web"]
    assert names("teach") == ["ide_files", "learn_step", "learning_map", "material", "search_web"]
    assert names("chat") == [
        "brand_new_tool",
        "ide_files",
        "material",
        "plan",
        "practice",
        "search_web",
        "write",
    ]


def test_without_a_mode_the_role_keeps_every_tool():
    assert names(None) == sorted(NAMES)


def test_modes_do_not_touch_other_roles():
    assert names("ask", "mentor") == names(None, "mentor")
    assert names("ask", "interviewer") == names(None, "interviewer")


def test_a_call_outside_the_mode_is_refused():
    ctx = OwnerContext("owner-1", "session-1")

    async def run(name: str, mode: str | None) -> dict:
        return await registry().execute(ctx, "w", "c1", name, {}, role="study", mode=mode)

    assert asyncio.run(run("plan", "ask"))["error"]["code"] == "unknown_tool"
    assert asyncio.run(run("project", "chat"))["error"]["code"] == "unknown_tool"
    assert asyncio.run(run("material", "ask"))["ok"] is True
    assert asyncio.run(run("plan", None))["ok"] is True


def test_a_mode_prompt_names_only_what_the_mode_offers():
    ask = for_role("study", {}, "ask")
    teach = for_role("study", {}, "teach")
    chat = for_role("study", {}, "chat")
    ask_text = "\n".join(b.text for b in ask.system_blocks)
    teach_text = "\n".join(b.text for b in teach.system_blocks)
    chat_text = "\n".join(b.text for b in chat.system_blocks)
    assert "Mode: Ask" in ask_text and "Mode: Teach me" in teach_text
    for gone in ("quiz_me", "run_lab", "start_project_task", "propose_memory", "learn_step"):
        assert gone not in ask_text
    assert "learn_step" in teach_text and "propose_memory" not in teach_text
    assert "propose_memory" in chat_text and "start_project_task" not in chat_text
    assert (
        len(ask_text)
        < len(chat_text)
        < len("\n".join(b.text for b in for_role("study", {}).system_blocks)) + 2_000
    )


def test_other_roles_keep_their_prompts():
    for role in ("mentor", "coach", "interviewer"):
        assert for_role(role, {}, "ask").system_blocks == for_role(role, {}).system_blocks


def test_session_talk_is_not_a_topic():
    for message in ["next", "Go on.", "I don't know", "hint", "interview me", "ok next", "yes"]:
        assert modes.is_session_talk(message), message
    for message in ["next, what is a bean?", "explain @Autowired", "what is the next step in TCP"]:
        assert not modes.is_session_talk(message), message


def test_suggestions_hint_and_never_switch():
    assert modes.suggest("interview me on Spring Boot") == {"mode": "interview"}
    assert modes.suggest("Teach me about beans")["mode"] == "teach"
    assert modes.suggest("I'll ask my doubts now")["mode"] == "ask"
    assert modes.suggest("I'll ask my doubts now", current="ask") == {}
    # Drill has no engine yet, so it is not suggested.
    assert modes.suggest("quiz me on beans") == {}
    assert modes.suggest("don't explain up front, wait for my question")["rule"].startswith(
        "Do not explain"
    )
    assert "feedback" in modes.suggest("give me feedback after every answer")["rule"]
    assert modes.suggest("what is a bean?") == {}


async def test_a_turn_runs_in_the_threads_mode(db, clock, owner):
    model = GatedModel([text("one"), DONE], [text("two"), DONE])
    service = make_service(db, clock, model, runner=agent_runner(registry()))
    workspaces = WorkspaceService(db, clock)
    thread = make_thread(db, clock, owner, "workspace-a")
    assert workspaces.get_thread(owner, thread)["mode"] == "chat"
    workspaces.set_thread_mode(owner, thread, "ask")

    first = service.start(owner, thread, "What is a bean?", "r1")
    await finished(service, first["turn_id"])
    workspaces.set_thread_mode(owner, thread, "teach")
    second = service.start(owner, thread, "Teach me beans", "r2")
    await finished(service, second["turn_id"])

    one, two = model.requests
    # The web and editor tools are offered only when this setup has them.
    assert [t.name for t in one.tools] == ["material"]
    assert {t.name for t in two.tools} == {"material", "learning_map", "learn_step"}
    assert "Mode: Ask" in one.system_text("stable")
    assert "Mode: Teach me" in two.system_text("stable")
    with db.read() as conn:
        rows = conn.execute("SELECT mode FROM turns ORDER BY rowid").fetchall()
    assert [r["mode"] for r in rows] == ["ask", "teach"]


async def test_the_turn_response_carries_a_hint(db, clock, owner):
    service = make_service(
        db, clock, GatedModel([text("ok"), DONE]), runner=agent_runner(registry())
    )
    thread = make_thread(db, clock, owner, "workspace-a")
    started = service.start(owner, thread, "interview me please", "r1")
    await finished(service, started["turn_id"])
    assert started["suggest"] == {"mode": "interview"}


def test_modes_are_for_study_threads(db, clock, owner):
    workspaces = WorkspaceService(db, clock)
    workspace = workspaces.create(owner, "Java", "w1")["id"]
    mentor = workspaces.create_thread(owner, workspace, "Me", "mentor", "t1")["id"]
    with pytest.raises(DomainError):
        workspaces.set_thread_mode(owner, mentor, "ask")
    study = workspaces.create_thread(owner, workspace, "Beans", "study", "t2")["id"]
    with pytest.raises(DomainError):
        workspaces.set_thread_mode(owner, study, "nonsense")
    assert workspaces.set_thread_mode(owner, study, "teach")["mode"] == "teach"


# Rules


def test_workspace_rules_apply_until_a_thread_overrides_them(db, clock, owner):
    rules = StudyRules(db, clock)
    thread = make_thread(db, clock, owner, "workspace-a")
    rules.set_workspace_rules(owner, "workspace-a", ["Do not explain up front.", "  "])
    assert rules.effective(owner, "workspace-a", thread) == ["Do not explain up front."]

    own = rules.set_thread_rules(owner, thread, ["Give feedback after every answer."])
    assert own["override"] and [r["text"] for r in own["rules"]] == [
        "Give feedback after every answer."
    ]
    rules.set_workspace_rules(owner, "workspace-a", ["Something new."])
    assert rules.effective(owner, "workspace-a", thread) == ["Give feedback after every answer."]
    assert rules.effective(owner, "workspace-a", None) == ["Something new."]

    back = rules.reset_thread_rules(owner, thread)
    assert not back["override"]
    assert rules.effective(owner, "workspace-a", thread) == ["Something new."]


def test_a_thread_can_override_with_no_rules(db, clock, owner):
    rules = StudyRules(db, clock)
    thread = make_thread(db, clock, owner, "workspace-a")
    rules.set_workspace_rules(owner, "workspace-a", ["Be brief."])
    rules.set_thread_rules(owner, thread, [])
    assert rules.effective(owner, "workspace-a", thread) == []
    assert rules.context_block(owner, "workspace-a", thread) == ""


def test_rules_are_checked_and_private(db, clock, owner, other_owner):
    rules = StudyRules(db, clock)
    with pytest.raises(DomainError):
        rules.set_workspace_rules(owner, "workspace-a", ["x" * 201])
    with pytest.raises(DomainError):
        rules.set_workspace_rules(owner, "workspace-a", [f"rule {i}" for i in range(MAX_RULES + 1)])
    with pytest.raises(DomainError):
        rules.set_workspace_rules(other_owner, "workspace-a", ["mine now"])
    assert rules.set_workspace_rules(owner, "workspace-a", ["A", "a", "B"]) and [
        r["text"] for r in rules.workspace_rules(owner, "workspace-a")
    ] == ["A", "B"]


# What the packer fetches


class Recorder:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def context_chunks(self, ctx, workspace_id, query, **kwargs):
        self.queries.append(query)
        return [{"text": "Beans are objects.", "title": "Spring", "weak": False}]


def packer(db, clock, retrieval=None, continuity=None):
    services = SimpleNamespace(
        workspaces=WorkspaceService(db, clock),
        rules=StudyRules(db, clock),
        retrieval=retrieval,
        continuity=continuity,
    )
    return ContextPacker(services), services


def test_session_talk_fetches_no_material(db, clock, owner):
    recorder = Recorder()
    context, _ = packer(db, clock, recorder)
    thread = make_thread(db, clock, owner, "workspace-a")
    context(owner, "workspace-a", thread, "tutor", "next")
    context(owner, "workspace-a", thread, "tutor", "I don't know")
    assert recorder.queries == []
    _, volatile = context(owner, "workspace-a", thread, "tutor", "What is a bean in Spring?")
    assert recorder.queries and "Beans are objects." in volatile


def test_rules_come_last_and_survive_a_short_message(db, clock, owner):
    context, services = packer(db, clock, Recorder())
    thread = make_thread(db, clock, owner, "workspace-a")
    services.rules.set_workspace_rules(owner, "workspace-a", ["Ask one question at a time."])
    _, volatile = context(owner, "workspace-a", thread, "tutor", "next")
    assert volatile.rstrip().endswith("- Ask one question at a time.")
    _, volatile = context(owner, "workspace-a", thread, "tutor", "What is a bean in Spring?")
    assert volatile.rstrip().endswith("- Ask one question at a time.")
    # Roles without modes get no study rules.
    _, mentor = context(owner, "workspace-a", thread, "mentor", "How am I doing?")
    assert "Ask one question at a time." not in mentor


class Continuity:
    def __init__(self, created: str) -> None:
        self.created = created

    def context_inputs(self, ctx, workspace_id, role):
        return {
            "bookmark": {
                "next_step": "Review the Spring bean lifecycle.",
                "resolved": [],
                "difficulty": None,
                "created_at": self.created,
            },
            "today": date(2026, 11, 10).isoformat(),
            "memory": [],
            "evidence": [],
            "follow_ups": [],
            "profile": {},
        }


def test_the_bookmark_is_a_dated_hint_and_goes_stale(db, clock, owner):
    thread = make_thread(db, clock, owner, "workspace-a")
    fresh, _ = packer(db, clock, continuity=Continuity("2026-11-08T10:00:00+00:00"))
    _, volatile = fresh(owner, "workspace-a", thread, "tutor", "What is a bean in Spring?")
    assert "(2026-11-08)" in volatile and "not an instruction" in volatile
    stale, _ = packer(db, clock, continuity=Continuity("2026-11-02T10:00:00+00:00"))
    _, volatile = stale(owner, "workspace-a", thread, "tutor", "What is a bean in Spring?")
    assert "Review the Spring bean lifecycle." not in volatile


def test_ask_mode_leaves_out_what_invites_a_lesson(db, clock, owner):
    context, _ = packer(db, clock, continuity=Continuity("2026-11-09T10:00:00+00:00"))
    thread = make_thread(db, clock, owner, "workspace-a")
    _, chat = context(owner, "workspace-a", thread, "tutor", "What is a bean in Spring?")
    assert "Review the Spring bean lifecycle." in chat
    WorkspaceService(db, clock).set_thread_mode(owner, thread, "ask")
    _, ask = context(owner, "workspace-a", thread, "tutor", "What is a bean in Spring?")
    assert "Review the Spring bean lifecycle." not in ask


# Through the API


def test_mode_and_rule_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        assert [m["name"] for m in client.get("/api/v1/modes").json()["items"]] == [
            "chat",
            "ask",
            "teach",
        ]
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()["id"]
        thread = client.post(
            f"/api/v1/workspaces/{workspace}/threads",
            json={"title": "Beans", "request_id": "t1"},
            headers=HEADERS,
        ).json()["id"]
        assert client.get(f"/api/v1/threads/{thread}").json()["mode"] == "chat"
        put = client.put(
            f"/api/v1/threads/{thread}/mode",
            json={"mode": "ask", "request_id": "m1"},
            headers=HEADERS,
        )
        assert put.json()["mode"] == "ask"
        bad = client.put(
            f"/api/v1/threads/{thread}/mode",
            json={"mode": "nope", "request_id": "m2"},
            headers=HEADERS,
        )
        assert bad.status_code == 422 or bad.status_code == 400

        client.put(
            f"/api/v1/workspaces/{workspace}/rules",
            json={"rules": ["Do not explain up front."], "request_id": "r1"},
            headers=HEADERS,
        )
        view = client.get(f"/api/v1/threads/{thread}/rules").json()
        assert not view["override"] and view["rules"][0]["text"] == "Do not explain up front."
        client.put(
            f"/api/v1/threads/{thread}/rules",
            json={"rules": ["Be brief."], "request_id": "r2"},
            headers=HEADERS,
        )
        assert client.get(f"/api/v1/threads/{thread}/rules").json()["override"] is True
        reset = client.post(f"/api/v1/threads/{thread}/rules/reset", headers=HEADERS).json()
        assert reset["override"] is False
