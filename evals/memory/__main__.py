"""Memory scenarios (memory research R1): does the right thing reach the right turn, over days?

`python -m evals.memory` plays short multi-day stories on a fake clock in a throwaway data
folder: he says something, the session closes, the memory pass runs, days pass, and a later
turn's context is checked for what must be there and what must not. It calls no model (the
pass runs on its rules) and costs nothing. Each scenario prints pass or what went wrong.

The stories cover what the research found most products get wrong: a stated preference that
must persist, a Me fact that must never reach a learning turn, a dated fact that must expire,
a forgotten fact that must vanish everywhere, a corrected fact whose old wording must go, a
follow-up asked once on its day and never again, and small talk that must change nothing.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

# What he entered himself (companion C1: only the owner certifies his own statement).
OWN = {"origin": "owner", "basis": "owner_statement"}

START = datetime(2026, 11, 2, 5, 0, tzinfo=UTC)  # a Monday, 10:30 in Kolkata


@dataclass
class World:
    app: object
    clock: object
    ctx: object
    study: str
    me: str
    problems: list[str] = field(default_factory=list)

    @property
    def services(self):
        return self.app.state.services

    def session(self, workspace: str, lines: list[tuple[str, str]]) -> None:
        """One study session in `workspace` with these (role, text) messages, then closed and
        its memory pass run."""
        from assistant.usage.service import StudySessions

        services = self.services
        db = services.workspaces.db
        sessions = StudySessions(db, self.clock)
        session_id = sessions.current(self.ctx)
        services.continuity.note_use(self.ctx, workspace)
        role = "mentor" if workspace == self.me else "study"
        thread = services.workspaces.create_thread(
            self.ctx, workspace, "Chat", role, uuid.uuid4().hex
        )["id"]
        now = self.clock.now().isoformat()
        turn = uuid.uuid4().hex
        with db.write() as conn:
            conn.execute(
                "INSERT INTO turns (id, owner_id, thread_id, workspace_id, request_id, role,"
                " state, study_session_id, user_message_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'completed', ?, 'x', ?)",
                (turn, self.ctx.owner_id, thread, workspace, turn, role, session_id, now),
            )
            for i, (who, text) in enumerate(lines):
                conn.execute(
                    "INSERT INTO messages (id, owner_id, thread_id, turn_id, ordinal, role, text,"
                    " state, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'complete', ?)",
                    (uuid.uuid4().hex, self.ctx.owner_id, thread, turn, i, who, text, now),
                )
        sessions.close(self.ctx)
        services.continuity.sweep(self.ctx)
        self.run_jobs()

    def run_jobs(self) -> None:
        from assistant.jobs.handlers import HANDLERS
        from assistant.jobs.worker import run_once

        async def drain() -> None:
            while await run_once(self.services.jobs, HANDLERS, "eval"):
                pass

        asyncio.run(drain())

    def days(self, n: float) -> None:
        self.clock.advance(days=n)

    def context(self, workspace: str, message: str = "hello again") -> str:
        role = "mentor" if workspace == self.me else "study"
        thread = self.services.workspaces.create_thread(
            self.ctx, workspace, "Later", role, uuid.uuid4().hex
        )["id"]
        slow, volatile = self.services.conversations.context_layers(
            self.ctx, workspace, thread, role, message
        )
        return slow + "\n" + volatile

    def has(self, workspace: str, words: str, message: str = "hello again") -> None:
        if words.lower() not in self.context(workspace, message).lower():
            self.problems.append(f"missing {words!r} in a {self._where(workspace)} turn")

    def lacks(self, workspace: str, words: str, message: str = "hello again") -> None:
        if words.lower() in self.context(workspace, message).lower():
            self.problems.append(f"{words!r} wrongly reached a {self._where(workspace)} turn")

    def _where(self, workspace: str) -> str:
        return "Me" if workspace == self.me else "learning"


def stated_preference_persists(w: World) -> None:
    w.session(w.study, [("user", "I prefer short Java examples over long ones.")])
    w.days(3)
    w.has(w.study, "Prefers short Java examples")


def me_fact_stays_in_me(w: World) -> None:
    w.session(w.me, [("user", "Remember that my sister's wedding is on 12 Nov.")])
    for proposal in w.services.memory.proposals(w.ctx):
        w.services.memory.accept_proposal(w.ctx, proposal["id"], uuid.uuid4().hex)
    w.days(1)
    w.has(w.me, "sister's wedding")
    w.lacks(w.study, "wedding")


def dated_fact_expires(w: World) -> None:
    w.services.memory.remember(w.ctx, "fact", "Mock interview on Friday 6 Nov.", [], "m1",
                               **OWN, event_on="2026-11-06",
                               valid_until="2026-11-06")  # fmt: skip
    w.has(w.study, "Mock interview")
    w.days(5)
    w.lacks(w.study, "Mock interview")


def forgotten_fact_vanishes(w: World) -> None:
    made = w.services.memory.remember(w.ctx, "fact", "Works at Initech.", [], "m1",
                                      **OWN)  # fmt: skip
    w.services.memory.forget(w.ctx, made["id"], "f1")
    w.lacks(w.study, "Initech", "where do I work? Initech?")
    from assistant.retrieval.unified import search_all

    found = search_all(w.services, w.ctx, w.study, "Initech")
    if found["memories"]:
        w.problems.append("a forgotten memory came back from search")


def correction_replaces_old_wording(w: World) -> None:
    made = w.services.memory.remember(w.ctx, "fact", "Interview with Acme on 3 Nov.", [], "m1",
                                      **OWN, event_on="2026-11-03")  # fmt: skip
    w.services.memory.supersede(w.ctx, made["id"], "Interview with Acme on 5 Nov.", "s1",
                                event_on="2026-11-05")  # fmt: skip
    w.has(w.study, "Acme on 5 Nov")
    w.lacks(w.study, "Acme on 3 Nov")


def follow_up_asked_once_on_its_day(w: World) -> None:
    db = w.services.workspaces.db
    now = w.clock.now().isoformat()
    with db.write() as conn:
        conn.execute(
            "INSERT INTO follow_ups (id, owner_id, workspace_id, personal, text, due_on, state,"
            " revision, created_at, updated_at) VALUES ('f1', ?, ?, 1, 'How did the dentist"
            " visit go?', '2026-11-04', 'open', 'r', ?, ?)",
            (w.ctx.owner_id, w.me, now, now),
        )
    w.lacks(w.me, "dentist")
    w.days(2)
    w.has(w.me, "dentist")
    with db.write() as conn:
        from assistant.continuity.followups import mark_asked

        mark_asked(conn, ["f1"], w.clock)
    w.lacks(w.me, "dentist")


def small_talk_changes_nothing(w: World) -> None:
    before = len(w.services.memory.list(w.ctx))
    w.session(w.study, [("user", "hi"), ("assistant", "Hello!"), ("user", "ok thanks")])
    if len(w.services.memory.list(w.ctx)) != before:
        w.problems.append("small talk added a memory")


SCENARIOS: list[Callable[[World], None]] = [
    stated_preference_persists,
    me_fact_stays_in_me,
    dated_fact_expires,
    forgotten_fact_vanishes,
    correction_replaces_old_wording,
    follow_up_asked_once_on_its_day,
    small_talk_changes_nothing,
]


def run(scenario: Callable[[World], None]) -> list[str]:
    from assistant.app import create_app
    from assistant.config import Settings
    from assistant.core.clock import FrozenClock
    from assistant.core.contracts import OwnerContext

    with tempfile.TemporaryDirectory() as data_dir:
        clock = FrozenClock(START)
        app = create_app(
            Settings(data_dir=Path(data_dir), allowed_hosts=["testserver"],
                     embeddings_model="off"),
            clock=clock,
        )  # fmt: skip
        services = app.state.services
        owner = services.identity.ensure_local_owner()
        ctx = OwnerContext(owner_id=owner, auth_session_id="eval")
        services.settings.update(ctx, {"timezone": "Asia/Kolkata"}, "tz")
        study = services.workspaces.create(ctx, "Java", "ws")["id"]
        me = services.workspaces.personal_space(ctx, "me")["workspace_id"]
        world = World(app, clock, ctx, study, me)
        scenario(world)
        return world.problems


def main() -> int:
    failed = 0
    for scenario in SCENARIOS:
        problems = run(scenario)
        name = scenario.__name__.replace("_", " ")
        print(f"{'pass' if not problems else 'FAIL'}  {name}")
        for problem in problems:
            print(f"      {problem}")
        failed += bool(problems)
    print(f"{len(SCENARIOS) - failed}/{len(SCENARIOS)} scenarios pass")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
