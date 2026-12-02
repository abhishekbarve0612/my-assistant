import io
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.annotations import Link

from assistant.app import create_app
from assistant.config import Settings
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.sources.models import SourceInput
from assistant.study_coach import jobs, service
from assistant.study_coach.delivery import StudyCoachDeliveries
from assistant.study_coach.dsa import practice_candidates
from assistant.study_coach.email import StudyEmailService
from assistant.study_coach.practice_lists import parse_practice_list, practices_from_link
from test_study_coach_delivery import MemoryKeys
from test_study_coach_teaching import lesson, teacher_problems


@pytest.fixture
def dsa_track(db, clock, owner, monkeypatch):
    keys = MemoryKeys()
    monkeypatch.setattr(service, "SystemKeyStore", lambda: keys)
    queue = JobService(db, clock)
    coach = service.StudyCoachService(db, clock, jobs=queue)
    vault = coach.setup(owner)
    coach.confirm_recovery(owner, vault["recovery_key"])
    track = coach.create_track(
        owner,
        {
            "title": "DSA interview preparation",
            "goal": "Be ready for coding interviews, starting with arrays and hash maps",
            "target_date": "2026-12-01",
            "weekly_minutes": 60,
            "study_preferences": "Practice hashing before moving on to trees.",
        },
        "dsa-direction",
    )
    coach.settings(
        owner,
        {
            "enabled": True,
            "channels": {"telegram": False, "email": True},
            "availability": {"wed": 35, "thu": 35, "fri": 35},
        },
    )
    coach.set_verified_email(owner, "owner@example.com")
    with db.write() as conn:
        conn.execute(
            "INSERT INTO study_mail_links (owner_id, state, updated_at) VALUES (?, 'connected', ?)",
            (owner.owner_id, clock.now().isoformat()),
        )
    return coach, track, queue


def teacher(**assignment):
    return SimpleNamespace(data=lesson(**{"minutes": 20, **assignment}))


def state_of(volatile):
    return json.loads(volatile.split("\n", 1)[1])


def test_imported_csv_and_long_paste_follow_setup_into_the_new_track(tmp_path, clock):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    services = app.state.services
    coach = service.StudyCoachService(app.state.db, clock, vault=service.EncryptedStudyVault(
        app.state.db, MemoryKeys(), clock.now,
    ))
    owner = services.identity.local_context()
    coach.confirm_recovery(owner, coach.setup(owner)["recovery_key"])
    services.study_coach = coach
    discussion_id = coach.new_discussion(owner, "setup")["discussion_id"]
    with TestClient(app, headers={"X-Assistant-Request": "1"}) as client:
        root = "/api/v1/study-coach"
        csv = "Problem,Link,Topic\nMy graph exercise,https://example.com/p/graph,Graphs\n"
        response = client.post(f"{root}/practice-lists", data={
            "discussion_id": discussion_id, "request_id": "csv",
        }, files={"file": ("selection.csv", csv, "text/csv")})
        assert response.status_code == 201, response.text
        assert response.json()["problem_count"] == 1
        plain = "\n".join(f"Problem {i} {'with a long title ' * 6}".strip() for i in range(40))
        assert len(plain) > 4000
        response = client.post(f"{root}/practice-lists", data={
            "discussion_id": discussion_id, "request_id": "paste", "text": plain,
        }, files={"unused": ("", "")})
        assert response.status_code == 201, response.text
        assert response.json()["problem_count"] == 40
        pending = coach.save_discussion(
            owner, user_text="Help me study from this list.",
            assistant_text="Here's your direction.",
            request_id="draft", wording="model", discussion_id=discussion_id,
            draft={"title": "Practice", "goal": "Work from my list", "target_date": "",
                   "weekly_minutes": 0, "pace": "balanced", "study_preferences": ""},
        )
        assert pending["wording"] == "model"
        proposal = coach.discussion(owner)[-1]["direction_draft"]
        track = client.post(f"{root}/start-coaching", json={
            "proposal_id": proposal["id"], "request_id": "start",
        }).json()
        records = client.get(f"{root}/data").json()["practice_lists"]
        assert len(records) == 2
        assert {record["track_id"] for record in records} == {track["id"]}


def test_practice_pdf_extracts_real_problem_links():
    pdf = PdfWriter()
    pdf.add_blank_page(width=600, height=400)
    pdf.add_annotation(0, Link(
        rect=(10, 10, 120, 40), url="https://leetcode.com/problems/two-sum/description/",
    ))
    data = io.BytesIO()
    pdf.write(data)
    problem, = parse_practice_list("pdf", data.getvalue())
    assert problem["title"] == "Two Sum"
    assert problem["url"] == "https://leetcode.com/problems/two-sum/"


async def test_public_table_keeps_named_external_links_and_topics(monkeypatch):
    from assistant.research.fetch import PublicFetcher

    async def fetch(self, url):
        assert url == "https://example.com/sheet"
        return SourceInput("html", "Practice sheet", b"""
            <table><tr><th>Problem</th><th>Topic</th></tr>
            <tr><td><a href="/tasks/small-graph">Small Graph</a></td><td>Graphs</td></tr></table>
        """, {"final_url": url})

    monkeypatch.setattr(PublicFetcher, "fetch", fetch)
    title, _, (problem,) = await practices_from_link("https://example.com/sheet")
    assert title == "Practice sheet"
    assert (problem["title"], problem["url"], problem["topics"]) == (
        "Small Graph", "https://example.com/tasks/small-graph", "Graphs",
    )


async def test_planner_uses_only_the_imported_pool_and_preserves_its_links(
    db, clock, owner, dsa_track, monkeypatch,
):
    coach, track, queue = dsa_track
    track = coach.update_track(owner, track["id"], {
        "title": "Independent practice", "goal": "Work through familiar problems unaided",
    }, "rename")
    problems = parse_practice_list("text", b"My graph exercise https://example.com/problem/graph")
    coach.add_practice_list(
        owner, track_id=track["id"], discussion_id=None, title="My list", url=None,
        problems=problems, request_id="practice-list",
    )
    original = coach.today(owner)

    async def choose(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
        (candidate,) = state_of(volatile)["practice_problems"]
        assert inputs["problem_ids"] == [candidate["id"]]
        return teacher(problem_ids=[candidate["id"]])

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    day = original["local_date"]
    coach.queue_teacher(owner, track, day, "morning", f"{day}:morning")
    assert await run_once(queue, HANDLERS, "test-worker")
    send_prepared(db, clock, coach, owner)

    assert coach.today(owner)["assignment"]["problems"][0]["url"] == (
        "https://example.com/problem/graph"
    )
    assert coach.data(owner)["prepared"][f"{day}:morning"]["links"] == [
        {"title": "My graph exercise", "url": "https://example.com/problem/graph"}
    ]


class RecordingSender:
    def __init__(self):
        self.notes = []

    def send(self, recipient, subject, body):
        self.notes.append(body)
        return "provider-note-1"


def send_prepared(db, clock, coach, owner):
    sender = RecordingSender()
    email = StudyEmailService(db, clock, coach, sender_factory=lambda: sender)
    StudyCoachDeliveries(db, clock, coach, email, None, "http://localhost").tick_owner(
        owner, clock.now(),
    )
    return sender.notes


async def test_teacher_selects_named_list_problems_and_can_carry_the_exact_set_forward(
    db, owner, clock, dsa_track, monkeypatch,
):
    coach, track, queue = dsa_track
    practice = parse_practice_list("text", b"Two Sum\nMy handwritten queue exercise")
    coach.add_practice_list(
        owner, track_id=track["id"], discussion_id=None, title="My list", url=None,
        problems=practice, request_id="practice-list",
    )

    async def choose(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
        context = state_of(volatile)
        assert teacher_problems(lesson(minutes=20), inputs) == [
            "Select at least one exact problem ID from the learner's practice list."
        ]
        assert teacher_problems(lesson(minutes=20, problem_ids=[practice[0]["id"]]), inputs) == []
        if not context["assignments"]:
            return teacher(problem_ids=[item["id"] for item in practice])
        (prior,) = context["assignments"]
        assert [problem["title"] for problem in prior["problems"]] == [
            "Two Sum", "My handwritten queue exercise",
        ]
        assert prior["reports"][0]["reason"] == "time"
        return teacher(
            move="carry_over", title="", carry_over_id=prior["id"],
        )

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    for _ in range(2):
        day = coach.today(owner)["local_date"]
        coach.queue_teacher(owner, track, day, "morning", f"{day}:morning")
        assert await run_once(queue, HANDLERS, "test-worker")
        assert len(send_prepared(db, clock, coach, owner)) == 1
        current = coach.today(owner)["assignment"]
        assert [item["url"] for item in current["problems"]] == [
            "https://leetcode.com/problems/two-sum/", None,
        ]
        assert coach.data(owner)["prepared"][f"{day}:morning"]["links"] == [
            {"title": "Two Sum", "url": "https://leetcode.com/problems/two-sum/"},
            {"title": "My handwritten queue exercise", "url": None},
        ]
        if day == "2026-10-22":
            def old_problem_link(document):
                old_problem = document["assignments"][0]["problems"][1]
                old_problem.pop("id", None)
                old_problem["url"] = f"https://leetcode.com/problems/{practice[1]['id']}/"
                return document

            coach.vault.update(owner.owner_id, old_problem_link)
            coach.record_report(
                owner, track_id=track["id"], outcome="not_done", reason="time", reason_text="",
                source="app", local_date=day, request_id="short-day",
            )
            clock.advance(days=1)


@pytest.mark.asyncio
async def test_scheduled_dsa_note_waits_for_the_teacher_and_links_its_named_problems(
    db, clock, owner, dsa_track, monkeypatch
):
    coach, track, queue = dsa_track
    coach.record_report(
        owner, track_id=track["id"], outcome="partial", reason="none",
        reason_text="I can build a frequency map now.", source="app",
        local_date="2026-10-21", request_id="yesterday",
    )

    async def choose(job, runtime, name, message, *, inputs=None, volatile="", trace=None):
        context = state_of(volatile)
        assert context["occasion"] == "morning" and context["session_minutes"] == 20
        assert context["direction"]["target_date"] == "2026-12-01"
        options = {item["id"]: item for item in context["practice_problems"]}
        assert options["two-sum"]["difficulty"] == "Easy"
        assert options["group-anagrams"]["difficulty"] == "Medium"
        return teacher(problem_ids=["two-sum", "group-anagrams"])

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    sender = RecordingSender()
    email = StudyEmailService(db, clock, coach, sender_factory=lambda: sender)
    deliveries = StudyCoachDeliveries(db, clock, coach, email, None, "http://localhost")

    deliveries.tick_owner(owner, clock.now())
    assert sender.notes == []
    assert await run_once(queue, HANDLERS, "test-worker")
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())

    (note,) = sender.notes
    assert note.startswith("A note.")
    assert "Two Sum\nhttps://leetcode.com/problems/two-sum/" in note
    assert "Group Anagrams\nhttps://leetcode.com/problems/group-anagrams/" in note
    (delivery,) = coach.deliveries(owner)
    assert delivery["assignment_id"] == coach.today(owner)["assignment"]["id"]


def test_old_generated_sessions_do_not_consume_the_manual_milestone_quota(owner, dsa_track):
    coach, track, _ = dsa_track

    def seed(document):
        document["milestones"] = [
            {"id": f"archived-{i}", "generated_for": "2026-09-01"} for i in range(250)
        ]
        return document

    coach.vault.update(owner.owner_id, seed)
    proposal = coach.propose_milestone(
        owner,
        track["id"],
        {
            "title": "Compare collision-handling approaches",
            "finish_condition": "Explain two approaches and when to use them",
            "minutes": 15,
        },
        "manual-after-history",
    )
    assert proposal["title"] == "Compare collision-handling approaches"


def test_catalog_only_adds_saved_practice_from_the_linked_workspace(db, clock, owner, other_owner):
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("unlinked", owner.owner_id, "Unlinked", now),
        )
        for workspace, owner_id, slug, title in (
            ("workspace-a", owner.owner_id, "single-number", "Single Number"),
            ("unlinked", owner.owner_id, "valid-sudoku", "Valid Sudoku"),
            ("workspace-b", other_owner.owner_id, "happy-number", "Happy Number"),
        ):
            conn.execute(
                """INSERT INTO dsa_problems (id, owner_id, origin, slug, title, difficulty,
                   statement, created_at, updated_at) VALUES (?, ?, 'leetcode', ?, ?, 'Easy',
                   ?, ?, ?)""",
                (slug, owner_id, slug, title, "PRIVATE STATEMENT", now, now),
            )
            conn.execute(
                "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
                " VALUES (?, ?, ?, ?, 'dsa_tutor', ?)",
                (slug, owner_id, workspace, title, now),
            )
            conn.execute(
                """INSERT INTO dsa_sessions (id, owner_id, workspace_id, thread_id, problem_id,
                   mode, guidance, language, state, created_at)
                   VALUES (?, ?, ?, ?, ?, 'tutor', 'ask_first', 'java', 'active', ?)""",
                (slug, owner_id, workspace, slug, slug, now),
            )

    assert "single-number" not in practice_candidates(db, owner, {})
    options = practice_candidates(db, owner, {"workspace_id": "workspace-a"})
    assert options["single-number"]["practice_sessions"] == 1
    assert options["single-number"]["last_practiced"] == now
    assert "PRIVATE STATEMENT" not in json.dumps(options)
    assert {"valid-sudoku", "happy-number"}.isdisjoint(options)
