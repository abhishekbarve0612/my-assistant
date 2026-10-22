import pytest
from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.core.provenance import links_from
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService
from assistant.library.service import LibraryService
from assistant.usage.service import StudySessions

HEADERS = {"X-Assistant-Request": "1"}
SNIPPET = "```python\ndef add(a, b):\n    return a + b\n```"


@pytest.fixture
def learning(db, clock):
    return LearningService(db, clock)


def attempt(answer="Threads share memory; processes do not.", **kw) -> AttemptInput:
    return AttemptInput(
        action_id=kw.get("action_id"),
        prompt=kw.get("prompt", "How do threads differ from processes?"),
        answer=answer,
        hints_used=kw.get("hints_used", 0),
        source_refs=kw.get("source_refs", []),
    )


def test_a_plain_answer_is_self_report_and_records_hints(learning, owner):
    result = learning.record(owner, "workspace-a", attempt(hints_used=2), "a1")
    assert result.evidence_type == "self_report"
    assert result.feedback is None and result.repair_action_id is None
    stored = learning.list_attempts(owner, "workspace-a")[0]
    assert stored["hints_used"] == 2
    assert stored["study_session_id"]


def test_a_code_snippet_is_an_artifact_never_execution_checked(learning, owner):
    result = learning.record(owner, "workspace-a", attempt(SNIPPET), "a1")
    assert result.evidence_type == "artifact_submitted"
    bare = learning.record(owner, "workspace-a", attempt("for i in range(3):\n    print(i)"), "a2")
    assert bare.evidence_type == "artifact_submitted"
    kinds = {a["evidence_type"] for a in learning.list_attempts(owner, "workspace-a")}
    assert "execution_checked" not in kinds


def test_the_api_cannot_claim_an_execution_check(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]))
    with TestClient(app) as client:
        workspace = client.post(
            "/api/v1/workspaces", json={"title": "Go", "request_id": "w1"}, headers=HEADERS
        ).json()
        body = {
            "prompt": "Write add",
            "answer": SNIPPET,
            "evidence_type": "execution_checked",
            "request_id": "a1",
        }
        url = f"/api/v1/workspaces/{workspace['id']}/attempts"
        assert client.post(url, json=body, headers=HEADERS).status_code == 422
        del body["evidence_type"]
        created = client.post(url, json=body, headers=HEADERS)
        assert created.status_code == 201
        assert created.json()["evidence_type"] == "artifact_submitted"
        listed = client.get(url).json()["items"]
        assert [a["id"] for a in listed] == [created.json()["id"]]


def test_recording_is_idempotent_and_scoped(learning, owner, other_owner):
    first = learning.record(owner, "workspace-a", attempt(), "a1")
    assert learning.record(owner, "workspace-a", attempt(), "a1") == first
    with pytest.raises(DomainError) as err:
        learning.record(owner, "workspace-a", attempt("different"), "a1")
    assert err.value.code == "request_id_conflict"
    with pytest.raises(DomainError) as err:
        learning.record(other_owner, "workspace-a", attempt(), "b1")
    assert err.value.code == "not_found"
    with pytest.raises(DomainError):
        learning.get_attempt(other_owner, first.id)


def test_feedback_links_its_attempt_and_shows_its_rubric(db, learning, owner):
    made = learning.record(owner, "workspace-a", attempt(), "a1")
    feedback = learning.add_feedback(
        owner,
        made.id,
        "You named shared memory but not separate address spaces.",
        rubric="Names both memory model and isolation.",
        origin="model",
        request_id="f1",
    )
    assert feedback["attempt_id"] == made.id
    assert feedback["rubric"] == "Names both memory model and isolation."
    with db.read() as conn:
        refs = links_from(conn, owner, ("attempt_feedback", feedback["id"]))
    assert [(r["to_kind"], r["to_id"], r["relation"]) for r in refs] == [
        ("attempt", made.id, "about")
    ]
    with pytest.raises(DomainError) as err:
        learning.add_feedback(owner, made.id, "Good.", rubric=None, origin="model", request_id="f2")
    assert err.value.code == "invalid"  # model-graded feedback must show its rubric
    assert learning.get_attempt(owner, made.id)["feedback"][0]["id"] == feedback["id"]


def test_one_repair_proposal_stays_suggested_until_accepted(learning, owner):
    made = learning.record(owner, "workspace-a", attempt(), "a1")
    repair = {"title": "Draw two address spaces", "prompt": "Sketch what each process sees."}
    learning.add_feedback(
        owner,
        made.id,
        "Missed isolation.",
        rubric="r",
        origin="model",
        repair=repair,
        request_id="f1",
    )
    learning.add_feedback(
        owner,
        made.id,
        "Still missed it.",
        rubric="r",
        origin="model",
        repair={"title": "Another", "prompt": "x"},
        request_id="f2",
    )
    repairs = learning.list_repairs(owner, "workspace-a")
    assert len(repairs) == 1
    assert repairs[0]["state"] == "suggested"
    assert repairs[0]["title"] == "Draw two address spaces"
    result = learning.get_attempt(owner, made.id)
    assert result["repair"]["id"] == repairs[0]["id"]
    accepted = learning.decide_repair(owner, repairs[0]["id"], "accept", "d1")
    assert accepted["state"] == "accepted"
    assert learning.decide_repair(owner, repairs[0]["id"], "accept", "d1") == accepted
    with pytest.raises(DomainError) as err:
        learning.decide_repair(owner, repairs[0]["id"], "dismiss", "d2")
    assert err.value.code == "conflict"


def test_a_disputed_grade_is_kept_as_evidence_and_shown_disputed(db, learning, owner):
    made = learning.record(owner, "workspace-a", attempt(), "a1")
    feedback = learning.add_feedback(
        owner,
        made.id,
        "Wrong: threads have separate stacks only.",
        rubric="r",
        origin="model",
        request_id="f1",
    )
    dispute = learning.dispute(
        owner, "attempt_feedback", feedback["id"], "Stacks are separate.", "d1"
    )
    shown = learning.get_attempt(owner, made.id)["feedback"][0]
    assert shown["disputed"] is True
    assert shown["disputes"][0]["reason"] == "Stacks are separate."
    with db.read() as conn:
        refs = links_from(conn, owner, ("dispute", dispute["id"]))
    assert ("attempt", made.id) in {(r["to_kind"], r["to_id"]) for r in refs}
    with pytest.raises(DomainError):
        learning.dispute(owner, "attempt_feedback", "missing", "x", "d2")


def test_a_usefulness_signal_is_stored_against_its_target(
    db, clock, blobs, learning, owner, other_owner
):
    guide = LibraryService(db, clock, blobs).apply(
        owner,
        "workspace-a",
        {"type": "create_note", "kind": "study_guide", "title": "G", "html": "<p>Guide</p>"},
        "initial",
        "g1",
    )
    made = learning.record(owner, "workspace-a", attempt(), "a1")
    feedback = learning.add_feedback(
        owner, made.id, "ok", rubric="r", origin="model", request_id="f1"
    )
    learning.signal(owner, "attempt_feedback", feedback["id"], useful=False, request_id="s1")
    learning.signal(owner, "attempt_feedback", feedback["id"], useful=True, request_id="s2")
    # Kinds another module owns are checked by that module (the library, here).
    learning.signal(owner, "study_guide", guide.id, useful=True, request_id="s3")
    signals = learning.signals(owner)
    assert {(s["target_kind"], s["target_id"], s["useful"]) for s in signals} == {
        ("attempt_feedback", feedback["id"], True),
        ("study_guide", guide.id, True),
    }
    with pytest.raises(DomainError):
        learning.signal(other_owner, "attempt_feedback", feedback["id"], True, "s4")
    with pytest.raises(DomainError):
        learning.signal(owner, "horoscope", "x", True, "s5")


def test_attempts_join_the_current_study_session(db, clock, learning, owner):
    session = StudySessions(db, clock).current(owner)
    learning.record(owner, "workspace-a", attempt(), "a1")
    assert learning.list_attempts(owner, "workspace-a")[0]["study_session_id"] == session
