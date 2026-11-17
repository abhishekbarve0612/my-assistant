"""The daily debrief: the feedback log reads every mode, the pattern rules are exact, the
morning debrief praises only what a record shows, and its tasks go into the day plan as
suggestions without crowding out accepted work."""

import asyncio
import json
from datetime import date

import pytest

from assistant.agent import jobs as agent_jobs
from assistant.coaching.models import ActionDraft
from assistant.coaching.service import CoachingService
from assistant.core.contracts import DomainError
from assistant.debrief import evidence, patterns, writer
from assistant.debrief import jobs as debrief_jobs
from assistant.debrief.service import Debriefs, telegram_lines
from assistant.jobs.handlers import HANDLERS
from assistant.jobs.service import JobService
from assistant.jobs.worker import run_once
from debrief_support import (
    at,
    check,
    dsa_session,
    flag,
    goal,
    hint,
    interview_score,
    link_score,
    misconception,
    note_marks,
    planner,
    problem,
    verdict,
)  # fmt: skip
from model_fakes import DONE, GatedModel, set_budget, text, usage

YESTERDAY = date(2026, 10, 21)


@pytest.fixture(autouse=True)
def no_models():
    agent_jobs.configure({})
    yield
    agent_jobs.configure({})


@pytest.fixture
def minutes(monkeypatch):
    """The minutes the owner set for today; tests change `box[0]`."""
    box = [60]

    def make(db, clock, jobs):
        return Debriefs(db, clock, jobs, planner(db, clock, box[0]))

    monkeypatch.setattr(debrief_jobs, "service", make)
    return box


def service(db, clock, minutes=60) -> Debriefs:
    return Debriefs(db, clock, JobService(db, clock), planner(db, clock, minutes))


def drain(db, clock) -> None:
    jobs = JobService(db, clock)

    async def go():
        while await run_once(jobs, HANDLERS, "w"):
            pass

    asyncio.run(go())


def entries(db, clock, owner, days=42):
    with db.read() as conn:
        return evidence.collect(conn, owner, clock, YESTERDAY.replace(day=1), YESTERDAY)


def analyse(db, clock, owner):
    with db.read() as conn:
        found = evidence.collect(conn, owner, clock, date(2026, 9, 1), YESTERDAY)
        return patterns.analyse(conn, owner, found, YESTERDAY)


def seed_day(db, owner, ws="workspace-a"):
    """Two DSA problems yesterday with the same habit, and one sound explanation."""
    with db.write() as conn:
        p1 = problem(conn, owner.owner_id, 485, "Max Consecutive Ones")
        p2 = problem(conn, owner.owner_id, 1004, "Max Consecutive Ones III", ("Sliding Window",),
                     "Medium")  # fmt: skip
        dsa_session(conn, owner.owner_id, ws, p1, at(1), [
            flag("unjustified_claim", "it's O(n)"),
            check("explanation", "sound", "I reset the count on every zero"),
            verdict(),
        ])  # fmt: skip
        dsa_session(conn, owner.owner_id, ws, p2, at(1, 10), [
            check("reasoning", "shaky", "it is O(n log n) because of the window"),
        ])  # fmt: skip
        goal(conn, owner.owner_id, ws)
    return p1, p2


# The feedback log


def test_one_habit_meets_across_dsa_and_interviews(db, clock, owner):
    with db.write() as conn:
        p = problem(conn, owner.owner_id, 485, "Max Consecutive Ones")
        dsa_session(conn, owner.owner_id, "workspace-a", p, at(3), [flag("unjustified_claim")])
        interview_score(conn, owner.owner_id, "workspace-a", at(1), "reasoning", 2, "it's fast")
    found = entries(db, clock, owner)
    habit = [e for e in found if "habit:complexity_reason" in e["categories"]]
    assert {e["source"] for e in habit} == {"dsa", "interview"}
    assert all(e["polarity"] == "mistake" for e in habit)
    result = analyse(db, clock, owner)
    repeat = [f for f in result["findings"] if f["kind"] == "repeat"]
    assert [f["category"] for f in repeat] == ["habit:complexity_reason"]
    assert repeat[0]["count"] == 2 and repeat[0]["items"] == 2


def test_personal_disputed_and_deleted_records_stay_out(db, clock, owner):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at, personal)"
            " VALUES ('me', ?, 'Me', ?, 1)",
            (owner.owner_id, at(30)),
        )
        mine, _ = interview_score(conn, owner.owner_id, "workspace-a", at(1), "depth", 4, "x")
        interview_score(conn, owner.owner_id, "me", at(1), "depth", 1, "personal")
        disputed, _ = interview_score(conn, owner.owner_id, "workspace-a", at(1), "depth", 1, "d")
        conn.execute(
            "INSERT INTO disputes (id, owner_id, target_kind, target_id, reason, created_at)"
            " VALUES ('d1', ?, 'interview_score', ?, 'wrong', ?)",
            (owner.owner_id, disputed, at(1)),
        )
    assert [e["ref"]["id"] for e in entries(db, clock, owner)] == [mine]
    with db.write() as conn:
        conn.execute("DELETE FROM interview_scores WHERE id = ?", (mine,))
    assert entries(db, clock, owner) == []


def test_note_marks_and_misconception_links_are_read(db, clock, owner):
    with db.write() as conn:
        good, bad = note_marks(conn, owner.owner_id, "workspace-a", at(1), [
            ("good", "resize doubles the table", "Clear and right."),
            ("mistake", "keys keep their order", "HashMap has no order."),
        ])  # fmt: skip
        m = misconception(conn, owner.owner_id, "workspace-a", "HashMap keeps insertion order")
        score, _ = interview_score(conn, owner.owner_id, "workspace-a", at(2), "accuracy", 1, "o")
        link_score(conn, owner.owner_id, m, score)
    by_ref = {e["ref"]["id"]: e for e in entries(db, clock, owner)}
    assert by_ref[good]["polarity"] == "strength" and by_ref[bad]["polarity"] == "mistake"
    assert f"misconception:{m}" in by_ref[score]["categories"]


def test_note_evidence_has_exact_owner_scoped_destinations(db, clock, owner, other_owner):
    with db.write() as conn:
        good, disputed = note_marks(
            conn,
            owner.owner_id,
            "workspace-a",
            at(1),
            [
                ("good", "resize doubles the table", "Clear."),
                ("mistake", "keys keep order", "No ordering guarantee."),
            ],
        )
        note_marks(
            conn,
            other_owner.owner_id,
            "workspace-b",
            at(1),
            [
                ("good", "another owner's quote", "Private."),
            ],
        )
        conn.execute(
            "INSERT INTO workspaces (id, owner_id, title, created_at, personal)"
            " VALUES ('private-note-workspace', ?, 'Me', ?, 1)",
            (owner.owner_id, at(30)),
        )
        note_marks(
            conn,
            owner.owner_id,
            "private-note-workspace",
            at(1),
            [
                ("good", "personal quote", "Personal."),
            ],
        )
        conn.execute(
            "INSERT INTO disputes (id, owner_id, target_kind, target_id, reason, created_at)"
            " VALUES ('note-dispute', ?, 'review_mark', ?, 'wrong', ?)",
            (owner.owner_id, disputed, at(1)),
        )
        expected = conn.execute(
            "SELECT n.id, n.note_id FROM note_reviews n JOIN review_marks m"
            " ON m.review_id = n.id WHERE m.id = ?",
            (good,),
        ).fetchone()
    found = [e for e in entries(db, clock, owner) if e["source"] == "note_review"]
    assert [e["ref"]["id"] for e in found] == [good]
    assert found[0]["note_id"] == expected["note_id"]
    assert found[0]["review_id"] == expected["id"]
    assert found[0]["item"] == f"n:{expected['id']}"


# The pattern rules


def test_two_flags_on_one_problem_are_not_a_repeat(db, clock, owner):
    with db.write() as conn:
        p = problem(conn, owner.owner_id, 485, "Max Consecutive Ones")
        dsa_session(conn, owner.owner_id, "workspace-a", p, at(1),
                    [flag("no_clarifying"), flag("no_clarifying")])  # fmt: skip
    assert analyse(db, clock, owner)["findings"] == []


def test_a_topic_needs_three_items_before_it_can_look_weak(db, clock, owner):
    with db.write() as conn:
        for n, days in ((1, 1), (2, 2)):
            p = problem(conn, owner.owner_id, n, f"P{n}", ("Sliding Window",))
            dsa_session(conn, owner.owner_id, "workspace-a", p, at(days),
                        [hint("approach", "pointer")])  # fmt: skip
    result = analyse(db, clock, owner)
    assert not [f for f in result["findings"] if f["kind"] == "weak"]
    assert "Sliding Window" in result["thin_topics"]
    with db.write() as conn:
        p = problem(conn, owner.owner_id, 3, "P3", ("Sliding Window",))
        dsa_session(conn, owner.owner_id, "workspace-a", p, at(3), [verdict()])
    weak = [f for f in analyse(db, clock, owner)["findings"] if f["kind"] == "weak"]
    assert [(f["topic"], f["count"], f["items"]) for f in weak] == [("Sliding Window", 2, 3)]


def test_getting_better_compares_with_the_three_weeks_before(db, clock, owner):
    with db.write() as conn:
        for n in range(4):  # 3 of 4 flagged, 25-35 days ago
            p = problem(conn, owner.owner_id, 100 + n, f"Old {n}")
            events = [flag("no_clarifying")] if n < 3 else [verdict()]
            dsa_session(conn, owner.owner_id, "workspace-a", p, at(25 + n), events)
        for n in range(3):  # 0 of 3 now
            p = problem(conn, owner.owner_id, 200 + n, f"New {n}")
            dsa_session(conn, owner.owner_id, "workspace-a", p, at(1 + n), [verdict()])
    better = analyse(db, clock, owner)["better"]
    assert better["category"] in ("dsa:flag:no_clarifying", "habit:clarifying")
    assert better["before"] == [3, 4] and better["now"] == [0, 3]


def test_an_old_untouched_misconception_is_slipping(db, clock, owner):
    with db.write() as conn:
        misconception(conn, owner.owner_id, "workspace-a", "Strings are mutable", opened=at(15))
    slipping = [f for f in analyse(db, clock, owner)["findings"] if f["kind"] == "slipping"]
    assert [f["label"] for f in slipping] == ["Strings are mutable"]


# The morning debrief


def test_the_morning_debrief_praises_quotes_and_plans(db, clock, owner, minutes):
    seed_day(db, owner)
    debriefs = service(db, clock)
    made = debriefs.tick(owner)
    assert made["state"] == "writing" and made["covers_date"] == "2026-10-21"
    assert debriefs.tick(owner) is None  # once a day
    drain(db, clock)
    d = debriefs.today(owner)
    assert d["state"] == "ready" and d["wording"] == "template"
    praise = d["went_well"][0]["text"]
    assert "I reset the count on every zero" in praise and "485" in praise
    assert [n["kind"] for n in d["noticed"]] == ["repeat"]
    assert "2 times, on 2 different problems" in d["noticed"][0]["text"]
    main = d["tasks"][0]
    assert main["main"] and main["kind"] == "resolve" and main["state"] == "planned"
    assert "say the line that causes it" in main["title"]
    action = CoachingService(db, clock).get_action(owner, main["action_id"])
    assert action["state"] == "suggested" and action["created_by"] == "assistant"
    for line in d["went_well"] + d["noticed"]:
        assert not writer.banned(line["text"])


def test_accepted_work_keeps_its_place_and_minutes_are_respected(db, clock, owner, minutes):
    seed_day(db, owner)
    coaching = CoachingService(db, clock)
    with db.read() as conn:
        goal_id = conn.execute("SELECT id FROM goals").fetchone()["id"]
    mine = coaching.create(owner, "workspace-a", ActionDraft(
        kind="commitment", goal_id=goal_id, title="My own plan", reason="mine", minutes=40,
        finish_condition="done", smaller_version=None, origin_message_id=None,
    ), "c1")  # fmt: skip
    minutes[0] = 45
    service(db, clock).tick(owner)
    drain(db, clock)
    d = service(db, clock).today(owner)
    plan = planner(db, clock, 45).get(owner, "workspace-a", "2026-10-22")
    assert mine["id"] in plan.action_ids
    assert sum(i["minutes"] for i in plan.items) <= 45
    assert all(t["state"] in ("planned", "card_only") for t in d["tasks"])


def test_a_zero_minute_day_gets_the_debrief_but_no_tasks(db, clock, owner, minutes):
    seed_day(db, owner)
    minutes[0] = 0
    service(db, clock, 0).tick(owner)
    drain(db, clock)
    d = service(db, clock).today(owner)
    assert d["state"] == "ready" and d["tasks"] == [] and d["went_well"]


def test_a_day_without_practice_gets_nothing(db, clock, owner, minutes):
    debriefs = service(db, clock)
    debriefs.tick(owner)
    drain(db, clock)
    assert debriefs.today(owner) is None
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM debriefs").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_an_empty_yesterday_gets_nothing_even_with_older_practice(db, clock, owner, minutes):
    with db.write() as conn:
        p = problem(conn, owner.owner_id, 485, "Max Consecutive Ones")
        dsa_session(conn, owner.owner_id, "workspace-a", p, at(3), [flag("unjustified_claim")])
    debriefs = service(db, clock)
    assert debriefs.tick(owner) is None
    with db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM debriefs").fetchone()[0] == 0


def test_a_hard_day_is_said_plainly_and_gets_one_task(db, clock, owner, minutes):
    with db.write() as conn:
        for n, days in ((1, 1), (2, 1), (3, 4)):
            p = problem(conn, owner.owner_id, n, f"P{n}")
            dsa_session(conn, owner.owner_id, "workspace-a", p, at(days),
                        [flag("missed_edge_case"), hint("approach", "worked_step")])  # fmt: skip
        goal(conn, owner.owner_id, "workspace-a")
    service(db, clock).tick(owner)
    drain(db, clock)
    d = service(db, clock).today(owner)
    assert d["went_well"] == [] and "hard day" in d["note"]
    assert len(d["tasks"]) == 1


def test_looking_over_today_gives_findings_only_twice_a_day(db, clock, owner, minutes):
    with db.write() as conn:
        p1 = problem(conn, owner.owner_id, 1, "P1")
        p2 = problem(conn, owner.owner_id, 2, "P2")
        dsa_session(conn, owner.owner_id, "workspace-a", p1, at(0, 2), [flag("no_dry_run")])
        dsa_session(conn, owner.owner_id, "workspace-a", p2, at(0, 3), [flag("no_dry_run")])
        goal(conn, owner.owner_id, "workspace-a")
    debriefs = service(db, clock)
    debriefs.run_now(owner)
    drain(db, clock)
    d = debriefs.today(owner)
    assert d["origin"] == "owner" and d["covers_date"] == "2026-10-22"
    assert d["noticed"] and d["tasks"] == []
    debriefs.run_now(owner)
    with pytest.raises(DomainError) as err:
        debriefs.run_now(owner)
    assert err.value.code == "too_many_attempts"


# His controls


def test_not_right_removes_the_line_and_its_records_stop_counting(db, clock, owner, minutes):
    seed_day(db, owner)
    debriefs = service(db, clock)
    debriefs.tick(owner)
    drain(db, clock)
    d = debriefs.today(owner)
    key = d["noticed"][0]["key"]
    after = debriefs.feedback(owner, d["id"], "not_right", key)
    assert after["noticed"] == []
    assert not [f for f in analyse(db, clock, owner)["findings"] if f["key"] == key]


def test_not_now_drops_the_suggestion_and_taps_change_settings(db, clock, owner, minutes):
    seed_day(db, owner)
    debriefs = service(db, clock)
    debriefs.tick(owner)
    drain(db, clock)
    d = debriefs.today(owner)
    task = d["tasks"][0]
    after = debriefs.feedback(owner, d["id"], "not_now", task["key"])
    assert after["tasks"][0]["state"] == "not_now"
    assert CoachingService(db, clock).get_action(owner, task["action_id"])["state"] == "dropped"
    debriefs.feedback(owner, d["id"], "too_harsh")
    debriefs.feedback(owner, d["id"], "too_much")
    assert debriefs.settings(owner)["tone"] == "gentle"
    assert debriefs.settings(owner)["max_tasks"] == 2
    debriefs.feedback(owner, d["id"], "too_soft")
    debriefs.feedback(owner, d["id"], "too_soft")
    assert debriefs.settings(owner)["tone"] == "blunt"
    assert telegram_lines_for(db, clock, owner) == [f"Went well: {d['went_well'][0]['text']}"]


def telegram_lines_for(db, clock, owner):
    with db.read() as conn:
        return telegram_lines(conn, owner, clock)


def test_settings_are_checked_and_off_means_off(db, clock, owner, minutes):
    debriefs = service(db, clock)
    with pytest.raises(DomainError):
        debriefs.update_settings(owner, {"tone": "harsh"})
    with pytest.raises(DomainError):
        debriefs.update_settings(owner, {"max_tasks": 5})
    debriefs.update_settings(owner, {"enabled": False, "write_after": "06:30"})
    assert debriefs.settings(owner)["write_after"] == "06:30"
    seed_day(db, owner)
    assert debriefs.tick(owner) is None


def test_a_finding_shown_three_mornings_with_nothing_new_is_left_out(db, clock, owner, minutes):
    seed_day(db, owner)
    debriefs = service(db, clock)
    debriefs.tick(owner)
    drain(db, clock)
    key = debriefs.today(owner)["noticed"][0]["key"]
    for days in (1, 2):  # two more mornings showed it, with no new records
        clock.advance(days=1)
        with db.write() as conn:
            p = problem(conn, owner.owner_id, 900 + days, f"Fine {days}")
            dsa_session(conn, owner.owner_id, "workspace-a", p, at(-days + 1, 2), [verdict()])
        debriefs.tick(owner)
        drain(db, clock)
        assert key in [n["key"] for n in debriefs.today(owner)["noticed"]]
    clock.advance(days=1)
    with db.write() as conn:
        p = problem(conn, owner.owner_id, 999, "Fine 3")
        dsa_session(conn, owner.owner_id, "workspace-a", p, at(-2, 2), [verdict()])
    debriefs.tick(owner)
    drain(db, clock)
    assert key not in [n["key"] for n in debriefs.today(owner)["noticed"]]


# The model's words


def live(db, clock, owner, *replies):
    set_budget(db, clock, owner)
    model = GatedModel(*[[text(json.dumps(r)), usage(600, 200), DONE] for r in replies], paid=True)
    agent_jobs.configure({"conversation": model, "background": model, "light": model})
    return model


def good_reply(task_key, finding_key):
    return {
        "went_well": [
            {
                "id": "s0",
                "text": "On 485 you explained the reset clearly: “I reset"
                " the count on every zero”.",
            }
        ],  # fmt: skip
        "noticed": [{"id": finding_key, "text": "Twice yesterday a cost came without its reason."}],
        "better": {"id": "", "text": ""},
        "note": "",
        "tasks": [
            {
                "id": task_key,
                "title": "Re-solve 1004 and justify each cost",
                "reason": "Costs came without reasons twice.",
            }
        ],  # fmt: skip
    }


def test_the_model_rewords_within_the_checks(db, clock, owner, minutes):
    seed_day(db, owner)
    debriefs = service(db, clock)
    made = debriefs.tick(owner)
    composed = debriefs.compose(owner, made["id"])
    task_key, finding_key = composed["tasks"][0]["key"], composed["analysis"]["findings"][0]["key"]
    live(db, clock, owner, good_reply(task_key, finding_key))
    drain(db, clock)
    d = debriefs.today(owner)
    assert d["wording"] == "model"
    assert d["went_well"][0]["text"].startswith("On 485 you explained")
    assert d["tasks"][0]["title"] == "Re-solve 1004 and justify each cost"


def test_generic_praise_or_an_invented_quote_keeps_the_template(db, clock, owner, minutes):
    seed_day(db, owner)
    debriefs = service(db, clock)
    made = debriefs.tick(owner)
    composed = debriefs.compose(owner, made["id"])
    task_key, finding_key = composed["tasks"][0]["key"], composed["analysis"]["findings"][0]["key"]
    bad = good_reply(task_key, finding_key)
    bad["went_well"][0]["text"] = "Great job today, keep it up! You said “I am the best”."
    live(db, clock, owner, bad, bad)
    drain(db, clock)
    d = debriefs.today(owner)
    assert d["wording"] == "template" and "plain wording" in d["reason"]


def test_the_checks_name_each_problem():
    inputs = {
        "strengths": {"s0": "iresetthecountoneveryzero"},
        "findings": {"repeat:x": ("repeat", 2), "repeat:y": ("repeat", 1)},
        "better": "",
        "tasks": ["t1", "t2"],
    }
    data = {
        "went_well": [{"id": "s9", "text": "x"}, {"id": "s0", "text": "You did it."}],
        "noticed": [{"id": "repeat:y", "text": "You always skip it."}],
        "better": {"id": "better:z", "text": "z"},
        "note": "",
        "tasks": [{"id": "t2", "title": "a", "reason": "b"}, {"id": "t3", "title": "c",
                                                               "reason": "d"}],
    }  # fmt: skip
    found = writer.problems(data, inputs)
    assert any("not given" in p and "went_well[0]" in p for p in found)
    assert any("must quote" in p for p in found)
    assert any("one record a repeat" in p for p in found)
    assert any("no improvement" in p for p in found)
    assert any("main task" in p for p in found)
    assert any("always" in p for p in found)


def test_evidence_exposes_exact_parent_sessions_without_history_search(
    db, clock, owner, other_owner
):
    with db.write() as conn:
        p = problem(conn, owner.owner_id, 485, "Max Consecutive Ones")
        session_id = dsa_session(
            conn, owner.owner_id, "workspace-a", p, at(1), [flag("no_dry_run")]
        )
        score_id, _ = interview_score(
            conn, owner.owner_id, "workspace-a", at(1), "depth", 1, "my answer"
        )
        interview_id = conn.execute(
            "SELECT session_id FROM interview_scores WHERE id = ?", (score_id,)
        ).fetchone()[0]
    found = entries(db, clock, owner)
    dsa_entry = next(e for e in found if e["ref"]["kind"] == "dsa_event")
    score_entry = next(e for e in found if e["ref"]["id"] == score_id)
    assert dsa_entry["session_id"] == session_id
    assert score_entry["session_id"] == interview_id
    assert not any(
        e["ref"] in [dsa_entry["ref"], score_entry["ref"]] for e in entries(db, clock, other_owner)
    )


def test_exact_evidence_lookup_reads_old_records_and_preserves_owner_and_dispute_scope(
    db, clock, owner, other_owner
):
    with db.write() as conn:
        score, _ = interview_score(
            conn, owner.owner_id, "workspace-a", at(121), "depth", 1, "An old answer"
        )
    debrief = service(db, clock)
    assert not any(e["ref"]["id"] == score for e in debrief.evidence(owner, 90))
    assert debrief.resolve_evidence(owner, "interview_score", score)["quote"] == "An old answer"
    with pytest.raises(DomainError, match="not available"):
        debrief.resolve_evidence(other_owner, "interview_score", score)
    with db.write() as conn:
        conn.execute(
            "INSERT INTO disputes (id, owner_id, target_kind, target_id, reason, created_at) VALUES ('old-score-dispute', ?, 'interview_score', ?, 'wrong', ?)",  # noqa: E501
            (owner.owner_id, score, at(0)),
        )
    with pytest.raises(DomainError, match="not available"):
        debrief.resolve_evidence(owner, "interview_score", score)


def test_history_cursor_fetches_older_pages_without_shifting_on_new_records(
    db, clock, owner, other_owner
):
    d = service(db, clock)
    seed = d.run_now(owner)
    with db.write() as conn:
        original = dict(
            conn.execute("SELECT * FROM debriefs WHERE id = ?", (seed["id"],)).fetchone()
        )
        for revision in range(1, 36):
            item = {
                **original,
                "id": f"page-{revision}",
                "local_date": "2026-09-01",
                "revision": revision,
                "state": "ready",
            }
            conn.execute(
                f"INSERT INTO debriefs ({', '.join(item)}) VALUES ({', '.join('?' for _ in item)})",
                tuple(item.values()),
            )
    first = d.history_page(owner, 30)
    assert len(first["items"]) == 30 and first["next_before"] == "page-6"
    with db.write() as conn:
        item = {
            **original,
            "id": "newer-page",
            "local_date": "2026-09-02",
            "revision": 1,
            "state": "ready",
        }
        conn.execute(
            f"INSERT INTO debriefs ({', '.join(item)}) VALUES ({', '.join('?' for _ in item)})",
            tuple(item.values()),
        )
    second = d.history_page(owner, 30, first["next_before"])
    assert [r["id"] for r in second["items"]] == [f"page-{n}" for n in range(5, 0, -1)]
    assert second["next_before"] is None
    with pytest.raises(DomainError, match="not available"):
        d.history_page(other_owner, 30, first["next_before"])
