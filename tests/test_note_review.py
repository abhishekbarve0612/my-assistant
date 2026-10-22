import json

import pytest
from fastapi.testclient import TestClient

import assistant.features  # noqa: F401 - registers the library's reference resolvers
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from assistant.learning.recall import RecallService
from assistant.learning.service import LearningService
from assistant.library import review
from assistant.library.review import ReviewService
from assistant.library.service import LibraryService
from assistant.usage.service import BudgetService
from model_fakes import DONE, GatedModel, text, usage

HEADERS = {"X-Assistant-Request": "1"}
NOTE = (
    "Threads share one address space. Processes are always faster than threads. "
    "A lock makes a critical section safe."
)
POLISHED = (
    "Threads share one address space; processes each have their own. Threads are usually "
    "cheaper to create than processes. A lock makes a critical section safe."
)


def span(text: str, quote: str) -> tuple[int, int]:
    start = text.index(quote)
    return start, start + len(quote)


def fake_reviewer(guide_id=None):
    async def reviewer(runtime, request: dict) -> dict:
        text = request["text"]
        wrong = span(text, "Processes are always faster than threads.")
        shared = span(text, "Threads share one address space.")
        lock = span(text, "A lock makes a critical section safe.")
        return {
            "rubric": "Correct, complete, clear.",
            "summary": "One misunderstanding and one missed point.",
            "marks": [
                {
                    "kind": "mistake",
                    "start": wrong[0],
                    "end": wrong[1],
                    "message": "Processes are usually slower to create than threads.",
                    "suggestion": "Threads are usually cheaper to create than processes.",
                },
                {
                    "kind": "missed",
                    "start": shared[0],
                    "end": shared[1],
                    "message": "Each process has its own address space.",
                    "source_ref": {"kind": "study_guide", "id": guide_id or "missing"},
                },
                {
                    "kind": "clarity",
                    "start": lock[0],
                    "end": lock[1],
                    "message": "Say what safe means here.",
                    "suggestion": "A lock lets one thread at a time run the critical section.",
                    "source_ref": {"kind": "study_guide", "id": "no-such-guide"},
                },
                {"kind": "good", "start": lock[0], "end": lock[0] + 6, "message": "Well put."},
                {"kind": "mistake", "start": 5, "end": 9999, "message": "Out of range."},
            ],
            "polished": POLISHED,
        }

    return reviewer


@pytest.fixture
def library(db, clock, blobs):
    return LibraryService(db, clock, blobs)


@pytest.fixture
def reviews(db, clock, library):
    return ReviewService(db, clock, library)


@pytest.fixture
def note(library, owner):
    tree = library.tree(owner, "workspace-a")["revision"]
    made = library.apply(
        owner,
        "workspace-a",
        {"type": "create_note", "kind": "my_note", "title": "Threads", "markdown": NOTE},
        tree,
        "n1",
    )
    return made


@pytest.fixture
def guide(library, owner, note):
    made = library.apply(
        owner,
        "workspace-a",
        {
            "type": "create_note",
            "kind": "study_guide",
            "title": "Guide",
            "html": "<p>Processes</p>",
        },
        note.library_revision,
        "g1",
        actor="assistant",
    )
    return made.id


@pytest.fixture
def reviewer(guide):
    saved = review.get_reviewer()
    review.set_reviewer(fake_reviewer(guide))
    yield
    review.set_reviewer(saved)


async def run_review(db, clock, reviews, owner, note, request_id="r1"):
    job = reviews.request(owner, note.id, [], request_id)
    assert await run_once(JobService(db, clock), HANDLERS, "w1")
    return reviews.get(owner, job.id)


async def test_marks_of_all_four_kinds_are_anchored_without_touching_the_note(
    db, clock, reviews, library, owner, note, reviewer
):
    done = await run_review(db, clock, reviews, owner, note)
    assert [m.kind for m in done.marks] == ["mistake", "missed", "clarity", "good"]
    assert done.note_revision == note.note_revision
    assert done.rubric == "Correct, complete, clear."
    for mark in done.marks:
        assert NOTE[mark.start : mark.end] == mark.quote
        assert not mark.stale and not mark.disputed
    current = library.get_note(owner, note.id)
    assert current["revision"] == note.note_revision and current["content"] == NOTE


async def test_unresolved_source_refs_are_dropped(db, clock, reviews, owner, note, guide, reviewer):
    done = await run_review(db, clock, reviews, owner, note)
    by_kind = {m.kind: m for m in done.marks}
    assert by_kind["missed"].source_ref == {"kind": "study_guide", "id": guide}
    assert by_kind["clarity"].source_ref is None


async def test_an_edit_makes_moved_marks_stale_not_misplaced(
    db, clock, reviews, library, owner, note, reviewer
):
    done = await run_review(db, clock, reviews, owner, note)
    edited = "Intro. " + NOTE
    library.apply(
        owner,
        "workspace-a",
        {
            "type": "edit_note",
            "note_id": note.id,
            "expected_note_revision": note.note_revision,
            "markdown": edited,
        },
        library.tree(owner, "workspace-a")["revision"],
        "e1",
    )
    after = reviews.get(owner, done.id)
    assert all(m.stale for m in after.marks)
    assert after.current_note_revision != after.note_revision


async def test_accepting_the_polished_version_keeps_the_original(
    db, clock, reviews, library, owner, note, reviewer
):
    done = await run_review(db, clock, reviews, owner, note)
    with pytest.raises(DomainError) as err:
        reviews.accept(owner, done.id, "not-the-revision", "a0")
    assert err.value.code == "stale_revision"
    result = reviews.accept(owner, done.id, note.note_revision, "a1")
    assert reviews.accept(owner, done.id, note.note_revision, "a1") == result
    current = library.get_note(owner, note.id)
    assert current["content"] == POLISHED and current["author"] == "owner"
    assert [r["number"] for r in current["revisions"]] == [1, 2]
    original = library.get_note(owner, note.id, note.note_revision)
    assert original["content"] == NOTE
    assert reviews.get(owner, done.id).accepted_revision == result.note_revision


async def test_accepting_after_the_owner_edited_is_refused(
    db, clock, reviews, library, owner, note, reviewer
):
    done = await run_review(db, clock, reviews, owner, note)
    edit = library.apply(
        owner,
        "workspace-a",
        {
            "type": "edit_note",
            "note_id": note.id,
            "expected_note_revision": note.note_revision,
            "markdown": NOTE + " More.",
        },
        library.tree(owner, "workspace-a")["revision"],
        "e1",
    )
    with pytest.raises(DomainError) as err:
        reviews.accept(owner, done.id, edit.note_revision, "a1")
    assert err.value.code == "stale_revision"
    assert library.get_note(owner, note.id)["content"] == NOTE + " More."


async def test_mistakes_and_missed_points_become_evidence_and_recall(
    db, clock, reviews, owner, note, reviewer
):
    done = await run_review(db, clock, reviews, owner, note)
    attempts = LearningService(db, clock).list_attempts(owner, "workspace-a")
    assert [a["evidence_type"] for a in attempts] == ["rubric_reviewed"]
    assert attempts[0]["id"] == done.attempt_id
    assert attempts[0]["feedback"][0]["rubric"] == "Correct, complete, clear."
    assert {"kind": "my_note", "id": note.id, "revision": note.note_revision} in [
        {k: r[k] for k in ("kind", "id", "revision")} for r in attempts[0]["source_refs"]
    ]
    proposed = RecallService(db, clock).list(owner, "workspace-a", "proposed")
    assert [p.question for p in proposed] == ["Each process has its own address space."]
    assert proposed[0].origin["kind"] == "note_review"


async def test_a_dispute_is_stored_and_shown(db, clock, reviews, owner, note, reviewer):
    done = await run_review(db, clock, reviews, owner, note)
    mark = done.marks[0]
    disputed = reviews.dispute(owner, done.id, mark.id, "Not always: fork is cheap.", "d1")
    assert disputed.disputed is True
    assert reviews.get(owner, done.id).marks[0].disputed is True
    with pytest.raises(DomainError):
        reviews.dispute(owner, done.id, "no-such-mark", "x", "d2")


async def test_demo_review_changes_nothing(db, clock, reviews, library, owner, note):
    saved = review.get_reviewer()
    review.set_reviewer(None)
    try:
        done = await run_review(db, clock, reviews, owner, note)
    finally:
        review.set_reviewer(saved)
    assert done.marks == [] and done.polished is None
    with pytest.raises(DomainError) as err:
        reviews.accept(owner, done.id, note.note_revision, "a1")
    assert err.value.code == "invalid"
    assert library.get_note(owner, note.id)["content"] == NOTE


async def test_one_request_id_one_review_and_cancel_publishes_nothing(
    db, clock, reviews, owner, note, reviewer
):
    first = reviews.request(owner, note.id, [], "r1")
    assert reviews.request(owner, note.id, [], "r1").id == first.id
    JobService(db, clock).cancel(owner, first.id)
    assert await run_once(JobService(db, clock), HANDLERS, "w1") is False
    with pytest.raises(DomainError) as err:
        reviews.get(owner, first.id)
    assert err.value.code == "not_found"


async def test_cancelled_while_running_publishes_nothing(db, clock, reviews, owner, note):
    jobs = JobService(db, clock)

    async def cancelling(runtime, request):
        jobs.cancel(owner, runtime.job.id)
        return await fake_reviewer()(runtime, request)

    saved = review.get_reviewer()
    review.set_reviewer(cancelling)
    try:
        job = reviews.request(owner, note.id, [], "r1")
        await run_once(jobs, HANDLERS, "w1")
    finally:
        review.set_reviewer(saved)
    assert jobs.get(owner, job.id).state == "cancelled"
    with pytest.raises(DomainError):
        reviews.get(owner, job.id)


async def test_only_your_own_notes_are_reviewed(reviews, owner, other_owner, note, guide):
    with pytest.raises(DomainError) as err:
        reviews.request(owner, guide, [], "r1")
    assert err.value.code == "invalid"
    with pytest.raises(DomainError) as err:
        reviews.request(other_owner, note.id, [], "r2")
    assert err.value.code == "not_found"


async def test_review_routes(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    saved = review.get_reviewer()
    review.set_reviewer(fake_reviewer())
    try:
        with TestClient(app) as client:
            workspace = client.post(
                "/api/v1/workspaces", json={"title": "OS", "request_id": "w1"}, headers=HEADERS
            ).json()
            tree = client.get(f"/api/v1/workspaces/{workspace['id']}/library").json()
            made = client.post(
                f"/api/v1/workspaces/{workspace['id']}/library/operations",
                json={
                    "operation": {
                        "type": "create_note",
                        "kind": "my_note",
                        "title": "Threads",
                        "markdown": NOTE,
                    },
                    "expected_revision": tree["revision"],
                    "request_id": "n1",
                },
                headers=HEADERS,
            ).json()
            job = client.post(
                f"/api/v1/notes/{made['id']}/reviews",
                json={"request_id": "r1"},
                headers=HEADERS,
            )
            assert job.status_code == 202
            review_id = job.json()["review_id"]
            assert client.get(f"/api/v1/notes/{made['id']}/reviews/{review_id}").status_code == 404
            services = app.state.services
            assert await run_once(services.jobs, HANDLERS, "w1")
            shown = client.get(f"/api/v1/notes/{made['id']}/reviews/{review_id}").json()
            assert len(shown["marks"]) == 4
            mark_id = shown["marks"][0]["id"]
            disputed = client.post(
                f"/api/v1/reviews/{review_id}/marks/{mark_id}/dispute",
                json={"reason": "No", "request_id": "d1"},
                headers=HEADERS,
            )
            assert disputed.json()["disputed"] is True
            accepted = client.post(
                f"/api/v1/reviews/{review_id}/accept",
                json={"expected_note_revision": made["note_revision"], "request_id": "a1"},
                headers=HEADERS,
            )
            assert accepted.status_code == 200
            assert accepted.json()["note_revision"] != made["note_revision"]
    finally:
        review.set_reviewer(saved)


def policy_reply(*marks, polished=POLISHED, rubric="Correct, complete, clear."):
    body = {"marks": list(marks), "polished_html": polished, "rubric": rubric}
    return [text(json.dumps(body)), DONE]


def policy_mark(kind, quote, message, suggestion="", source_id="", location_id=""):
    return {
        "kind": kind,
        "quote": quote,
        "message": message,
        "suggestion": suggestion,
        "source_id": source_id,
        "location_id": location_id,
    }


async def test_the_note_review_policy_anchors_quotes_to_spans(db, clock, reviews, owner, note):
    model = GatedModel(
        policy_reply(
            policy_mark(
                "mistake",
                "Processes are always faster than threads.",
                "Usually the other way round.",
            ),
            policy_mark(
                "clarity",
                "A lock makes a critical section safe.",
                "Say how.",
                "A lock lets one thread in at a time.",
            ),
            policy_mark("good", "Threads share one address space.", "Exactly right."),
        )
    )
    saved = review.get_reviewer()
    review.set_reviewer(review.PolicyReviewer({"conversation": model}, always=True))
    try:
        done = await run_review(db, clock, reviews, owner, note)
    finally:
        review.set_reviewer(saved)
    assert [m.kind for m in done.marks] == ["mistake", "clarity", "good"]
    assert [NOTE[m.start : m.end] for m in done.marks] == [
        "Processes are always faster than threads.",
        "A lock makes a critical section safe.",
        "Threads share one address space.",
    ]
    assert done.polished == POLISHED
    sent = model.requests[0]
    assert sent.output_schema is not None and sent.tier == "conversation"
    assert NOTE in sent.messages[0].plain_text()
    assert "Markdown" in sent.messages[0].plain_text()


async def test_a_quote_not_in_the_note_is_rejected_and_nothing_is_stored(
    db, clock, reviews, owner, note
):
    model = GatedModel(policy_reply(policy_mark("mistake", "Something I never wrote.", "x")))
    saved = review.get_reviewer()
    review.set_reviewer(review.PolicyReviewer({"conversation": model}, always=True))
    try:
        job = reviews.request(owner, note.id, [], "r1")
        await run_once(JobService(db, clock), HANDLERS, "w1")
    finally:
        review.set_reviewer(saved)
    assert JobService(db, clock).get(owner, job.id).state in {"failed", "needs_reconciliation"}
    with pytest.raises(DomainError):
        reviews.get(owner, job.id)


async def test_a_paid_review_is_reserved_and_charged(db, clock, reviews, owner, note):
    BudgetService(db, clock).set_limits(
        owner, session_microusd=1_000_000, day_microusd=2_000_000, request_id="b1"
    )
    body = {"marks": [], "polished_html": POLISHED, "rubric": "Correct."}
    model = GatedModel([text(json.dumps(body)), usage(), DONE], paid=True)
    saved = review.get_reviewer()
    review.set_reviewer(review.PolicyReviewer({"conversation": model}))
    try:
        done = await run_review(db, clock, reviews, owner, note)
    finally:
        review.set_reviewer(saved)
    assert done.polished == POLISHED
    with db.read() as conn:
        row = conn.execute(
            "SELECT state, purpose FROM budget_reservations WHERE owner_id = ?",
            (owner.owner_id,),
        ).fetchone()
    assert (row["state"], row["purpose"]) == ("observed", "policy:note_review")


async def test_demo_models_are_not_asked(db, clock, reviews, owner, note):
    model = GatedModel()
    saved = review.get_reviewer()
    review.set_reviewer(review.PolicyReviewer({"conversation": model}))
    try:
        done = await run_review(db, clock, reviews, owner, note)
    finally:
        review.set_reviewer(saved)
    assert model.dispatches == 0 and done.marks == []
