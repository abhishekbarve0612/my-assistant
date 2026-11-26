"""DSA practice partner: opening LeetCode problems (and every way that fails), the complexity
budget, the answer key's checks, tutor steps and ladders, judgements that must quote the
owner, interview flags, the recap, re-solve dates and habits."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from assistant.agent.policies import OutputRejected, check_output, policy, squash
from assistant.agent.tools import GROUPS, ROLE_TOOLS
from assistant.app import create_app
from assistant.config import Settings
from assistant.core.contracts import DomainError
from assistant.dsa.budget import budget
from assistant.dsa.jobs import _events_text
from assistant.dsa.leetcode import LeetCodeClient, html_to_text, parse_ref
from assistant.dsa.sessions import habit_patterns, help_used

FIXTURES = Path(__file__).parent / "fixtures" / "leetcode"
HEADERS = {"X-Assistant-Request": "1"}


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeLeetCode:
    """Answers like leetcode.com, and counts what was asked."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.mode = "ok"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(f"{request.method} {request.url.path}")
        if self.mode == "down":
            raise httpx.ConnectError("no route", request=request)
        if self.mode == "blocked":
            return httpx.Response(403, html="<html>Just a moment...</html>")
        if self.mode == "challenge":
            return httpx.Response(200, html="<!DOCTYPE html><html>Just a moment...</html>")
        if self.mode == "changed":
            return httpx.Response(200, json={"data": {"problem": {}}})
        if request.url.path == "/api/problems/all/":
            # The live list is JSON labelled as a web page.
            kind = (
                {"content-type": "text/html; charset=utf-8"}
                if self.mode == "html_label"
                else _json()
            )
            return httpx.Response(200, content=fixture("index.json"), headers=kind)
        body = json.loads(request.content)
        slug = body["variables"]["titleSlug"]
        if slug == "max-consecutive-ones":
            return httpx.Response(
                200, content=fixture("max-consecutive-ones.json"), headers=_json()
            )
        if slug == "two-sum":
            data = json.loads(fixture("max-consecutive-ones.json"))
            data["data"]["question"].update(
                questionFrontendId="1", title="Two Sum", titleSlug="two-sum"
            )
            return httpx.Response(200, json=data)
        if slug == "max-consecutive-ones-ii":
            return httpx.Response(200, content=fixture("premium.json"), headers=_json())
        return httpx.Response(200, json={"data": {"question": None}})


def _json() -> dict:
    return {"content-type": "application/json"}


@pytest.fixture
def leetcode():
    return FakeLeetCode()


@pytest.fixture
def app(tmp_path, clock, leetcode):
    made = create_app(Settings(data_dir=tmp_path, allowed_hosts=["testserver"]), clock=clock)
    made.state.services.dsa.problems.client = LeetCodeClient(
        transport=httpx.MockTransport(leetcode)
    )
    return made


@pytest.fixture
def services(app):
    return app.state.services


@pytest.fixture
def ctx(services):
    return services.identity.local_context()


@pytest.fixture
def workspace(services, ctx):
    return services.workspaces.create(ctx, "DSA", "w1")["id"]


def open_(services, ctx, ref):
    return asyncio.run(services.dsa.problems.open(ctx, ref))


def opened(services, ctx, ref="485"):
    result = open_(services, ctx, ref)
    assert result["found"], result
    return result["problem"]


BRIEF = {
    "restatement": "Return the length of the longest run of 1s in a binary array.",
    "key_points": [
        {"id": "k1", "text": "Only 0s and 1s."},
        {"id": "k2", "text": "Return a length, not indexes."},
        {"id": "k3", "text": "An array with no 1s returns 0."},
    ],
    "constraints": [
        {"quote": "1 <= nums.length <= 10^5", "meaning": "a double loop is about 10^10 steps"}
    ],
    "edge_cases": [{"input": "[1,1,0,1,1,1]", "why": "the longest run is at the end"}],
    "brute_force": {"idea": "From each start, count 1s.", "time": "O(n^2)", "space": "O(1)"},
    "approaches": [
        {
            "name": "One pass",
            "idea": "Keep a running count, reset on 0, track the max.",
            "time": "O(n)",
            "space": "O(1)",
            "insight": "A run ends at a 0 or at the end of the array.",
        }
    ],
    "complexity_reasoning": "Each element is visited once and does constant work.",
    "pattern": "single pass with a running counter",
    "pitfalls": ["Updating the max only on a 0 misses a run at the end."],
}


def give_brief(services, ctx, problem_id, brief=BRIEF):
    with services.workspaces.db.write() as conn:
        conn.execute(
            "INSERT INTO dsa_briefs (id, owner_id, problem_id, state, brief_json, created_at)"
            " VALUES (?, ?, ?, 'ready', ?, '2026-10-22T04:30:00')",
            ("b-" + problem_id, ctx.owner_id, problem_id, json.dumps(brief)),
        )


# Reading LeetCode


def test_the_owner_can_name_a_problem_many_ways():
    assert parse_ref("485").number == 485
    assert parse_ref("LeetCode #485").number == 485
    assert parse_ref("lc 485").number == 485
    assert parse_ref("https://leetcode.com/problems/max-consecutive-ones/description/").slug == (
        "max-consecutive-ones"
    )
    assert parse_ref("two sum").name == "two sum"
    assert parse_ref("485. Max Consecutive Ones").number is None  # a title, read by name
    assert parse_ref("485. Max Consecutive Ones").name == "Max Consecutive Ones"


def test_statement_html_keeps_superscripts_examples_and_constraints(services, ctx):
    problem = opened(services, ctx)
    assert problem["label"] == "485. Max Consecutive Ones" and problem["difficulty"] == "Easy"
    assert problem["statement"].startswith("Given a binary array `nums`")
    assert problem["examples"][0] == {
        "input": "nums = [1,1,0,1,1,1]",
        "output": "3",
        "explanation": "The first two digits or the last three digits are consecutive 1s."
        " The maximum number of consecutive 1s is 3.",
    }
    assert problem["constraints"] == ["1 <= nums.length <= 10^5", "nums[i] is either 0 or 1."]
    assert problem["tags"] == ["Array"] and problem["similar"][0]["slug"] == (
        "max-consecutive-ones-ii"
    )
    assert list(problem["starter"]) == ["java"]
    assert "10^5" in html_to_text("<code>1 &lt;= n &lt;= 10<sup>5</sup></code>")


def test_the_budget_is_exact_arithmetic():
    b = budget(["1 <= nums.length <= 10^5", "nums[i] is either 0 or 1."])
    assert b["size"]["n"] == 100_000
    assert (b["fits"], b["too_slow"], b["too_slow_steps"]) == ("O(n log n)", "O(n^2)", "10^10")
    sums = budget(["1 <= nums.length <= 10^5", "-10^9 <= nums[i] <= 10^9"])
    assert any("use long" in n for n in sums["notes"]) and any(
        "negative" in n for n in sums["notes"]
    )
    small = budget(["1 <= n <= 20"])
    assert small["fits"] == "O(2^n)" and small["too_slow"] == "O(n!)"
    grid = budget(["m == grid.length", "1 <= m, n <= 300"])
    assert grid["size"]["n"] == 90_000
    assert budget(["s consists of lowercase letters"])["fits"] is None


def test_a_problem_is_fetched_once_and_then_kept(services, ctx, leetcode):
    first = open_(services, ctx, "485")
    assert first["found"] and not first["cached"]
    assert leetcode.requests == ["GET /api/problems/all/", "POST /graphql"]
    again = open_(services, ctx, "max consecutive ones")
    assert again["cached"] and again["problem"]["id"] == first["problem"]["id"]
    assert open_(services, ctx, "https://leetcode.com/problems/max-consecutive-ones/")["cached"]
    assert len(leetcode.requests) == 2
    assert first["problem"]["brief_state"] == "pending"  # the answer key job is queued


def test_premium_problems_point_to_capture_without_a_fetch(services, ctx, leetcode):
    result = open_(services, ctx, "487")
    assert not result["found"]
    failure = result["failure"]
    assert failure["reason"] == "premium" and "premium" in failure["message"]
    assert [w["way"] for w in failure["ways"]] == ["capture", "paste", "memory"]
    assert failure["url"] == "https://leetcode.com/problems/max-consecutive-ones-ii/"
    assert failure["memory"]["title"] == "Max Consecutive Ones II"
    assert "POST /graphql" not in leetcode.requests


def test_a_premium_link_that_comes_back_empty_is_also_premium(services, ctx):
    result = open_(services, ctx, "https://leetcode.com/problems/max-consecutive-ones-ii/")
    assert result["failure"]["reason"] == "premium"


def test_a_block_backs_off_for_an_hour(services, ctx, leetcode, clock):
    leetcode.mode = "blocked"
    result = open_(services, ctx, "485")
    assert result["failure"]["reason"] == "blocked"
    leetcode.mode = "ok"
    sent = len(leetcode.requests)
    assert open_(services, ctx, "485")["failure"]["reason"] == "blocked"
    assert len(leetcode.requests) == sent  # no request while backing off


def test_json_is_read_whatever_its_label_and_a_bot_page_is_a_block(services, ctx, leetcode):
    leetcode.mode = "html_label"
    assert open_(services, ctx, "485")["found"]
    leetcode.mode = "challenge"
    failure = open_(services, ctx, "1")["failure"]
    assert failure["reason"] == "blocked"
    assert "text/html" in failure["message"]


def test_an_unreachable_leetcode_is_tried_twice_then_offers_retry(services, ctx, leetcode):
    opened(services, ctx, "1")  # the list is saved now
    leetcode.mode = "down"
    result = open_(services, ctx, "485")
    assert result["failure"]["reason"] == "unreachable"
    assert result["failure"]["ways"][0]["way"] == "retry"
    assert leetcode.requests[-2:] == ["POST /graphql", "POST /graphql"]


def test_a_changed_format_fails_closed(services, ctx, leetcode):
    opened(services, ctx, "1")
    leetcode.mode = "changed"
    result = open_(services, ctx, "485")
    assert result["failure"]["reason"] == "changed"
    assert services.dsa.problems.list(ctx)[0]["number"] == 1  # nothing half-read was kept


def test_unknown_numbers_and_names(services, ctx):
    opened(services, ctx, "1")
    assert open_(services, ctx, "9999")["failure"]["reason"] == "not_found"
    missing = open_(services, ctx, "max consecutive one")
    assert missing["failure"]["reason"] == "not_found"
    assert missing["failure"]["suggestions"][0]["number"] == 485


def test_the_daily_limit_and_the_off_switch(services, ctx, leetcode):
    services.dsa.problems.daily_limit = 1
    result = open_(services, ctx, "485")  # the list uses the one request
    assert result["failure"]["reason"] == "limit"
    services.dsa.problems.enabled = False
    assert open_(services, ctx, "1")["failure"]["reason"] == "off"


def test_a_captured_page_becomes_a_problem_with_its_powers_restored(services, ctx, workspace):
    opened(services, ctx, "1")  # the list knows 485's number and title
    text = fixture("captured-485.txt").decode()
    problem_id = services.dsa.problems.captured(
        ctx,
        "https://leetcode.com/problems/max-consecutive-ones/",
        "Max Consecutive Ones - LeetCode",
        text,
    )
    problem = services.dsa.problems.get(ctx, problem_id)
    assert problem["origin"] == "capture" and problem["number"] == 485
    assert problem["statement"].startswith("Given a binary array nums")
    assert "Seen this question" not in problem["statement"]
    assert problem["constraints"] == ["1 <= nums.length <= 105", "nums[i] is either 0 or 1."]
    assert problem["budget"]["size"]["n"] == 100_000 and problem["budget"]["assumed"]
    assert services.dsa.problems.captured(ctx, "https://example.com/x", "x", text) is None


def test_memory_fallback_takes_the_title_from_the_saved_list(services, ctx):
    opened(services, ctx, "1")
    problem = services.dsa.problems.from_memory(ctx, title="whatever", number=485)
    assert problem["origin"] == "memory" and problem["title"] == "Max Consecutive Ones"
    assert "memory" in problem["statement"]
    # A real fetch later turns the stand-in into the real problem.
    fetched = open_(services, ctx, "485")["problem"]
    assert fetched["origin"] == "leetcode" and fetched["id"] == problem["id"]


# The answer key


def test_the_answer_key_must_quote_constraints_from_the_problem():
    p = policy("dsa_brief")
    text = squash("Given a binary array ... 1 <= nums.length <= 10^5 nums[i] is either 0 or 1.")
    assert check_output(p, BRIEF, {"text": text, "memory": False}) is BRIEF
    made_up = {**BRIEF, "constraints": [{"quote": "1 <= n <= 10^9", "meaning": "big"}]}
    with pytest.raises(OutputRejected):
        check_output(p, made_up, {"text": text, "memory": False})
    with pytest.raises(OutputRejected):
        check_output(p, BRIEF, {"text": text, "memory": True})
    renumbered = {**BRIEF, "key_points": [{"id": "k2", "text": "x"}]}
    with pytest.raises(OutputRejected):
        check_output(p, renumbered, {"text": text, "memory": False})


def test_without_a_model_the_answer_key_job_records_no_model(services, ctx):
    from v3_support import run_jobs

    problem = opened(services, ctx)
    run_jobs(services)
    assert services.dsa.problems.get(ctx, problem["id"])["brief_state"] == "no_model"


# Tutor sessions


def tutor(services, ctx, workspace, **extra):
    problem = opened(services, ctx)
    give_brief(services, ctx, problem["id"])
    return services.dsa.sessions.start(ctx, workspace, problem["id"], request_id="t1", **extra)


def test_a_tutor_session_has_its_thread_steps_and_private_answer_key(services, ctx, workspace):
    from assistant.agent.context import ContextPacker

    session = tutor(services, ctx, workspace)
    assert session["mode"] == "tutor" and session["step"] == 1
    assert session["steps"][0]["state"] == "current" and len(session["steps"]) == 11
    assert session["brief"] is None  # hidden until the end
    with services.workspaces.db.read() as conn:
        role = conn.execute(
            "SELECT role FROM threads WHERE id = ?", (session["thread_id"],)
        ).fetchone()["role"]
    assert role == "dsa_tutor"
    _, volatile = ContextPacker(services)(ctx, workspace, session["thread_id"], "dsa_tutor", "hi")
    assert "DSA practice: 485. Max Consecutive Ones (Easy)" in volatile
    assert "Too slow: O(n^2) (10^10 steps)" in volatile
    assert "Current step: 1 of 11, Read." in volatile
    assert "k3: An array with no 1s returns 0." in volatile and "private" in volatile
    assert "Plan for today" not in volatile  # the day's plan stays out of practice


def test_steps_move_in_order_and_missed_key_points_must_exist(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    t = session["thread_id"]
    with pytest.raises(DomainError, match="current step is 1"):
        s.mark_step(ctx, t, "constraints", "done", [])
    s.mark_step(ctx, t, "read", "done", [])
    with pytest.raises(DomainError, match="Unknown key point"):
        s.mark_step(ctx, t, "key_points", "done", ["k9"])
    s.mark_step(ctx, t, "key_points", "done", ["k3"])
    s.mark_step(ctx, t, "constraints", "skipped", [])
    states = {x["key"]: x["state"] for x in s.get(ctx, session["id"])["steps"]}
    assert states["constraints"] == "skipped" and states["examples"] == "current"
    s.mark_step(ctx, t, "constraints", "back", [])
    states = {x["key"]: x["state"] for x in s.get(ctx, session["id"])["steps"]}
    assert states["constraints"] == "current"


def test_pen_and_paper_renames_the_code_steps(services, ctx, workspace):
    session = tutor(services, ctx, workspace, pen_paper=True)
    titles = [x["title"] for x in session["steps"]]
    assert "Plan, then write it out" in titles and "Trace it and break it" in titles


def test_hint_ladders_count_toward_needing_help(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    t = session["thread_id"]
    with pytest.raises(DomainError):
        s.record_hint(ctx, t, "approach", "case_where", "")
    s.record_hint(ctx, t, "approach", "nudge", "")
    s.record_hint(ctx, t, "break_it", "case_kind", "")
    with services.workspaces.db.read() as conn:
        from assistant.dsa.sessions import _events

        used = help_used(_events(conn, session["id"]))
    assert used["strongest"] == {"approach": "nudge", "break_it": "case_kind"}
    assert used["needed_help"] is False
    s.record_hint(ctx, t, "break_it", "case_where", "")
    with services.workspaces.db.read() as conn:
        assert help_used(_events(conn, session["id"]))["needed_help"] is True


def test_statement_help_is_separate_from_algorithm_hints(services, ctx, workspace):
    sessions = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    thread_id = session["thread_id"]

    with pytest.raises(DomainError, match="statement help"):
        sessions.record_hint(
            ctx, thread_id, "approach", "pointer", "Lower bound", statement_action="clarification"
        )
    sessions.record_hint(
        ctx, thread_id, "approach", "question", "Can a streak cross a zero?",
        statement_action="scope_check",
    )  # fmt: skip
    sessions.record_hint(
        ctx, thread_id, "approach", "question", "The 1s must be adjacent in the input.",
        statement_action="clarification",
    )  # fmt: skip

    events = sessions.get(ctx, session["id"])["events"]
    assert help_used(events) == {"strongest": {}, "hints": 0, "flags": 0, "needed_help": False}
    assert "scope check: Can a streak cross a zero?" in sessions.context_block(ctx, thread_id)
    assert "statement clarification: The 1s must be adjacent in the input." in _events_text(events)

    sessions.record_hint(ctx, thread_id, "approach", "worked_step", "A zero resets the run count.")
    events = sessions.get(ctx, session["id"])["events"]
    assert help_used(events)["strongest"] == {"approach": "worked_step"}
    assert help_used(events)["needed_help"] is True
    assert "hint approach worked_step: A zero resets the run count." in _events_text(events)


def test_judgements_must_quote_the_owner(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    with pytest.raises(DomainError, match="own words"):
        s.record_check(ctx, session["thread_id"], "reasoning", "shaky", "each element once", "")
    s.add_note(ctx, session["id"], "It's O(n) because there's one loop.")
    s.record_check(
        ctx, session["thread_id"], "reasoning", "shaky", "O(n) because there's one loop",
        "Right answer, wrong reason.",
    )  # fmt: skip
    _, volatile = __import__("assistant.agent.context", fromlist=["ContextPacker"]).ContextPacker(
        services
    )(ctx, workspace, session["thread_id"], "dsa_tutor", "hi")
    assert "Judged so far: reasoning shaky" in volatile
    assert "It's O(n) because there's one loop." in volatile  # their notes are in view


def test_suggested_cases_and_what_the_owner_found(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    made = s.suggest_case(
        ctx, session["thread_id"], case_input="[1,0,1,1]", code_output="1", correct_output="2",
        why="the run at the end",
    )  # fmt: skip
    assert made["case_id"] == "c1" and "custom testcase" in made["note"]
    s.report_case(ctx, session["id"], "c1", "failed", "1")
    case = s.get(ctx, session["id"])["cases"][0]
    assert case["result"] == "failed" and case["correct_output"] == "2"
    with pytest.raises(DomainError):
        s.report_case(ctx, session["id"], "c9", "passed")


def test_flags_are_for_interviews(services, ctx, workspace):
    session = tutor(services, ctx, workspace)
    with pytest.raises(DomainError, match="interview"):
        services.dsa.sessions.raise_flag(ctx, session["thread_id"], "jumped_to_code", "x")


def test_an_ended_session_refuses_messages_and_queues_the_recap(services, ctx, workspace):
    from v3_support import run_jobs

    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    s.add_note(ctx, session["id"], "Return a length.")
    s.mark_step(ctx, session["thread_id"], "read", "done", [])
    s.record_check(ctx, session["thread_id"], "solution", "sound", "Return a length", "ok")
    ended = s.end(ctx, session["id"], "e1")
    assert ended["state"] == "ended" and ended["recap_state"] == "pending"
    assert ended["brief"]["pattern"] == "single pass with a running counter"  # shown now
    with pytest.raises(DomainError):
        s.before_turn(ctx, {"id": session["thread_id"], "role": "dsa_tutor"})
    run_jobs(services)
    recap = s.get(ctx, session["id"])
    assert recap["recap_state"] == "no_model"
    assert recap["recap"]["marks"]["solution"]["verdict"] == "good"
    assert recap["recap"]["marks"]["reasoning"]["verdict"] == "not_reached"
    log = s.log(ctx)[0]
    assert log["label"] == "485. Max Consecutive Ones" and log["steps_reached"] == 1


def test_needing_help_brings_the_problem_back_on_a_schedule(services, ctx, workspace, clock):
    from datetime import timedelta

    from assistant.dsa.sessions import revisits_due

    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    s.record_hint(ctx, session["thread_id"], "approach", "pointer", "")
    s.end(ctx, session["id"], "e1")
    with services.workspaces.db.read() as conn:
        assert revisits_due(conn, ctx, clock.now().date()) == []
        due = revisits_due(conn, ctx, clock.now().date() + timedelta(days=3))
    assert due[0]["label"] == "485. Max Consecutive Ones" and due[0]["interval_days"] == 3
    clock.advance(days=3)
    again = s.start(ctx, workspace, session["problem"]["id"], request_id="t2")
    s.end(ctx, again["id"], "e2")  # solved without help: FSRS spaces the next re-solve
    with services.workspaces.db.read() as conn:
        row = conn.execute("SELECT stage, due_on, interval_days FROM dsa_revisits").fetchone()
    assert row["stage"] == 1 and row["interval_days"] == 3
    clock.advance(days=3)
    third = s.start(ctx, workspace, session["problem"]["id"], request_id="t3")
    s.end(ctx, third["id"], "e3")  # clean again, after a longer gap: much further out
    with services.workspaces.db.read() as conn:
        row = conn.execute("SELECT stage, interval_days, state FROM dsa_revisits").fetchone()
    assert row["stage"] == 2 and row["interval_days"] > 3 and row["state"] == "active"


def test_habits_show_after_two_sessions(services, ctx, workspace):
    s = services.dsa.sessions
    problem = opened(services, ctx)
    give_brief(services, ctx, problem["id"])
    for i in range(2):
        session = s.start(ctx, workspace, problem["id"], request_id=f"h{i}")
        for step in ("read", "key_points"):
            s.mark_step(ctx, session["thread_id"], step, "done", [])
        s.mark_step(ctx, session["thread_id"], "constraints", "skipped", [])
        s.end(ctx, session["id"], f"he{i}")
    with services.workspaces.db.read() as conn:
        habits = habit_patterns(conn, ctx)
    assert habits[0]["text"] == "skipped the constraints step in 2 of the last 2 sessions"


# Interview sessions


def interview(services, ctx, workspace, style="live"):
    problem = opened(services, ctx)
    give_brief(services, ctx, problem["id"])
    return services.dsa.sessions.start(
        ctx, workspace, problem["id"], mode="interview", style=style, request_id="i1"
    )


def test_an_interview_runs_on_the_existing_interview_session(services, ctx, workspace):
    from assistant.agent.context import ContextPacker

    session = interview(services, ctx, workspace)
    assert session["interview"]["state"] == "running" and session["interview"]["kind"] == "dsa"
    assert session["interview"]["timebox_minutes"] == 25  # Easy
    _, volatile = ContextPacker(services)(ctx, workspace, session["thread_id"], "interviewer", "hi")
    assert "Mode: interview, live style." in volatile and "LeetCode 485." in volatile
    assert "Answer key" in volatile and "Current step" not in volatile
    # The same problem reuses its bank question.
    again = services.dsa.sessions.start(
        ctx, workspace, session["problem"]["id"], mode="interview", request_id="i2"
    )
    assert again["interview"]["question"]["id"] == session["interview"]["question"]["id"]


def test_live_flags_show_at_once_and_real_ones_wait(services, ctx, workspace):
    s = services.dsa.sessions
    live = interview(services, ctx, workspace)
    s.raise_flag(ctx, live["thread_id"], "jumped_to_code", "State the approach first.")
    assert [f["category"] for f in s.get(ctx, live["id"])["flags"]] == ["jumped_to_code"]
    problem_id = live["problem"]["id"]
    real = s.start(ctx, workspace, problem_id, mode="interview", style="real", request_id="r1")
    said = s.raise_flag(ctx, real["thread_id"], "no_dry_run", "Didn't trace it.")
    assert "Say nothing" in said["note"]
    assert s.get(ctx, real["id"])["flags"] == []
    assert [f["category"] for f in s.end(ctx, real["id"], "re")["flags"]] == ["no_dry_run"]
    with pytest.raises(DomainError):
        s.raise_flag(ctx, live["thread_id"], "made_up", "x")


def test_practice_interviews_score_reasoning_too(services, ctx, workspace):
    from assistant.interview.feedback import dimensions

    session = interview(services, ctx, workspace)
    with services.workspaces.db.read() as conn:
        row = conn.execute(
            "SELECT * FROM interview_sessions WHERE id = ?", (session["interview_session_id"],)
        ).fetchone()
        assert dimensions(conn, row)[-1] == "reasoning"


# Tools and routes


def test_role_tools():
    assert {"mark_step", "record_hint", "record_check"} <= ROLE_TOOLS["dsa_tutor"]
    assert "search_web" not in ROLE_TOOLS["dsa_tutor"]
    assert {"raise_flag", "suggest_case"} <= ROLE_TOOLS["interviewer"]
    assert {"open_problem", "start_practice"} <= set(GROUPS["practice"][1])


def test_the_open_problem_tool_explains_a_failure(services, ctx, workspace):
    from assistant.agent.tools import default_registry

    registry = default_registry(services)
    result = asyncio.run(
        registry.execute(ctx, workspace, "c1", "open_problem", {"ref": "487"}, role="study")
    )
    assert result["ok"] and result["result"]["reason"] == "premium"
    assert result["result"]["ways_forward"][0].startswith("Open the problem in Chrome")


def test_routes_cover_a_session_end_to_end(app, services, ctx, workspace):
    with TestClient(app) as client:
        made = client.post("/api/v1/dsa/problems/open", json={"ref": "485"}, headers=HEADERS)
        assert made.status_code == 200 and made.json()["found"]
        problem_id = made.json()["problem"]["id"]
        failed = client.post("/api/v1/dsa/problems/open", json={"ref": "487"}, headers=HEADERS)
        assert failed.json()["failure"]["reason"] == "premium"
        pasted = client.post(
            "/api/v1/dsa/problems/paste",
            json={"text": fixture("captured-485.txt").decode(), "title": "My copy"},
            headers=HEADERS,
        )
        assert pasted.status_code == 201
        start = client.post(
            "/api/v1/dsa/sessions",
            json={"workspace_id": workspace, "problem_id": problem_id, "request_id": "s1"},
            headers=HEADERS,
        )
        assert start.status_code == 201
        sid = start.json()["id"]
        thread = start.json()["thread_id"]
        assert client.get(f"/api/v1/dsa/threads/{thread}/session").json()["id"] == sid
        client.post(f"/api/v1/dsa/sessions/{sid}/notes", json={"text": "binary"}, headers=HEADERS)
        code = client.post(
            f"/api/v1/dsa/sessions/{sid}/code",
            json={"code": "class Solution {}", "verdict": "wrong_answer", "failing_input": "[1]"},
            headers=HEADERS,
        )
        assert [e["kind"] for e in code.json()["events"]] == ["note", "code", "verdict"]
        step = client.post(
            f"/api/v1/dsa/sessions/{sid}/step",
            json={
                "action": "skip",
                "expected_step": 1,
                "expected_event_id": code.json()["events"][-1]["id"],
                "request_id": "skip-read",
            },
            headers=HEADERS,
        )
        assert step.json()["step"] == 2
        ended = client.post(
            f"/api/v1/dsa/sessions/{sid}/end", json={"request_id": "e"}, headers=HEADERS
        )
        assert ended.json()["state"] == "ended"
        assert client.get("/api/v1/dsa/log").json()["items"][0]["verdict"] == "wrong_answer"
        assert client.get("/api/v1/dsa/habits").json() == {"items": []}
        assert client.get("/api/v1/dsa/revisits").json() == {"items": []}
        late = client.post(f"/api/v1/dsa/sessions/{sid}/notes", json={"text": "x"}, headers=HEADERS)
        assert late.status_code == 409


def test_ai_code_review_uses_the_submitted_snapshot_and_saves_predictions(
    app, services, ctx, workspace, clock
):
    from assistant.agent import jobs as agent_jobs
    from v3_support import live, prompt_of, run_jobs

    session = tutor(services, ctx, workspace, language="typescript")
    run_jobs(services)
    review = {
        "verdict": "issues_found",
        "summary": "The function returns a constant length.",
        "clue": "boundary",
        "time": "O(1)",
        "space": "O(1)",
        "issues": [{"line": 8, "kind": "logic", "detail": "Returns one on every input."}],
        "cases": [
            {"example": i, "input": e["input"], "expected": e["output"], "predicted": "1",
             "outcome": "mismatch", "why": "The function returns a constant."}
            for i, e in enumerate(session["problem"]["examples"], 1)
        ] + [{
            "example": 0, "input": "[1,1]", "expected": "2", "predicted": "1",
            "outcome": "mismatch", "why": "The input has two consecutive ones.",
        }],
    }  # fmt: skip
    model = live(app, clock, ctx, agent_jobs, review, {
        "verdict": "counterexample",
        "feedback": "A run of four should return four. Your code returns one.",
    })  # fmt: skip
    sid = session["id"]
    code = "function solve(nums: number[]): number { return 1; }\n"
    latest = f"/api/v1/dsa/sessions/{sid}/code-review"
    with TestClient(app) as client:
        assert client.get(latest).json() == {"review": None}
        payload = {"code": code, "request_id": "review-first"}
        started = client.post(latest, json=payload, headers=HEADERS)
        assert started.status_code == 202
        queued = started.json()["review"]
        assert queued["state"] == "queued" and queued["code"] == code
        replayed = client.post(latest, json=payload, headers=HEADERS)
        assert replayed.json()["review"]["id"] == queued["id"]
        conflict = client.post(latest, json={**payload, "code": "return 2;"}, headers=HEADERS)
        assert conflict.status_code == 409
        services.dsa.sessions.add_code(ctx, sid, code="function nextDraft() {}")
        run_jobs(services)
        result = client.get(latest).json()["review"]
        assert result["report"] is None and result["code"] == code
        assert result["guided"]["has_case"] and result["guided"]["input"] is None
        assert result["guided"]["clue"] is None and result["guided"]["trace"] is None
        session_events = client.get(f"/api/v1/dsa/sessions/{sid}").json()["events"]
        assert all("ai_review" not in e["data"] for e in session_events)
        reveal = f"{latest}/{queued['id']}/reveal"
        guess = f"{latest}/{queued['id']}/guess"
        out_of_order = client.post(reveal, json={"level": 2, "request_id": "skip"}, headers=HEADERS)
        assert out_of_order.status_code == 409
        guessed = client.post(guess, json={
            "answer": "Try [1,1,1,1], expected 4.", "request_id": "first-guess",
        }, headers=HEADERS)  # fmt: skip
        assert guessed.status_code == 202
        first_guess = guessed.json()["review"]["guided"]["guesses"][0]
        assert first_guess["level"] == 0 and first_guess["state"] == "queued"
        shown = client.post(reveal, json={"level": 1, "request_id": "clue"}, headers=HEADERS)
        guided = shown.json()["review"]["guided"]
        assert guided["clue"] and guided["input"] is None and guided["trace"] is None
        run_jobs(services)
        result = client.get(latest).json()["review"]
        judged = result["guided"]["guesses"][0]
        assert judged["verdict"] == "counterexample" and judged["level"] == 0
        assert result["guided"]["input"] is None
        shown_input = client.post(reveal, json={"level": 2, "request_id": "input"}, headers=HEADERS)
        stage_two = shown_input.json()["review"]["guided"]
        assert stage_two["input"] == review["cases"][0]["input"] and stage_two["trace"] is None
        traced = client.post(reveal, json={"level": 3, "request_id": "trace"}, headers=HEADERS)
        stage_three = traced.json()["review"]
        assert stage_three["guided"]["trace"]["expected"] == review["cases"][0]["expected"]
        assert stage_three["report"] is None
        messages = client.get(f"/api/v1/threads/{session['thread_id']}/messages").json()["items"]
        assert len(messages) == 2 and code in messages[0]["text"]
        assert "Try [1,1,1,1]" in messages[1]["text"]
        full = client.post(reveal, json={"level": 4, "request_id": "full"}, headers=HEADERS)
        assert full.json()["review"]["report"] == {
            **review,
            "issues": [{**review["issues"][0], "line": 0}],
        }
    assert len(model.requests) == 2
    submitted = json.loads(prompt_of(model))
    assert submitted["code"] == code and submitted["language"] == "typescript"
    assert "Max Consecutive Ones" in submitted["problem"]
    assert not model.requests[0].tools
    assert "[1,1,1,1]" in prompt_of(model, 1)
    assert "The input has two consecutive ones." not in prompt_of(model, 1)
    assert services.jobs.get(ctx, queued["id"]).result == {"state": "ready"}
    events = services.dsa.sessions.get(ctx, sid)["events"]
    assert [e["kind"] for e in events] == ["code", "code"]
    assert events[0]["data"]["ai_reveal"] == 4


def test_ai_review_keeps_the_submission_available_after_a_timeout(app, services, ctx, workspace):
    from v3_support import run_jobs

    session = tutor(services, ctx, workspace)
    run_jobs(services)
    endpoint = f"/api/v1/dsa/sessions/{session['id']}/code-review"
    code = "class Solution {}"
    with TestClient(app) as client:
        queued = client.post(endpoint, json={"code": code, "request_id": "first"}, headers=HEADERS)
        assert queued.status_code == 202
        review_id = queued.json()["review"]["id"]
        job = services.jobs.claim("review-worker")
        assert job.id == review_id
        services.jobs.mark_dispatch(job.id, "review-worker", None)
        services.jobs.fail(job, "review-worker", "timed out", retryable=True, code="timeout")

        failed = client.get(endpoint).json()["review"]
        assert failed["code"] == code
        assert failed["report"] is None
        assert failed["message"] == (
            "The AI review timed out. Your code is saved. Submit again to retry."
        )

        retried = client.post(endpoint, json={"code": code, "request_id": "retry"}, headers=HEADERS)
        assert retried.status_code == 202
        assert retried.json()["review"]["id"] != review_id


def test_generates_an_empty_java_starter_from_a_pasted_statement(
    app, services, ctx, workspace, clock
):
    from assistant.agent import jobs as agent_jobs
    from assistant.dsa.starter import render_signature
    from v3_support import live, run_jobs

    problem = services.dsa.problems.paste(ctx, "Given an array, return its sum.", title="Sum")
    session = services.dsa.sessions.start(
        ctx, workspace, problem["id"], request_id="starter-session"
    )
    run_jobs(services)
    signature = {
        "method": "sum",
        "returns": "int",
        "parameters": [{"name": "nums", "type": "int[]"}],
    }
    model = live(app, clock, ctx, agent_jobs, signature)
    with TestClient(app) as client:
        url = f"/api/v1/dsa/sessions/{session['id']}/starter-code"
        started = client.post(url, json={"request_id": "prepare-starter"}, headers=HEADERS)
        assert started.status_code == 202
        run_jobs(services)
        starter = client.get(url).json()["starter"]
        assert starter["origin"] == "generated" and starter["state"] == "succeeded"
        assert "public int sum(int[] nums)" in starter["code"]
        assert "// Write your solution here." in starter["code"]
        assert "return" not in starter["code"]
    assert len(model.requests) == 1
    with pytest.raises(ValueError, match="invalid"):
        render_signature("java", {**signature, "returns": "int; return 42"})


def test_ai_code_review_refuses_timed_interviews(app, services, ctx, workspace):
    session = interview(services, ctx, workspace, style="real")
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/dsa/sessions/{session['id']}/code-review",
            json={"code": "class Solution {}", "request_id": "review-interview"},
            headers=HEADERS,
        )
    assert response.status_code == 409
    assert services.dsa.sessions.get(ctx, session["id"])["events"] == []


def test_owner_skip_requires_current_step_and_replays_one_receipt(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    last = max((e["id"] for e in session["events"]), default=0)
    payload = {"expected_step": 1, "expected_event_id": last, "request_id": "owner-skip-1"}
    with pytest.raises(DomainError, match="Refresh practice"):
        s.move(ctx, session["id"], "skip")
    first = s.move(ctx, session["id"], "skip", **payload)
    assert first["step"] == 2
    assert len([e for e in first["events"] if e["kind"] == "skip"]) == 1
    again = s.move(ctx, session["id"], "skip", **payload)
    assert again["step"] == 2
    assert len([e for e in again["events"] if e["kind"] == "skip"]) == 1
    with pytest.raises(DomainError, match="request ID"):
        s.move(
            ctx,
            session["id"],
            "skip",
            expected_step=2,
            expected_event_id=last,
            request_id="owner-skip-1",
        )


def test_owner_skip_rejects_stale_step_and_new_events_without_advancing(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    last = max((e["id"] for e in session["events"]), default=0)
    s.add_note(ctx, session["id"], "Written on another device")
    with pytest.raises(DomainError, match="changed"):
        s.move(
            ctx,
            session["id"],
            "skip",
            expected_step=1,
            expected_event_id=last,
            request_id="stale-note",
        )
    current = s.get(ctx, session["id"])
    assert current["step"] == 1
    assert not any(e["kind"] == "skip" for e in current["events"])
    s.mark_step(ctx, session["thread_id"], "read", "done", [])
    with pytest.raises(DomainError, match="changed"):
        s.move(
            ctx,
            session["id"],
            "skip",
            expected_step=1,
            expected_event_id=last,
            request_id="stale-step",
        )
    assert s.get(ctx, session["id"])["step"] == 2


def test_owner_skip_refuses_a_running_reply_and_an_ended_session(services, ctx, workspace):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    last = max((e["id"] for e in session["events"]), default=0)
    with s.db.write() as conn:
        conn.execute(
            "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role, state, user_message_id, created_at) VALUES ('busy-skip', ?, ?, ?, 'busy-skip', 'dsa_tutor', 'running', 'owner-message', ?)",  # noqa: E501
            (ctx.owner_id, session["thread_id"], workspace, s.clock.now().isoformat()),
        )
    with pytest.raises(DomainError, match="still running"):
        s.move(
            ctx,
            session["id"],
            "skip",
            expected_step=1,
            expected_event_id=last,
            request_id="while-busy",
        )
    with s.db.write() as conn:
        conn.execute("UPDATE turns SET state = 'stopped' WHERE id = 'busy-skip'")
    s.end(ctx, session["id"], "end-skip-test")
    with pytest.raises(DomainError, match="ended"):
        s.move(
            ctx,
            session["id"],
            "skip",
            expected_step=1,
            expected_event_id=last,
            request_id="after-end",
        )


def test_owner_cannot_skip_an_already_recorded_final_step(services, ctx, workspace):
    from assistant.dsa.sessions import STEP_KEYS

    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    for key in STEP_KEYS:
        s.mark_step(ctx, session["thread_id"], key, "done", [])
    current = s.get(ctx, session["id"])
    assert current["controls"]["skip_available"] is False
    with pytest.raises(DomainError, match="already recorded"):
        s.move(
            ctx,
            session["id"],
            "skip",
            expected_step=11,
            expected_event_id=current["events"][-1]["id"],
            request_id="already-done",
        )


@pytest.mark.parametrize("kind", ["note", "code", "case"])
def test_owner_appends_have_atomic_receipts_and_reject_changed_retries(
    services, ctx, workspace, kind
):
    s = services.dsa.sessions
    session = tutor(services, ctx, workspace)
    if kind == "case":
        s.suggest_case(
            ctx,
            session["thread_id"],
            case_input="[1]",
            code_output="0",
            correct_output="1",
            why="one value",
        )

    def record(value):
        if kind == "note":
            return s.add_note(ctx, session["id"], value, request_id="same-owner-write")
        if kind == "code":
            return s.add_code(
                ctx,
                session["id"],
                code=value,
                verdict="wrong_answer",
                request_id="same-owner-write",
            )
        return s.report_case(
            ctx, session["id"], "c1", "failed", value, request_id="same-owner-write"
        )

    first = record("original")
    again = record("original")
    assert again["events"] == first["events"]
    assert any(e["data"].get("request_id") == "same-owner-write" for e in first["events"])
    with pytest.raises(DomainError, match="request ID"):
        record("changed input")
    s.end(ctx, session["id"], "end-after-receipt")
    assert record("original")["state"] == "ended"
    assert len(s.get(ctx, session["id"])["events"]) == len(first["events"]) + 1


def test_switching_a_dsa_interview_updates_both_lifecycles_once(services, ctx, workspace):
    s = services.dsa.sessions
    session = interview(services, ctx, workspace, style="real")
    before = session["thread_id"]
    s.interviews.switch_to_tutoring(ctx, session["interview_session_id"], "switch-dsa-tutor")
    updated = s.get(ctx, session["id"])
    assert updated["mode"] == "tutor" and updated["state"] == "active"
    assert updated["thread_id"] == before and updated["step"] == 1
    assert updated["interview"]["state"] == "switched_to_tutoring"
    with s.db.read() as conn:
        assert (
            conn.execute("SELECT role FROM threads WHERE id = ?", (before,)).fetchone()[0]
            == "dsa_tutor"
        )
    assert (
        len(
            [
                e
                for e in updated["events"]
                if e["kind"] == "back" and e["data"].get("transition") == "interview_to_tutor"
            ]
        )
        == 1
    )
    s.interviews.switch_to_tutoring(ctx, session["interview_session_id"], "switch-dsa-tutor")
    assert (
        len(
            [
                e
                for e in s.get(ctx, session["id"])["events"]
                if e["kind"] == "back" and e["data"].get("transition") == "interview_to_tutor"
            ]
        )
        == 1
    )
    assert s.get(ctx, session["id"])["brief"] is None


def test_revisit_schedule_uses_owner_day_at_a_utc_date_boundary(services, ctx, workspace, clock):
    from datetime import UTC, datetime

    clock.set(datetime(2026, 10, 25, 1, 0, tzinfo=UTC))
    s = services.dsa.sessions
    with s.db.write() as conn:
        conn.execute(
            "UPDATE owners SET timezone = 'America/Los_Angeles' WHERE id = ?", (ctx.owner_id,)
        )
    session = tutor(services, ctx, workspace)
    s.record_hint(ctx, session["thread_id"], "approach", "pointer", "")
    s.end(ctx, session["id"], "owner-day-end")
    with s.db.read() as conn:
        assert (
            conn.execute(
                "SELECT due_on FROM dsa_revisits WHERE owner_id = ?", (ctx.owner_id,)
            ).fetchone()[0]
            == "2026-10-27"
        )
