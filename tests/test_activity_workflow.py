"""The Today/Practice HTTP contracts against disposable SQLite and the demo provider."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from assistant.app import create_app
from assistant.coaching.models import ActionDraft
from assistant.config import Settings
from assistant.core.clock import FrozenClock
from assistant.core.contracts import OwnerContext

HEADERS = {"X-Assistant-Request": "1"}


def test_today_practice_real_routes_preserve_evidence_and_explicit_choices(tmp_path):
    clock = FrozenClock(datetime(2026, 10, 22, 6, tzinfo=UTC))
    app = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock)
    with TestClient(app, headers=HEADERS) as client:
        serial = 0

        def post(path, **body):
            nonlocal serial
            serial += 1
            response = client.post(f"/api/v1{path}", json={"request_id": f"flow-{serial}", **body})
            assert response.status_code in (200, 201), response.text
            return response.json()

        def get(path):
            response = client.get(f"/api/v1{path}")
            assert response.status_code == 200, response.text
            return response.json()

        workspace = post("/workspaces", title="Systems")
        wid = workspace["id"]
        base = f"/workspaces/{wid}"
        goal = post(f"{base}/goals", title="Explain elections", personal=False)
        action = post(
            f"{base}/actions",
            kind="commitment",
            goal_id=goal["id"],
            title="Trace a vote",
            reason="Make the state changes concrete",
            minutes=15,
            finish_condition="Explain each state change",
            smaller_version="Trace one node",
            smaller_minutes=5,
        )
        assert action["state"] == "accepted" and action["personal"] is False
        with app.state.db.read() as conn:
            owner_id = conn.execute("SELECT id FROM owners").fetchone()["id"]
        ctx = OwnerContext(owner_id=owner_id, auth_session_id="activity-contract")
        suggested = app.state.services.coaching.propose(
            ctx,
            wid,
            ActionDraft(
                "suggestion",
                goal["id"],
                "Draw two candidates",
                "Transfer practice",
                5,
                "Both votes traced",
                None,
                None,
            ),
            "flow-suggestion",
        )
        rest = post(f"{base}/daily-plans", local_date="2026-10-22", available_minutes=0)
        assert rest["items"] == [] and rest["action_ids"] == []
        plan = post(
            f"{base}/daily-plans",
            local_date="2026-10-22",
            available_minutes=15,
            expected_revision=rest["revision"],
        )
        assert plan["action_ids"] == [action["id"]]
        assert suggested["id"] not in plan["action_ids"]
        assert get(f"{base}/daily-plans/2026-10-22")["revision"] == plan["revision"]
        accepted = post(
            f"/actions/{suggested['id']}/transitions",
            state="accepted",
            expected_revision=suggested["revision"],
        )
        assert accepted["state"] == "accepted"
        started = post(
            f"/actions/{action['id']}/transitions",
            state="in_progress",
            expected_revision=action["revision"],
        )
        smaller = post(f"/actions/{action['id']}/shrink", expected_revision=started["revision"])
        assert smaller["title"] == "Trace one node" and smaller["minutes"] == 5
        deferred = post(
            f"/actions/{action['id']}/transitions",
            state="deferred",
            expected_revision=smaller["revision"],
            deferred_until="2026-10-25",
        )
        assert deferred["deferred_until"] == "2026-10-25"
        completed = post(
            f"/actions/{accepted['id']}/transitions",
            state="completed",
            expected_revision=accepted["revision"],
        )
        assert completed["evidence"] is None
        dropped = post(
            f"/actions/{deferred['id']}/transitions",
            state="dropped",
            expected_revision=deferred["revision"],
        )
        assert dropped["state"] == "dropped"
        attempt = post(
            f"{base}/attempts",
            prompt="What is a term?",
            answer="An election counter",
            action_id=accepted["id"],
            hints_used=0,
        )
        assert attempt["evidence_type"] == "self_report"
        feedback = app.state.services.learning.add_feedback(
            ctx,
            attempt["id"],
            "Separate the counter from the candidate identifier.",
            rubric="Describe what increments and when",
            origin="rule",
            request_id="flow-fb",
            repair={"title": "Counter example", "prompt": "Trace one failed election's term"},
        )
        recorded = get(f"{base}/attempts")["items"][0]
        assert recorded["answer"] == "An election counter"
        assert recorded["evidence_type"] == "self_report"
        assert recorded["feedback"][0]["rubric"] == "Describe what increments and when"
        post(
            f"/attempt-feedback/{feedback['id']}/dispute",
            reason="The answer already names the counter",
        )
        assert get(f"/attempts/{attempt['id']}")["feedback"][0]["disputed"] is True
        repair = post(f"/repairs/{recorded['repair']['id']}/accept")
        assert repair["state"] == "accepted"
        recalled = post(
            f"{base}/recall-items",
            items=[{"question": "What increments a term?", "answer_hint": "Starting an election"}],
            origin={"kind": "attempt", "id": attempt["id"]},
        )["items"][0]
        assert recalled["state"] == "proposed"
        assert get(f"/recall-items/due?workspace_id={wid}")["items"] == []
        active = post(f"/recall-items/{recalled['id']}/accept")
        assert active["due_on"] == "2026-10-23"
        clock.advance(days=1)
        assert get(f"/recall-items/due?workspace_id={wid}")["items"][0]["id"] == recalled["id"]
        failed = post(f"/recall-items/{recalled['id']}/results", passed=False)
        assert failed["interval_days"] == 1 and failed["due_on"] == "2026-10-24"
        bookmark = client.put(
            f"/api/v1{base}/bookmark",
            json={
                "request_id": "flow-bookmark",
                "expected_revision": None,
                "next_step": "Trace one failed election",
            },
        )
        assert bookmark.status_code == 200, bookmark.text
        assert get(f"{base}/bookmark")["bookmark"]["next_step"] == "Trace one failed election"
        assert len(post("/study-sessions/current/close")["bookmark_jobs"]) == 1
        assert post("/study-sessions/current/close")["bookmark_jobs"] == []
        checkin = post("/weekly-checkins")
        assert checkin["summary"]["goals"][0]["title"] == "Explain elections"
        assert post("/weekly-checkins")["id"] == checkin["id"]
