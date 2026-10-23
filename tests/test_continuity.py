import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.continuity import refs
from assistant.continuity import service as continuity_service
from assistant.continuity.memory import MemoryService
from assistant.continuity.service import Bookmark, ContinuityService
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService
from assistant.usage.service import StudySessions

HEADERS = {"X-Assistant-Request": "1"}
GUIDE_REF = {"kind": "study_guide", "id": "guide-1", "revision": "rev-3"}


@pytest.fixture
def continuity(db, clock):
    return ContinuityService(db, clock)


@pytest.fixture
def second_workspace(db, clock, owner):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at) VALUES (?, ?, ?, ?)",
            ("workspace-c", owner.owner_id, "Second", clock.now().isoformat()),
        )
    return "workspace-c"


def bookmark(next_step="Write the producer side", refs_=None) -> Bookmark:
    return Bookmark(
        resolved=["Why a queue needs a lock"],
        difficulty="Condition variables",
        next_step=next_step,
        refs=refs_ if refs_ is not None else [GUIDE_REF],
        revision="",
    )


def bookmark_jobs(db):
    with db.read() as conn:
        return conn.execute(
            "SELECT workspace_id, study_session_id, state FROM jobs WHERE kind = 'write_bookmark'"
            " ORDER BY workspace_id"
        ).fetchall()


def test_save_needs_the_expected_revision(continuity, owner):
    assert continuity.resume(owner, "workspace-a") is None
    saved = continuity.save(owner, "workspace-a", bookmark(), None, "b1")
    assert saved.revision
    with pytest.raises(DomainError) as err:
        continuity.save(owner, "workspace-a", bookmark("Other"), None, "b2")
    assert err.value.code == "stale_revision"
    assert err.value.details["current_revision"] == saved.revision
    newer = continuity.save(owner, "workspace-a", bookmark("Other"), saved.revision, "b3")
    assert continuity.resume(owner, "workspace-a").next_step == "Other"
    assert continuity.save(owner, "workspace-a", bookmark(), None, "b1") == saved
    assert newer.revision != saved.revision


def test_a_bookmark_survives_restart_and_keeps_its_source_revision(tmp_path):
    settings = Settings(data_dir=tmp_path, allowed_hosts=["testserver"])
    with TestClient(create_app(settings)) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        url = f"/api/v1/workspaces/{workspace['id']}/bookmark"
        body = {
            "resolved": ["Locks"],
            "difficulty": None,
            "next_step": "Try the bounded buffer",
            "refs": [GUIDE_REF],
            "expected_revision": None,
            "request_id": "b1",
        }
        assert client.put(url, json=body, headers=HEADERS).status_code == 200
    with TestClient(create_app(settings)) as client:
        restored = client.get(url).json()["bookmark"]
    assert restored["next_step"] == "Try the bounded buffer"
    assert restored["refs"][0]["revision"] == "rev-3"
    # The library vouches for study guides: this one was never created, so it is shown
    # but marked unavailable, never as a live link.
    assert restored["refs"][0]["status"] == "unavailable"


def test_unavailable_references_are_marked_not_replaced(db, clock, continuity, owner):
    memory = MemoryService(db, clock)
    record = memory.remember(
        owner, "difficulty", "Mixes up wait and sleep", [], "m1", workspace_id="workspace-a"
    )
    saved = continuity.save(
        owner,
        "workspace-a",
        bookmark(refs_=[GUIDE_REF, {"kind": "memory", "id": record["id"]}]),
        None,
        "b1",
    )
    memory.forget(owner, record["id"], "f1")
    statuses = [r["status"] for r in continuity.resume(owner, "workspace-a").refs]
    assert statuses == ["unavailable", "unavailable"]
    assert [r["id"] for r in continuity.resume(owner, "workspace-a").refs] == [
        r["id"] for r in saved.refs
    ]


def test_registered_resolvers_vouch_for_their_kind(continuity, owner):
    refs.register("test_guide", lambda conn, ctx, ref: ref["id"] == "live")
    try:
        continuity.save(
            owner,
            "workspace-a",
            bookmark(
                refs_=[{"kind": "test_guide", "id": "live"}, {"kind": "test_guide", "id": "gone"}]
            ),
            None,
            "b1",
        )
        statuses = [r["status"] for r in continuity.resume(owner, "workspace-a").refs]
        assert statuses == ["available", "unavailable"]
    finally:
        refs.unregister("test_guide")


def test_bookmarks_are_scoped(continuity, owner, other_owner):
    continuity.save(owner, "workspace-a", bookmark(), None, "b1")
    with pytest.raises(DomainError) as err:
        continuity.resume(other_owner, "workspace-a")
    assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        continuity.save(other_owner, "workspace-a", bookmark(), None, "x1")


async def test_closing_a_session_queues_one_bookmark_job_per_workspace_used(
    db, clock, continuity, owner, second_workspace
):
    session = continuity.note_use(owner, "workspace-a")
    continuity.note_use(owner, "workspace-a")
    continuity.note_use(owner, second_workspace)
    assert bookmark_jobs(db) == []  # nothing is written while the session is open
    StudySessions(db, clock).close(owner)
    continuity.sweep(owner)
    continuity.sweep(owner)
    jobs = bookmark_jobs(db)
    assert [(j["workspace_id"], j["study_session_id"]) for j in jobs] == [
        ("workspace-a", session),
        (second_workspace, session),
    ]


async def test_an_idle_session_close_also_queues_bookmark_jobs(db, clock, continuity, owner):
    session = continuity.note_use(owner, "workspace-a")
    clock.advance(minutes=31)
    continuity.sweep(owner)
    assert [(j["workspace_id"], j["study_session_id"]) for j in bookmark_jobs(db)] == [
        ("workspace-a", session)
    ]
    # The next foreground action opens a new session; the old one is not swept twice.
    assert continuity.note_use(owner, "workspace-a") != session
    assert len(bookmark_jobs(db)) == 1


async def test_demo_job_writes_a_fallback_from_open_work_and_last_refs(db, clock, owner):
    learning = LearningService(db, clock)
    continuity = ContinuityService(db, clock)
    made = learning.record(
        owner,
        "workspace-a",
        AttemptInput(None, "Explain wait()", "It releases the lock", 0, [GUIDE_REF]),
        "a1",
    )
    learning.add_feedback(
        owner,
        made.id,
        "Missed spurious wakeups.",
        rubric="r",
        origin="model",
        repair={"title": "Rewrite the loop with while", "prompt": "Guard the wait"},
        request_id="f1",
    )
    StudySessions(db, clock).close(owner)
    continuity.sweep(owner)
    jobs = JobService(db, clock)
    assert await run_once(jobs, HANDLERS, "w1")
    written = continuity.resume(owner, "workspace-a")
    assert written.origin == "fallback"
    assert written.next_step == "Try the repair exercise: Rewrite the loop with while"
    assert written.refs[0]["id"] == "guide-1" and written.refs[0]["revision"] == "rev-3"
    assert bookmark_jobs(db)[0]["state"] == "succeeded"


async def test_open_actions_come_first_in_the_fallback(db, clock, owner):
    def open_actions(conn, ctx, workspace_id):
        return [{"id": "act-1", "title": "Finish chapter 3"}]

    continuity = ContinuityService(db, clock)
    continuity.note_use(owner, "workspace-a")
    StudySessions(db, clock).close(owner)
    continuity.sweep(owner)
    refs.register_open_actions(open_actions)
    try:
        assert await run_once(JobService(db, clock), HANDLERS, "w1")
    finally:
        refs.register_open_actions(None)
    written = continuity.resume(owner, "workspace-a")
    assert written.next_step == "Continue: Finish chapter 3"
    assert {"kind": "action", "id": "act-1"} in [
        {"kind": r["kind"], "id": r["id"]} for r in written.refs
    ]


async def run_with_writer(db, clock, owner, writer):
    continuity = ContinuityService(db, clock)
    LearningService(db, clock).record(
        owner,
        "workspace-a",
        AttemptInput(None, "Explain wait()", "It releases the lock", 0, [GUIDE_REF]),
        "a1",
    )
    StudySessions(db, clock).close(owner)
    continuity.sweep(owner)
    saved = continuity_service.get_bookmark_writer()
    continuity_service.set_bookmark_writer(writer)
    try:
        assert await run_once(JobService(db, clock), HANDLERS, "w1")
    finally:
        continuity_service.set_bookmark_writer(saved)
    return continuity.resume(owner, "workspace-a")


async def test_a_bookmark_writer_words_the_bookmark_and_keeps_the_refs(db, clock, owner):
    seen = []

    async def writer(runtime, job, inputs):
        seen.append(inputs)
        return {"resolved": ["wait() releases the lock"], "difficulty": None, "next_step": "Go"}

    written = await run_with_writer(db, clock, owner, writer)
    assert (written.origin, written.next_step) == ("model", "Go")
    assert written.resolved == ["wait() releases the lock"]
    assert written.refs[0]["id"] == "guide-1"
    inputs = seen[0]
    assert inputs["previous"] is None and inputs["open_actions"] == []
    assert [a["prompt"] for a in inputs["attempts"]] == ["Explain wait()"]
    assert inputs["refs"][0]["id"] == "guide-1"


async def test_a_declining_writer_keeps_the_fallback(db, clock, owner):
    async def declines(runtime, job, inputs):
        return None

    written = await run_with_writer(db, clock, owner, declines)
    assert written.origin == "fallback"


async def test_a_writer_answer_with_the_wrong_shape_keeps_the_fallback(db, clock, owner):
    async def broken(runtime, job, inputs):
        return {"resolved": "not a list of text", "next_step": ""}

    written = await run_with_writer(db, clock, owner, broken)
    assert written.origin == "fallback"


async def test_an_owner_bookmark_saved_meanwhile_is_not_overwritten(db, clock, owner):
    continuity = ContinuityService(db, clock)
    continuity.note_use(owner, "workspace-a")
    StudySessions(db, clock).close(owner)
    continuity.sweep(owner)
    continuity.save(owner, "workspace-a", bookmark("Mine"), None, "b1")
    assert await run_once(JobService(db, clock), HANDLERS, "w1")
    assert continuity.resume(owner, "workspace-a").next_step == "Mine"
    assert bookmark_jobs(db)[0]["state"] == "failed"


def test_closing_through_the_api(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Java", "request_id": "w1"}, headers=HEADERS
        ).json()
        client.post(
            f"/api/v1/workspaces/{workspace['id']}/attempts",
            json={"prompt": "p", "answer": "a", "request_id": "a1"},
            headers=HEADERS,
        )
        closed = client.post("/api/v1/study-sessions/current/close", headers=HEADERS)
        assert closed.status_code == 200
        assert len(closed.json()["bookmark_jobs"]) == 1


def test_corrected_and_forgotten_memory_stays_out_of_new_context(db, clock, continuity, owner):
    memory = MemoryService(db, clock)
    wrong = memory.remember(owner, "preference", "Prefers long explanations", [], "m1")
    secret = memory.remember(owner, "fact", "Struggled at the old job", [], "m2")
    derived = memory.remember(
        owner, "difficulty", "Avoids talking about work", [], "m3", derived_from=[secret["id"]]
    )
    memory.edit(owner, wrong["id"], "Prefers short explanations", wrong["revision"], "e1")
    memory.forget(owner, secret["id"], "f1")
    texts = [m["text"] for m in continuity.context_inputs(owner, "workspace-a", "tutor")["memory"]]
    assert texts == ["Prefers short explanations"]
    with pytest.raises(DomainError) as err:
        memory.get(owner, derived["id"])
    assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        memory.edit(owner, wrong["id"], "x", wrong["revision"], "e2")  # stale revision


def test_memory_can_be_turned_off(db, clock, continuity, owner):
    memory = MemoryService(db, clock)
    memory.remember(owner, "preference", "Likes diagrams", [], "m1")
    memory.update_settings(owner, {"memory_enabled": False}, "s1")
    assert continuity.context_inputs(owner, "workspace-a", "tutor")["memory"] == []
    with pytest.raises(DomainError):
        memory.remember(owner, "preference", "Likes tables", [], "m2")
    assert len(memory.list(owner)) == 1  # kept, just unused


def test_personal_records_stay_out_of_learning_context(db, clock, continuity, owner):
    memory = MemoryService(db, clock)
    memory.remember(owner, "fact", "Feels anxious before reviews", [], "m1", personal=True)
    memory.remember(owner, "preference", "Likes worked examples", [], "m2")
    for role in ("tutor", "coach"):
        texts = [m["text"] for m in continuity.context_inputs(owner, "workspace-a", role)["memory"]]
        assert texts == ["Likes worked examples"]
    mentor = [m["text"] for m in continuity.context_inputs(owner, None, "mentor")["memory"]]
    assert "Feels anxious before reviews" in mentor
    memory.update_settings(owner, {"personal_in_learning": True}, "s1")
    texts = [m["text"] for m in continuity.context_inputs(owner, "workspace-a", "tutor")["memory"]]
    assert "Feels anxious before reviews" in texts


def test_tutor_and_coach_share_evidence_without_cross_workspace_leaks(
    db, clock, continuity, owner, second_workspace
):
    learning = LearningService(db, clock)
    here = learning.record(owner, "workspace-a", AttemptInput(None, "p", "a", 1, []), "a1")
    learning.record(owner, second_workspace, AttemptInput(None, "elsewhere", "a", 0, []), "a2")
    tutor = continuity.context_inputs(owner, "workspace-a", "tutor")
    coach = continuity.context_inputs(owner, "workspace-a", "coach")
    assert [a["id"] for a in tutor["evidence"]] == [here.id]
    assert tutor["evidence"] == coach["evidence"]


def test_building_context_queues_nothing_and_writes_no_bookmark(db, clock, continuity, owner):
    continuity.context_inputs(owner, "workspace-a", "tutor")
    assert bookmark_jobs(db) == []
    assert continuity.resume(owner, "workspace-a") is None


def test_memory_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    memory = app.state.services.memory
    with TestClient(app) as client:
        ctx = app.state.services.identity.local_context()
        record = memory.remember(ctx, "preference", "Likes diagrams", [], "m1")
        assert [m["id"] for m in client.get("/api/v1/memory").json()["items"]] == [record["id"]]
        edited = client.patch(
            f"/api/v1/memory/{record['id']}",
            json={
                "text": "Likes tables",
                "expected_revision": record["revision"],
                "request_id": "e1",
            },
            headers=HEADERS,
        )
        assert edited.json()["text"] == "Likes tables"
        gone = client.delete(f"/api/v1/memory/{record['id']}?request_id=d1", headers=HEADERS)
        assert gone.status_code == 200
        assert client.get(f"/api/v1/memory/{record['id']}").status_code == 404


def _talk(db, clock, owner, session, lines):
    """A thread in workspace-a whose turn belongs to `session`, holding `lines` (role, text)."""
    now = clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO threads (id, owner_id, workspace_id, title, role, created_at)"
            " VALUES ('t1', ?, 'workspace-a', 'Locks', 'study', ?)",
            (owner.owner_id, now),
        )
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state,"
            " study_session_id, user_message_id, created_at)"
            " VALUES ('turn-1', ?, 't1', 'workspace-a', 'r1', 'study', 'completed', ?, 'm0', ?)",
            (owner.owner_id, session, now),
        )
        for ordinal, (role, text) in enumerate(lines):
            conn.execute(
                "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                " state, created_at) VALUES (?, ?, 't1', 'turn-1', ?, ?, ?, 'complete', ?)",
                (f"m{ordinal}", owner.owner_id, ordinal, role, text, now),
            )


async def test_the_bookmark_writer_reads_the_sessions_conversation(db, clock, owner):
    continuity = ContinuityService(db, clock)
    session = continuity.note_use(owner, "workspace-a")
    _talk(
        db,
        clock,
        owner,
        session,
        [("user", "Why does wait() need a loop?"), ("assistant", "x" * 900)],
    )
    seen = []

    async def writer(runtime, job, inputs):
        seen.append(inputs)
        return None

    StudySessions(db, clock).close(owner)
    continuity.sweep(owner)
    saved = continuity_service.get_bookmark_writer()
    continuity_service.set_bookmark_writer(writer)
    try:
        assert await run_once(JobService(db, clock), HANDLERS, "w1")
    finally:
        continuity_service.set_bookmark_writer(saved)
    talk = seen[0]["conversation"]
    assert talk[0] == {"role": "user", "text": "Why does wait() need a loop?"}
    assert len(talk[1]["text"]) == continuity_service.CONVERSATION_CHARS
    # Without attempts or open work, the fallback picks up what he last asked about.
    written = continuity.resume(owner, "workspace-a")
    assert written.next_step == "Pick up where you left off: Why does wait() need a loop?"


async def test_a_session_proposes_what_is_worth_remembering(db, clock, owner):
    memory = MemoryService(db, clock)
    memory.propose(owner, "preference", "Likes Java examples.", "p0")

    async def writer(runtime, job, inputs):
        return {
            "resolved": ["wait() releases the lock"],
            "difficulty": None,
            "next_step": "Write the consumer loop",
            "remember": [
                {"kind": "preference", "text": "likes java examples", "scope": "everywhere"},
                {
                    "kind": "difficulty",
                    "text": "Mixes up notify and notifyAll.",
                    "scope": "this_workspace",
                },
                {"kind": "nonsense", "text": "dropped", "scope": "everywhere"},
            ],
        }

    await run_with_writer(db, clock, owner, writer)
    proposals = memory.proposals(owner)
    assert sorted(p["text"] for p in proposals) == [
        "Likes Java examples.",
        "Mixes up notify and notifyAll.",
    ]
    session = next(p for p in proposals if p["origin"] == "session")
    assert session["workspace_id"] == "workspace-a" and memory.list(owner) == []
