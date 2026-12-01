import io
import json
from dataclasses import replace
from datetime import timedelta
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
from model_fakes import DONE, GatedModel, text
from test_study_coach_delivery import MemoryKeys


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


def model_step(slug="two-sum"):
    return SimpleNamespace(
        data={
            "title": "Check membership with a hash map",
            "why_now": "Look for repeated values before moving to other data structures.",
            "finish_condition": "Explain the cost of checking membership.",
            "smaller_version": "Trace your approach on a short array.",
            "minutes": 10,
            "problems": [{"id": slug, "minutes": 10}],
        }
    )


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
    owner, dsa_track, monkeypatch,
):
    coach, track, queue = dsa_track
    track = coach.update_track(owner, track["id"], {
        "title": "Independent practice", "goal": "Work through familiar problems unaided",
    }, "rename")
    problems = parse_practice_list("text", b"My graph exercise https://example.com/problem/graph")
    saved_list = coach.add_practice_list(
        owner, track_id=track["id"], discussion_id=None, title="My list", url=None,
        problems=problems, request_id="practice-list",
    )
    original = coach.today(owner)
    assert original["milestone"]["problems"][0]["title"] == "My graph exercise"

    async def choose(job, runtime, policy_name, message, *, volatile):
        context = json.loads(volatile)
        assert context["dsa_candidate_source"] == "owner practice lists"
        candidate, = context["dsa_candidates"]
        return model_step(candidate["id"])

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    coach.queue_next_step(
        owner, track, original["local_date"], generation_key=original["generation_key"],
    )
    assert await run_once(queue, HANDLERS, "test-worker")
    plan = coach.today(owner)
    assert plan["milestone"]["problems"][0]["url"] == "https://example.com/problem/graph"
    assert plan["milestone"]["generated_for"] == original["local_date"]
    coach.delete_practice_list(owner, saved_list["id"], "remove-list")
    assert not coach.today(owner)["milestone"].get("problems")


class RecordingSender:
    def __init__(self):
        self.notes = []

    def send(self, recipient, subject, body):
        self.notes.append(body)
        return "provider-note-1"


@pytest.mark.asyncio
async def test_scheduled_dsa_note_waits_for_coachs_timeboxed_named_selection(
    db, clock, owner, dsa_track, monkeypatch
):
    coach, track, queue = dsa_track
    coach.checkin(
        owner,
        {
            "local_date": "2026-10-21",
            "track_id": track["id"],
            "state": "partial",
            "note": "I can build a frequency map now.",
        },
        "yesterday",
    )

    async def choose(job, runtime, policy_name, message, *, volatile):
        context = json.loads(volatile)
        assert context["session_minutes"] == 20
        assert context["direction"]["target_date"] == "2026-12-01"
        assert context["recent_checkins"][-1]["note"] == "I can build a frequency map now."
        options = {item["id"]: item for item in context["dsa_candidates"]}
        assert options["two-sum"]["difficulty"] == "Easy"
        assert options["group-anagrams"]["difficulty"] == "Medium"
        return SimpleNamespace(
            data={
                "title": "Use hash maps to recognize matching values",
                "why_now": "You can already build a frequency map. Try transferring that idea.",
                "finish_condition": "Explain why each hash key groups the right values.",
                "smaller_version": "Sketch a map for a small example.",
                "minutes": 20,
                "problems": [
                    {"id": "two-sum", "minutes": 5},
                    {"id": "valid-anagram", "minutes": 5},
                    {"id": "group-anagrams", "minutes": 10},
                ],
            }
        )

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    sender = RecordingSender()
    email = StudyEmailService(db, clock, coach, sender_factory=lambda: sender)
    deliveries = StudyCoachDeliveries(db, clock, coach, email, None, "http://localhost")

    deliveries.tick_owner(owner, clock.now())
    assert sender.notes == []
    assert await run_once(queue, HANDLERS, "test-worker")
    recommendation = coach.today(owner)["milestone"]
    assert recommendation["suggested_minutes"] == 20
    assert recommendation["problems"] == [
        {
            "title": "Two Sum",
            "url": "https://leetcode.com/problems/two-sum/",
            "difficulty": "Easy",
            "minutes": 5,
        },
        {
            "title": "Valid Anagram",
            "url": "https://leetcode.com/problems/valid-anagram/",
            "difficulty": "Easy",
            "minutes": 5,
        },
        {
            "title": "Group Anagrams",
            "url": "https://leetcode.com/problems/group-anagrams/",
            "difficulty": "Medium",
            "minutes": 10,
        },
    ]
    deliveries.tick_owner(owner, clock.now())
    deliveries.tick_owner(owner, clock.now())
    assert len(sender.notes) == 1
    assert "Two Sum (Easy, 5 min)\nhttps://leetcode.com/problems/two-sum/" in sender.notes[0]
    assert (
        "Group Anagrams (Medium, 10 min)\nhttps://leetcode.com/problems/group-anagrams/"
        in (sender.notes[0])
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "override",
    [
        {"problems": [{"id": "invented-problem", "minutes": 10}]},
        {"problems": [{"id": "two-sum", "minutes": 11}, {"id": "valid-anagram", "minutes": 11}]},
        {"problems": [{"id": "two-sum", "minutes": 5}, {"id": "two-sum", "minutes": 5}]},
        {"finish_condition": "Go to https://example.org/not-a-problem."},
        {"minutes": 30},
    ],
)
async def test_invalid_or_over_budget_dsa_recommendation_is_not_saved(
    owner, dsa_track, monkeypatch, override
):
    coach, track, queue = dsa_track

    async def choose(*args, **kwargs):
        return SimpleNamespace(
            data={
                "title": "Practice hash maps",
                "why_now": "Start from a familiar data structure.",
                "finish_condition": "Explain the shape of the data.",
                "smaller_version": "Sketch your data.",
                "minutes": 20,
                "problems": [{"id": "two-sum", "minutes": 10}],
                **override,
            }
        )

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    coach.queue_next_step(owner, track, "2026-10-22")
    assert await run_once(queue, HANDLERS, "test-worker")
    assert coach.data(owner)["milestones"] == []


@pytest.mark.asyncio
async def test_requested_dsa_note_gets_prepared_even_when_schedules_are_off(
    db, clock, owner, dsa_track,
):
    coach, track, _ = dsa_track
    coach.settings(owner, {"enabled": False})
    practice = parse_practice_list("text", b"Contains Duplicate\nValid Palindrome")
    coach.add_practice_list(
        owner, track_id=track["id"], discussion_id=None, title="Practice list", url=None,
        problems=practice, request_id="practice-list",
    )
    model = GatedModel([text(json.dumps({
        "subject": "Try one hash-map problem",
        "body": "If you have time, try Contains Duplicate before looking at a hint.",
        "reference_ids": ["problem:contains-duplicate"],
    })), DONE])
    model.capabilities = replace(model.capabilities, live=True)
    sender = RecordingSender()
    email = StudyEmailService(db, clock, coach, sender_factory=lambda: sender)
    deliveries = StudyCoachDeliveries(
        db, clock, coach, email, None, "http://localhost", models={"conversation": model},
    )
    result = await deliveries.prepare_and_send_now(owner, track["id"], "note-1")

    assert result["state"] == "sent"
    context = json.loads(model.requests[0].system_text("volatile"))
    assert {item["title"] for item in context["references"]} == {
        "Contains Duplicate", "Valid Palindrome",
    }
    assert result["milestone"] is None
    assert coach.data(owner)["milestones"] == []
    assert "https://leetcode.com/problems/contains-duplicate/" in sender.notes[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("accepted", [False, True])
async def test_only_unreviewed_legacy_automatic_steps_can_be_replaced(
    owner, dsa_track, monkeypatch, accepted
):
    coach, track, queue = dsa_track
    step = {key: value for key, value in model_step().data.items() if key != "problems"}
    coach.save_generated_step(owner, track["id"], track["revision"], step, "legacy")
    old = coach.today(owner)["milestone"]
    if accepted:
        coach.review_milestone(owner, old["id"], {"state": "accepted"}, "review-legacy")

    async def choose(*args, **kwargs):
        return model_step()

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    coach.queue_next_step(owner, track, "2026-10-22")
    assert await run_once(queue, HANDLERS, "test-worker")
    current = coach.today(owner)["milestone"]
    if accepted:
        assert current["id"] == old["id"]
    else:
        assert current["problems"][0]["title"] == "Two Sum"


@pytest.mark.asyncio
async def test_feedback_reopens_prepared_dsa_day_for_a_fresh_recommendation(
    owner, clock, dsa_track, monkeypatch
):
    coach, track, queue = dsa_track
    tomorrow = clock.now() + timedelta(days=1)
    proposed = iter([model_step(), model_step("valid-anagram")])

    async def choose(*args, **kwargs):
        return next(proposed)

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    first = coach.today(owner, tomorrow)
    job = coach.queue_next_step(owner, track, first["local_date"])
    assert await run_once(queue, HANDLERS, "test-worker")
    assert coach.today(owner, tomorrow)["milestone"]["problems"][0]["title"] == "Two Sum"

    coach.checkin(
        owner,
        {
            "track_id": track["id"],
            "local_date": "2026-10-22",
            "state": "partial",
            "note": "I already worked through Two Sum. Try a string problem next.",
        },
        "updated-progress",
    )
    changed = coach.today(owner, tomorrow)
    assert "problems" not in changed["milestone"]
    fresh_job = coach.queue_next_step(
        owner, track, changed["local_date"], generation_key=changed["generation_key"]
    )
    assert fresh_job.id != job.id
    assert await run_once(queue, HANDLERS, "test-worker")
    assert coach.today(owner, tomorrow)["milestone"]["problems"][0]["title"] == "Valid Anagram"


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


@pytest.mark.asyncio
async def test_old_automatic_step_pruning_preserves_outbox_and_checkin_bindings(
    owner, clock, dsa_track, monkeypatch
):
    coach, track, queue = dsa_track

    def seed(document):
        document["milestones"] = [
            {
                "id": f"archived-{i}",
                "generated_for": "2026-09-01",
                "track_id": track["id"],
                "state": "proposed",
                "title": "Past practice step",
                "source_id": None,
                "minutes": 10,
            }
            for i in range(34)
        ]
        document["deliveries"] = [
            {
                "kind": "morning",
                "state": "sent",
                "track_id": track["id"],
                "local_date": "2026-09-01",
                "milestone": {"id": "archived-0"},
            }
        ]
        document["checkins"] = [
            {
                "id": "old-feedback",
                "local_date": "2026-09-01",
                "track_id": track["id"],
                "state": "partial",
                "milestone_id": "archived-1",
                "note": None,
                "adjustment": None,
            }
        ]
        return document

    coach.vault.update(owner.owner_id, seed)

    async def choose(*args, **kwargs):
        return model_step()

    monkeypatch.setattr(jobs.agent_jobs, "call_policy", choose)
    coach.queue_next_step(owner, track, "2026-10-22")
    assert await run_once(queue, HANDLERS, "test-worker")
    remaining = {item["id"] for item in coach.data(owner)["milestones"]}
    assert {"archived-0", "archived-1", "archived-33"} <= remaining
    assert "archived-2" not in remaining
    assert coach.today(owner, clock.now())["milestone"]["problems"][0]["title"] == "Two Sum"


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
