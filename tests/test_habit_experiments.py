"""Owner-requested experiments; every outcome remains a self-report."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from assistant.coaching.service import CoachingService
from assistant.core.contracts import DomainError
from assistant.mentor.service import MentorService
from assistant.workspaces.service import WorkspaceService


@pytest.fixture
def habits(db, clock, owner):
    from assistant.mentor.habits import HabitService

    return HabitService(db, clock)


@pytest.fixture
def goal(db, clock, owner):
    space = WorkspaceService(db, clock).personal_space(owner, "habit-space")
    return CoachingService(db, clock).create_goal(
        owner, space["workspace_id"], "Walk", True, "habit-goal"
    )


def draft(goal, **changes):
    from assistant.mentor.habit_models import HabitInput

    return HabitInput(
        goal_id=goal["id"],
        title="Go outside",
        cue="After lunch",
        action="Walk ten minutes",
        obstacle="Meetings",
        smaller_action="Stand outside",
        **changes,
    )


def active(habits, owner, goal, **changes):
    item = habits.propose(owner, draft(goal, **changes), "propose")
    return habits.decide(owner, item["id"], "accept", 1, "accept")


def test_personal_scope_and_optional_links(habits, db, clock, owner, other_owner, goal):
    coach = CoachingService(db, clock)
    learning = coach.create_goal(owner, "workspace-a", "Learn", False, "learn")
    with pytest.raises(DomainError):
        habits.propose(owner, draft(learning), "nonpersonal")
    for link in ({"practice_id": "absent"}, {"action_id": "absent"}):
        with pytest.raises(DomainError):
            habits.propose(owner, draft(goal, **link), "badlink" + next(iter(link)))
    item = habits.propose(owner, draft(goal), "p")
    assert item["state"] == "proposed" and item["revision"] == 1
    with pytest.raises(DomainError):
        habits.get(other_owner, item["id"])
    assert habits.list(other_owner) == []
    assert habits.get(owner, item["id"])["workspace_id"] == goal["workspace_id"]


def test_proposal_acceptance_replay_no_implicit_work(habits, db, owner, goal):
    item = habits.propose(owner, draft(goal), "p")
    assert habits.propose(owner, draft(goal), "p") == item
    accepted = habits.decide(owner, item["id"], "accept", 1, "a")
    assert accepted["revision"] == 2 and accepted["state"] == "active"
    assert habits.decide(owner, item["id"], "accept", 1, "a") == accepted
    with pytest.raises(DomainError):
        habits.transition(owner, item["id"], "paused", 1, "stale")
    with db.read() as conn:
        assert conn.execute("SELECT count(*) FROM personal_practices").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM actions").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM reminders").fetchone()[0] == 0
    assert habits.occurrences(owner, "2026-10-22") == []


def test_changed_accepted_experiment_stays_a_proposal_and_checks_base(habits, owner, goal):
    accepted = active(habits, owner, goal)
    proposal = habits.propose(owner, draft(goal, base_id=accepted["id"], base_revision=2), "change")
    assert proposal["base_revision"] == 2 and proposal["state"] == "proposed"
    assert habits.get(owner, accepted["id"])["state"] == "active"
    habits.transition(owner, accepted["id"], "paused", 2, "pause")
    with pytest.raises(DomainError) as error:
        habits.decide(owner, proposal["id"], "accept", 1, "changed-base")
    assert error.value.code == "revision_conflict"


def test_accept_changed_proposal_retains_audit(habits, owner, goal):
    item = active(habits, owner, goal)
    proposal = habits.propose(owner, draft(goal, base_id=item["id"], base_revision=2), "change")
    changed = habits.decide(owner, proposal["id"], "accept", 1, "accept-change")
    assert changed["state"] == "active"
    old = habits.get(owner, item["id"])
    assert old["state"] == "dropped" and old["superseded_by"] == changed["id"]
    assert [a["event"] for a in old["audit"]] == ["proposed", "accepted", "superseded"]


def test_checkins_outcomes_replay_history_and_timezone(habits, db, clock, owner, goal):
    from assistant.mentor.habit_models import HabitReport

    item = active(habits, owner, goal)
    for i, outcome in enumerate(("done", "smaller", "skipped", "blocked")):
        check = habits.check_in(
            owner, item["id"], HabitReport(outcome=outcome, note="Self report"), 2, f"c{i}"
        )
        assert check["outcome"] == outcome and check["experiment_revision"] == 2
        assert check["self_report"] is True
        assert (
            habits.check_in(
                owner, item["id"], HabitReport(outcome=outcome, note="Self report"), 2, f"c{i}"
            )
            == check
        )
    assert len(habits.get(owner, item["id"])["checkins"]) == 4
    clock.set(datetime(2026, 10, 22, 0, 30, tzinfo=UTC))
    with db.write() as conn:
        conn.execute(
            "UPDATE owners SET timezone='America/Los_Angeles' WHERE id=?", (owner.owner_id,)
        )
    check = habits.check_in(owner, item["id"], HabitReport(outcome="done"), 2, "new-zone")
    assert check["local_date"] == "2026-10-21"
    assert (
        next(c for c in habits.get(owner, item["id"])["checkins"] if c["request_id"] == "c0")[
            "local_date"
        ]
        == "2026-10-22"
    )
    assert habits.get(owner, item["id"])["revision"] == 2


def test_pause_resume_drop_and_no_debt(habits, clock, owner, goal):
    item = active(habits, owner, goal, reminder={"at": "18:00"})
    assert len(habits.occurrences(owner, "2026-10-22")) == 1
    paused = habits.transition(owner, item["id"], "paused", 2, "pause")
    assert paused["revision"] == 3 and habits.occurrences(owner, "2026-10-22") == []
    clock.advance(days=10)
    resumed = habits.transition(owner, item["id"], "active", 3, "resume")
    assert habits.occurrences(owner, "2026-10-22") == []
    assert len(habits.occurrences(owner, "2026-11-01")) == 1
    assert "overdue" not in resumed and "debt" not in resumed
    habits.transition(owner, item["id"], "dropped", 4, "drop")
    assert habits.occurrences(owner, "2026-11-01") == []
    with pytest.raises(DomainError):
        habits.transition(owner, item["id"], "active", 5, "invalid-resume")


def test_reminder_quiet_hours_care_and_unrelated_routine(habits, db, clock, owner, goal):
    from assistant.reminders.scheduler import ReminderScheduler

    mentor = MentorService(db, clock)
    unrelated = mentor.configure(
        owner, "custom", True, {"title": "Other", "at": "18:00"}, "routine"
    )
    item = active(habits, owner, goal, reminder={"at": "18:00"})
    scheduler = ReminderScheduler(db, clock, routine=habits)
    scheduler.plan(owner, clock.now())
    habits.transition(owner, item["id"], "paused", 2, "pause")
    with db.read() as conn:
        assert not conn.execute(
            "SELECT 1 FROM reminders WHERE target_id=? AND state IN ('scheduled','snoozed','held')",
            (item["id"],),
        ).fetchone()
    assert next(r for r in mentor.routine(owner) if r.id == unrelated.id).enabled
    habits.transition(owner, item["id"], "active", 3, "resume")
    mentor.report(owner, "pain", goal["id"], "Pain", "pain")
    assert habits.occurrences(owner, "2026-10-22") == []
    assert len(habits.occurrences(owner, "2026-10-25")) == 1
    mentor.report(owner, "stop", goal["id"], None, "stop")
    assert habits.occurrences(owner, "2026-10-25") == []
    habits.transition(owner, item["id"], "paused", 4, "pause-after-stop")
    habits.transition(owner, item["id"], "active", 5, "resume-after-stop")
    assert len(habits.occurrences(owner, "2026-10-25")) == 1
    quiet = habits.propose(owner, draft(goal, reminder={"at": "23:00"}), "quiet")
    habits.decide(owner, quiet["id"], "accept", 1, "accept-quiet")
    assert quiet["id"] not in [x["id"] for x in habits.occurrences(owner, "2026-10-25")]


def test_state_validation_and_dismiss(habits, owner, goal):
    from assistant.mentor.habit_models import HabitReport

    proposed = habits.propose(owner, draft(goal), "p")
    with pytest.raises(DomainError):
        habits.check_in(owner, proposed["id"], HabitReport(outcome="done"), 1, "check-proposal")
    with pytest.raises(DomainError):
        habits.transition(owner, proposed["id"], "active", 1, "bypass-accept")
    dismissed = habits.decide(owner, proposed["id"], "dismiss", 1, "dismiss")
    assert dismissed["state"] == "dismissed"
    with pytest.raises(DomainError):
        habits.decide(owner, proposed["id"], "accept", 2, "accept-dismissed")


def test_workspace_deletion_cascades_experiment_and_checkins(habits, db, owner, goal):
    from assistant.mentor.habit_models import HabitReport

    item = active(habits, owner, goal)
    habits.check_in(owner, item["id"], HabitReport(outcome="done"), 2, "check")
    with db.write() as conn:
        conn.execute("DELETE FROM workspaces WHERE id=?", (goal["workspace_id"],))
    with db.read() as conn:
        assert conn.execute("SELECT count(*) FROM habit_experiments").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM habit_checkins").fetchone()[0] == 0


def test_personal_context_is_labeled(habits, owner, goal):
    active(habits, owner, goal)
    block = habits.context_block(owner)
    assert "Go outside" in block and "self-report" in block.lower()


def test_real_routes_are_flag_gated_and_strict(tmp_path):
    from assistant.app import create_app
    from assistant.config import Settings

    headers = {"X-Assistant-Request": "1"}
    for flag in (False, True):
        app = create_app(Settings(data_dir=tmp_path / str(flag), companion_personal_enabled=flag))
        with TestClient(app, base_url="http://127.0.0.1") as client:
            response = client.get("/api/v1/me/habits")
            assert response.status_code == (200 if flag else 404)
            if not flag:
                continue
            space = client.post(
                "/api/v1/me/space", headers=headers, json={"request_id": "space"}
            ).json()
            g = client.post(
                f"/api/v1/workspaces/{space['workspace_id']}/goals",
                headers=headers,
                json={"title": "Walk", "personal": True, "request_id": "goal"},
            ).json()
            body = dict(
                goal_id=g["id"],
                title="Outside",
                cue="Lunch",
                action="Walk",
                obstacle="Rain",
                smaller_action="Stand outside",
                request_id="p",
            )
            assert (
                client.post(
                    "/api/v1/me/habits", headers=headers, json={**body, "unexpected": True}
                ).status_code
                == 422
            )
            created = client.post("/api/v1/me/habits", headers=headers, json=body)
            assert created.status_code == 201, created.text
            item = created.json()
            assert client.get(f"/api/v1/me/habits/{item['id']}").json()["state"] == "proposed"
            accepted = client.post(
                f"/api/v1/me/habits/{item['id']}/decision",
                headers=headers,
                json={"decision": "accept", "expected_revision": 1, "request_id": "a"},
            )
            assert accepted.status_code == 200, accepted.text
            assert (
                client.post(
                    f"/api/v1/me/habits/{item['id']}/check-ins",
                    headers=headers,
                    json={"outcome": "smaller", "expected_revision": 2, "request_id": "c"},
                ).status_code
                == 201
            )
            assert (
                client.post(
                    f"/api/v1/me/habits/{item['id']}/state",
                    headers=headers,
                    json={"state": "paused", "expected_revision": 2, "request_id": "pause"},
                ).json()["state"]
                == "paused"
            )


def test_due_reminder_survives_grace_and_snooze(habits, db, clock, owner, goal):
    from assistant.reminders.scheduler import ReminderScheduler

    item = active(habits, owner, goal, reminder={"at": "18:00"})
    scheduler = ReminderScheduler(db, clock, routine=habits)
    scheduler.plan(owner, clock.now())
    clock.set(datetime(2026, 10, 22, 12, 31, tzinfo=UTC))  # one minute after local due time
    scheduler.plan(owner, clock.now())
    with db.read() as conn:
        row = conn.execute(
            "SELECT * FROM reminders WHERE target_id=? ORDER BY due_at", (item["id"],)
        ).fetchone()
    assert row["state"] == "scheduled"
    scheduler.snooze(owner, row["id"], 30, "snooze")
    clock.advance(minutes=10)
    scheduler.plan(owner, clock.now())
    with db.read() as conn:
        assert (
            conn.execute("SELECT state FROM reminders WHERE id=?", (row["id"],)).fetchone()[0]
            == "snoozed"
        )


def test_care_context_avoids_encouragement_after_stop_or_pain(habits, db, clock, owner, goal):
    item = active(habits, owner, goal)
    mentor = MentorService(db, clock)
    mentor.report(owner, "pain", goal["id"], None, "pain")
    assert habits.get(owner, item["id"])["support_state"] == "rest"
    assert "Walk ten minutes" not in habits.context_block(owner)
    mentor.report(owner, "stop", goal["id"], None, "stop")
    assert habits.get(owner, item["id"])["support_state"] == "stopped"
    assert "Walk ten minutes" not in habits.context_block(owner)


def test_habit_records_export_and_backup_restore(habits, db, clock, owner, goal, tmp_path):
    import json
    import zipfile

    from assistant.config import Settings
    from assistant.lifecycle.backup import create_backup, restore_backup
    from assistant.lifecycle.export import build_export
    from assistant.mentor.habit_models import HabitReport

    item = active(habits, owner, goal)
    check = habits.check_in(owner, item["id"], HabitReport(outcome="smaller"), 2, "check")
    export = tmp_path / "export.zip"
    build_export(db, owner, export, clock.now().isoformat())
    with zipfile.ZipFile(export) as archive:
        exported_habits = json.loads(archive.read("data/habit_experiments.json"))
        exported_checks = json.loads(archive.read("data/habit_checkins.json"))
    assert exported_habits[0]["id"] == item["id"]
    assert exported_checks[0]["id"] == check["id"]
    settings = Settings(data_dir=db.path.parent)
    backup = create_backup(settings)
    with db.write() as conn:
        conn.execute("DELETE FROM habit_experiments")
    restore_backup(settings, backup)
    restored = habits.get(owner, item["id"])
    assert restored["checkins"][0]["id"] == check["id"]
    assert restored["audit"] == item["audit"]


def test_real_personal_context_and_composed_scheduler(tmp_path, clock):
    from assistant.agent.context import ContextPacker
    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.mentor.habit_models import HabitInput

    app = create_app(Settings(data_dir=tmp_path, companion_personal_enabled=True), clock=clock)
    services = app.state.services
    ctx = services.identity.local_context()
    space = services.workspaces.personal_space(ctx, "personal")
    goal = services.coaching.create_goal(ctx, space["workspace_id"], "Walk", True, "goal")
    item = services.habits.propose(
        ctx,
        HabitInput(
            goal_id=goal["id"],
            title="Personal habit sentinel",
            cue="Lunch",
            action="Go outside",
            obstacle="Rain",
            smaller_action="Open the door",
            reminder={"at": "18:00"},
        ),
        "p",
    )
    services.habits.decide(ctx, item["id"], "accept", 1, "a")
    workspace = services.workspaces.create(ctx, "Learning", "learning")
    packer = ContextPacker(services)
    learning = packer(ctx, workspace["id"], "", "tutor", "What is a linked list?")
    assert "Personal habit sentinel" not in "\n".join(learning)
    personal = packer(ctx, space["workspace_id"], "", "mentor", "")
    assert "Personal habit sentinel" in "\n".join(personal)
    planned = services.reminders.plan(ctx, clock.now())
    assert any(r.target_id == item["id"] for r in planned)


def test_existing_practice_and_action_links_do_not_complete_other_work(
    habits, db, clock, owner, goal
):
    from assistant.coaching.models import ActionDraft
    from assistant.mentor.habit_models import HabitReport

    practice = MentorService(db, clock).add_practice(
        owner, goal["id"], "Walk", 10, "Stand outside", 1, "practice"
    )
    coach = CoachingService(db, clock)
    action = coach.create(
        owner,
        goal["workspace_id"],
        ActionDraft(
            kind="todo",
            goal_id=goal["id"],
            title="Walk",
            reason="",
            minutes=10,
            finish_condition="Outside",
            smaller_version="Stand outside",
            origin_message_id=None,
        ),
        "action",
    )
    item = active(habits, owner, goal, practice_id=practice["id"], action_id=action["id"])
    habits.check_in(owner, item["id"], HabitReport(outcome="done"), 2, "check")
    completed = habits.transition(owner, item["id"], "completed", 2, "complete")
    assert completed["state"] == "completed"
    assert coach.get_action(owner, action["id"])["state"] == action["state"]
    with db.read() as conn:
        assert (
            conn.execute("SELECT state FROM goals WHERE id=?", (goal["id"],)).fetchone()[0]
            == "active"
        )
        assert (
            conn.execute(
                "SELECT state FROM personal_practices WHERE id=?", (practice["id"],)
            ).fetchone()[0]
            == "active"
        )


def test_models_enforce_limits_and_dates():
    from pydantic import ValidationError

    from assistant.mentor.habit_models import HabitInput, HabitReport

    valid = dict(
        goal_id="goal",
        title="Walk",
        cue="Lunch",
        action="Walk",
        obstacle="",
        smaller_action="Stand",
    )
    for field, limit in [
        ("title", 120),
        ("cue", 600),
        ("action", 600),
        ("obstacle", 600),
        ("smaller_action", 600),
    ]:
        with pytest.raises(ValidationError):
            HabitInput(**{**valid, field: "x" * (limit + 1)})
    with pytest.raises(ValidationError):
        HabitInput(**valid, review_on="2026-02-30")
    with pytest.raises(ValidationError):
        HabitInput(**valid, reminder={"at": "18:00", "anchor": "lunch"})
    with pytest.raises(ValidationError):
        HabitReport(outcome="done", note="x" * 601)


def test_proposed_context_does_not_treat_action_as_a_commitment(habits, owner, goal):
    habits.propose(owner, draft(goal), "p")
    context = habits.context_block(owner)
    assert "awaiting your acceptance" in context
    assert "after After lunch, Walk ten minutes" not in context


def test_stop_can_be_resumed_explicitly_without_an_extra_pause(habits, db, clock, owner, goal):
    item = active(habits, owner, goal, reminder={"at": "18:00"})
    with pytest.raises(DomainError):
        habits.transition(owner, item["id"], "active", 2, "already-active")
    MentorService(db, clock).report(owner, "stop", goal["id"], None, "stop")
    assert habits.get(owner, item["id"])["support_state"] == "stopped"
    resumed = habits.transition(owner, item["id"], "active", 2, "resume-stopped")
    assert resumed["revision"] == 3 and resumed["support_state"] == "available"
    assert len(habits.occurrences(owner, "2026-10-22")) == 1


def test_personal_context_preserves_requested_support_and_review(habits, owner, goal):
    active(habits, owner, goal, support_mode="listen", review_on="2026-10-22")
    context = habits.context_block(owner)
    assert "listen" in context and "unsolicited plans" in context
    assert "Meetings" in context
    assert "2026-10-22" in context
    assert "keep/change/shrink/pause/drop" in context


def test_workspace_deletion_scrubs_child_receipts_and_keeps_replay_tombstones(
    habits, db, clock, owner, goal, blobs
):
    import json

    from assistant.core.receipts import apply_once
    from assistant.lifecycle.deletion import DeletionService
    from assistant.mentor.habit_models import HabitReport

    proposed = habits.propose(owner, draft(goal), "p-private")
    habit_id = proposed["id"]
    habits.decide(owner, habit_id, "accept", 1, "a-private")
    report = HabitReport(outcome="blocked", note="Private obstacle in a check-in")
    checked = habits.check_in(owner, habit_id, report, 2, "c-private")
    habits.transition(owner, habit_id, "paused", 2, "s-private")
    # A nested child snapshot, without a top-level workspace/id, must be erased too.
    with db.write() as conn:
        apply_once(
            conn,
            owner,
            "nested-private",
            "test.snapshot",
            {},
            lambda conn: {"result": {"checks": [{"id": checked["id"], "note": report.note}]}},
            clock,
        )
    deletion = DeletionService(db, clock, blobs)
    erased = deletion.apply(owner, "workspace", goal["workspace_id"], "delete-private")
    assert deletion.apply(owner, "workspace", goal["workspace_id"], "delete-private") == erased
    for replay in (
        lambda: habits.propose(owner, draft(goal), "p-private"),
        lambda: habits.decide(owner, habit_id, "accept", 1, "a-private"),
        lambda: habits.check_in(owner, habit_id, report, 2, "c-private"),
        lambda: habits.transition(owner, habit_id, "paused", 2, "s-private"),
    ):
        with pytest.raises(DomainError) as removed:
            replay()
        assert removed.value.code == "not_found"
    with db.read() as conn:
        results = [
            json.loads(r[0])
            for r in conn.execute(
                "SELECT result_json FROM operation_receipts WHERE owner_id=? AND request_id IN "
                "('p-private','a-private','c-private','s-private','nested-private')",
                (owner.owner_id,),
            )
        ]
        assert results == [{"deleted": True}] * 5
        assert conn.execute("SELECT count(*) FROM habit_experiments").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM habit_checkins").fetchone()[0] == 0


def test_deleted_habit_mutations_replay_as_tombstones_through_real_api(tmp_path, clock):
    from assistant.app import create_app
    from assistant.config import Settings

    app = create_app(Settings(data_dir=tmp_path, companion_personal_enabled=True), clock=clock)
    services = app.state.services
    owner = services.identity.local_context()
    space = services.workspaces.personal_space(owner, "space-private")
    goal = services.coaching.create_goal(owner, space["workspace_id"], "Walk", True, "goal-private")
    headers = {"X-Assistant-Request": "1"}
    payload = dict(
        goal_id=goal["id"],
        title="Private API habit",
        cue="Lunch",
        action="Walk",
        obstacle="Private obstacle",
        smaller_action="Stand",
        request_id="p-private",
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        proposal = client.post("/api/v1/me/habits", headers=headers, json=payload).json()
        url = f"/api/v1/me/habits/{proposal['id']}"
        requests = [
            ("/api/v1/me/habits", payload),
            (
                url + "/decision",
                dict(decision="accept", expected_revision=1, request_id="a-private"),
            ),
            (
                url + "/check-ins",
                dict(
                    outcome="blocked",
                    note="API private note",
                    expected_revision=2,
                    request_id="c-private",
                ),
            ),
            (url + "/state", dict(state="paused", expected_revision=2, request_id="s-private")),
        ]
        for path, body in requests[1:]:
            assert client.post(path, headers=headers, json=body).is_success
        services.deletions.apply(owner, "workspace", space["workspace_id"], "delete-private")
        for path, body in requests:
            response = client.post(path, headers=headers, json=body)
            assert response.status_code == 404, response.text
            assert response.json()["code"] == "not_found"


@pytest.mark.parametrize("signal", ["stop", "pain", "illness"])
@pytest.mark.parametrize("dispatch", ["tick", "due"])
def test_prior_day_snoozed_habit_obeys_current_care_but_other_routine_survives(
    habits, db, clock, owner, goal, signal, dispatch
):
    from zoneinfo import ZoneInfo

    from assistant.reminders.scheduler import CombinedRoutine, MentorRoutine, ReminderScheduler

    zone = ZoneInfo("Asia/Kolkata")
    mentor = MentorService(db, clock)
    other = mentor.configure(
        owner, "custom", True, {"title": "Unrelated", "at": "21:00"}, "other-routine"
    )
    item = active(habits, owner, goal, reminder={"at": "21:00"})
    scheduler = ReminderScheduler(
        db, clock, channels=[], routine=CombinedRoutine(MentorRoutine(db, mentor), habits)
    )
    clock.set(datetime(2026, 10, 22, 21, tzinfo=zone))
    first = scheduler.tick(owner, clock.now())
    reminders = {r.target_id: r for r in scheduler.list(owner) if r.id in first["delivered"]}
    assert set(reminders) == {item["id"], other.id}
    for target, reminder in reminders.items():
        snoozed = scheduler.snooze(owner, reminder.id, 240, "snooze-" + target)
        assert snoozed.due_at == datetime(2026, 10, 23, 8, tzinfo=zone)
    clock.set(datetime(2026, 10, 23, 7, tzinfo=zone))
    mentor.report(owner, signal, goal["id"], None, "care")
    clock.set(datetime(2026, 10, 23, 8, tzinfo=zone))
    if dispatch == "tick":
        delivered = scheduler.tick(owner, clock.now())["delivered"]
    else:
        delivered = [r.id for r in scheduler.due(owner, clock.now())]
    assert reminders[item["id"]].id not in delivered
    assert reminders[other.id].id in delivered
    assert (
        next(r for r in scheduler.list(owner) if r.id == reminders[item["id"]].id).state
        == "withdrawn"
    )
    if signal == "stop":
        habits.transition(owner, item["id"], "active", 2, "resume")
        assert scheduler.tick(owner, clock.now())["delivered"] == []
        assert all(x["at"] >= clock.now() for x in habits.occurrences(owner, "2026-10-23"))


@pytest.mark.parametrize("propose_before_stop", [False, True])
def test_accepting_edit_preserves_stop_until_explicit_resume(
    habits, db, clock, owner, goal, propose_before_stop
):
    item = active(habits, owner, goal, reminder={"at": "18:00"})

    def change():
        return habits.propose(
            owner,
            draft(goal, base_id=item["id"], base_revision=2, reminder={"at": "18:00"}),
            "change",
        )

    proposal = change() if propose_before_stop else None
    MentorService(db, clock).report(owner, "stop", goal["id"], None, "stop")
    proposal = proposal or change()
    replacement = habits.decide(owner, proposal["id"], "accept", 1, "accept-change")
    assert replacement["support_state"] == "stopped"
    assert "Walk ten minutes" not in habits.context_block(owner)
    assert habits.occurrences(owner, "2026-10-22") == []
    resumed = habits.transition(owner, replacement["id"], "active", 2, "resume")
    assert resumed["support_state"] == "available"
    assert len(habits.occurrences(owner, "2026-10-22")) == 1
    # A later edit must inherit the explicitly resumed baseline too.
    followup = habits.propose(
        owner, draft(goal, base_id=replacement["id"], base_revision=3), "followup"
    )
    assert (
        habits.decide(owner, followup["id"], "accept", 1, "accept-followup")["support_state"]
        == "available"
    )


def test_initial_acceptance_is_not_a_resume_for_a_stop_since_proposal(
    habits, db, clock, owner, goal
):
    proposed = habits.propose(owner, draft(goal), "p")
    MentorService(db, clock).report(owner, "stop", None, None, "stop")
    accepted = habits.decide(owner, proposed["id"], "accept", 1, "a")
    assert accepted["support_state"] == "stopped"


def test_edit_acceptance_preserves_paused_experiment(habits, owner, goal):
    item = active(habits, owner, goal)
    habits.transition(owner, item["id"], "paused", 2, "pause")
    change = habits.propose(owner, draft(goal, base_id=item["id"], base_revision=3), "change")
    accepted = habits.decide(owner, change["id"], "accept", 1, "accept-change")
    assert accepted["state"] == "paused"


@pytest.mark.parametrize("cap", [0, 3])
@pytest.mark.parametrize("timezone", ["Asia/Kolkata", "America/Los_Angeles"])
def test_habits_share_existing_daily_cap_with_actions_and_preserve_routine_snooze(
    habits, db, clock, owner, goal, cap, timezone
):
    from zoneinfo import ZoneInfo

    from assistant.coaching.models import ActionDraft
    from assistant.reminders.scheduler import CombinedRoutine, MentorRoutine, ReminderScheduler

    zone = ZoneInfo(timezone)
    clock.set(datetime(2026, 10, 22, 15, tzinfo=zone))
    with db.write() as conn:
        conn.execute("UPDATE owners SET timezone=? WHERE id=?", (timezone, owner.owner_id))
    mentor = MentorService(db, clock)
    other = mentor.configure(
        owner, "custom", True, {"title": "Other routine", "at": "16:00"}, "other"
    )
    scheduler = ReminderScheduler(
        db, clock, channels=[], routine=CombinedRoutine(MentorRoutine(db, mentor), habits)
    )
    scheduler.update_settings(
        owner, {"max_action_reminders": cap, "weekly_checkin_day": None}, "cap"
    )
    habit_ids = set()
    for i in range(4):
        item = habits.propose(owner, draft(goal, reminder={"at": "16:00"}), f"p{i}")
        habits.decide(owner, item["id"], "accept", 1, f"a{i}")
        habit_ids.add(item["id"])
    CoachingService(db, clock).create(
        owner,
        goal["workspace_id"],
        ActionDraft(
            kind="todo",
            goal_id=goal["id"],
            title="Due action",
            reason="",
            minutes=0,
            finish_condition="",
            smaller_version=None,
            origin_message_id=None,
            due_at=datetime(2026, 10, 22, 16, tzinfo=zone),
        ),
        "action",
    )
    clock.set(datetime(2026, 10, 22, 16, tzinfo=zone))
    result = scheduler.tick(owner, clock.now())
    delivered = [r for r in scheduler.list(owner) if r.id in result["delivered"]]
    assert len(delivered) == cap + 1  # unrelated routine keeps its existing behavior
    assert sum(r.is_action for r in delivered) == cap
    assert any(r.target_id == other.id and not r.is_action for r in delivered)
    todays = [
        r
        for r in scheduler.list(owner)
        if r.original_due_at.astimezone(zone).date() == clock.local_date(timezone)
    ]
    assert sum(r.state == "held" for r in todays) == 5 - cap
    assert all(r.is_action for r in todays if r.target_id in habit_ids)
    if cap:
        reminder = next(r for r in delivered if r.target_id in habit_ids)
        scheduler.snooze(owner, reminder.id, 15, "snooze-capped")
        clock.advance(minutes=15)
        assert scheduler.tick(owner, clock.now())["delivered"] == [reminder.id]


@pytest.mark.parametrize("timezone", ["Asia/Kolkata", "America/Los_Angeles"])
def test_habit_cap_resets_on_owner_local_midnight(habits, db, clock, owner, goal, timezone):
    from zoneinfo import ZoneInfo

    from assistant.reminders.scheduler import ReminderScheduler

    zone = ZoneInfo(timezone)
    clock.set(datetime(2026, 10, 22, 23, 40, tzinfo=zone))
    with db.write() as conn:
        conn.execute("UPDATE owners SET timezone=? WHERE id=?", (timezone, owner.owner_id))
    scheduler = ReminderScheduler(db, clock, channels=[], routine=habits)
    scheduler.update_settings(
        owner,
        {
            "max_action_reminders": 3,
            "weekly_checkin_day": None,
            "quiet_start": "00:00",
            "quiet_end": "00:00",
        },
        "cap",
    )
    for segment, at in [("before", "23:50"), ("after", "00:10")]:
        for i in range(4):
            item = habits.propose(owner, draft(goal, reminder={"at": at}), f"p-{segment}-{i}")
            habits.decide(owner, item["id"], "accept", 1, f"a-{segment}-{i}")
    clock.set(datetime(2026, 10, 22, 23, 50, tzinfo=zone))
    first_utc_day = clock.now().date()
    first = scheduler.tick(owner, clock.now())
    assert len(first["delivered"]) == 3
    clock.set(datetime(2026, 10, 23, 0, 10, tzinfo=zone))
    assert clock.now().date() == first_utc_day  # UTC has not crossed midnight
    assert len(scheduler.tick(owner, clock.now())["delivered"]) == 3


@pytest.mark.parametrize("operation", ["snooze", "skip"])
def test_deleted_workspace_reminder_replay_returns_controlled_not_found(tmp_path, clock, operation):
    import json
    from datetime import timedelta

    from assistant.app import create_app
    from assistant.coaching.models import ActionDraft
    from assistant.config import Settings

    app = create_app(Settings(data_dir=tmp_path), clock=clock)
    services = app.state.services
    owner = services.identity.local_context()
    workspace = services.workspaces.create(owner, "Private reminder workspace", "workspace")
    action = services.coaching.create(
        owner,
        workspace["id"],
        ActionDraft(
            kind="todo",
            goal_id=None,
            title="Private reminder action",
            reason="",
            minutes=0,
            finish_condition="",
            smaller_version=None,
            origin_message_id=None,
            due_at=clock.now() + timedelta(hours=1),
        ),
        "action",
    )
    reminder = next(
        r for r in services.reminders.plan(owner, clock.now()) if r.target_id == action["id"]
    )
    path = f"/api/v1/reminders/{reminder.id}/{operation}"
    payload = {"request_id": "reminder-change"}
    if operation == "snooze":
        payload["minutes"] = 15
    headers = {"X-Assistant-Request": "1"}
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post(path, headers=headers, json=payload).status_code == 200
        services.deletions.apply(owner, "workspace", workspace["id"], "delete-workspace")
        with app.state.db.read() as conn:
            receipt = json.loads(
                conn.execute(
                    "SELECT result_json FROM operation_receipts WHERE owner_id=? AND request_id=?",
                    (owner.owner_id, payload["request_id"]),
                ).fetchone()[0]
            )
            assert receipt == {"deleted": True}
        for _ in range(2):
            response = client.post(path, headers=headers, json=payload)
            assert response.status_code == 404, response.text
            assert response.json()["code"] == "not_found"
        with app.state.db.read() as conn:
            assert (
                conn.execute(
                    "SELECT count(*) FROM reminders WHERE id=?", (reminder.id,)
                ).fetchone()[0]
                == 0
            )
            assert json.loads(
                conn.execute(
                    "SELECT result_json FROM operation_receipts WHERE owner_id=? AND request_id=?",
                    (owner.owner_id, payload["request_id"]),
                ).fetchone()[0]
            ) == {"deleted": True}
