"""Letters: write it down, send it, get a considered reply (letters design, revision 2).

The rules this service keeps:
- Writing never calls a model. Drafts are saved as he types; a sent letter clears only the
  exact draft revision it was sent from, so words typed after Send survive.
- One stable request ID per send: a retried send returns the same letter, never a second.
- One reply at a time per letter. While one is being written, he can draft the next.
- His words are never edited. A correction is a new reply.
- A letter that matches the crisis check gets the care reply at once, with no model call.
- Wrapping up only files the exchange; tasks he accepted keep their own life.
- Reading, opening, wrapping up, and listing never queue model work.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from assistant.agent import care
from assistant.coaching.models import ActionDraft
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.jobs.service import JobService, queue_in
from assistant.letters import follow_through
from assistant.letters.reply import ALL_KINDS

REPLY_JOB = "letters.reply"
MAX_LETTER_CHARS = 20_000
MAX_SUBJECT = 80
MAX_ACTIVE_CORRESPONDENTS = 8
SCRATCHPAD = "scratchpad"
SIGNALS = ("helped", "not_that", "too_harsh", "too_soft")
EXPERIMENTS_GOAL = "Small experiments from letters"
# Read aloud (step 3): each correspondent keeps one Kokoro voice, given in turn so voices
# differ across the cast. English voices, because replies to Hinglish stay in Latin letters.
LETTER_VOICES = ("bm_george", "af_heart", "am_michael", "bf_emma", "af_bella")
VOICE_ID = re.compile(r"^[a-z0-9_]{1,64}$")
# "Sleep on it": the reply is written at this local hour the next morning.
MORNING = time(7, 0)


def _now(clock: Clock) -> str:
    return stamp(clock.now())


def excerpt(body: str, limit: int = 60) -> str:
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    first = " ".join(first.split())
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


class Letters:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        jobs: JobService,
        *,
        settings=None,
        workspaces=None,
        coaching=None,
        study_sessions=None,
        habits=None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs
        self.settings = settings
        self.workspaces = workspaces
        self.coaching = coaching
        self.study_sessions = study_sessions
        self.habits = habits
        # Kinds of P.S. the app can act on: step 1's, plus Talk, study session and experiment.
        self.kinds: tuple[str, ...] = ALL_KINDS

    # Drafts

    def draft(self, ctx: OwnerContext, slot: str = SCRATCHPAD) -> dict:
        _check_slot(slot)
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM letter_drafts WHERE owner_id = ? AND slot = ?",
                (ctx.owner_id, slot),
            ).fetchone()
        if row is None:
            return {"slot": slot, "body": "", "revision": 0, "updated_at": None}
        return _draft(row)

    def save_draft(
        self, ctx: OwnerContext, slot: str, body: str, base_revision: int | None = None
    ) -> dict:
        """Save what he has written so far. `base_revision` guards against an older tab
        overwriting newer words; a mismatch returns the newer draft as a conflict."""
        _check_slot(slot)
        _check_length(body)
        now = _now(self.clock)
        with self.db.write() as conn:
            row = conn.execute(
                "SELECT * FROM letter_drafts WHERE owner_id = ? AND slot = ?",
                (ctx.owner_id, slot),
            ).fetchone()
            current = row["revision"] if row else 0
            if base_revision is not None and base_revision != current:
                raise DomainError(
                    "stale_revision",
                    "This draft changed somewhere else. The newer words are kept.",
                    details={"draft": _draft(row) if row else None},
                )
            if row is None:
                conn.execute(
                    "INSERT INTO letter_drafts (owner_id, slot, body, revision, updated_at)"
                    " VALUES (?, ?, ?, 1, ?)",
                    (ctx.owner_id, slot, body, now),
                )
            else:
                conn.execute(
                    "UPDATE letter_drafts SET body = ?, revision = revision + 1, updated_at = ?"
                    " WHERE owner_id = ? AND slot = ?",
                    (body, now, ctx.owner_id, slot),
                )
            row = conn.execute(
                "SELECT * FROM letter_drafts WHERE owner_id = ? AND slot = ?",
                (ctx.owner_id, slot),
            ).fetchone()
        return _draft(row)

    # Sending

    def send(
        self,
        ctx: OwnerContext,
        body: str,
        request_id: str,
        *,
        draft_revision: int | None = None,
        sleep_on_it: bool = False,
    ) -> dict:
        """A new letter with his first message, and its reply queued, in one transaction."""
        body = _clean(body)
        session = self._session(ctx)
        hold = self._morning(ctx) if sleep_on_it else None

        def mutation(conn: sqlite3.Connection) -> dict:
            now = _now(self.clock)
            letter_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO letters (id, owner_id, subject, created_at, updated_at,"
                " last_message_at, hold_until) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (letter_id, ctx.owner_id, excerpt(body), now, now, now, hold),
            )
            self._add_owner_message(conn, ctx, letter_id, body, now)
            self._answer(conn, ctx, letter_id, body, request_id, session, now, hold)
            if draft_revision is not None:
                _clear_draft(conn, ctx, SCRATCHPAD, draft_revision, now)
            return {"id": letter_id}

        payload = {"body": body, "sleep_on_it": sleep_on_it}
        with self.db.write() as conn:
            result = apply_once(conn, ctx, request_id, "letter.send", payload, mutation, self.clock)
        return self.get(ctx, result["id"])

    def reply(
        self,
        ctx: OwnerContext,
        letter_id: str,
        body: str,
        request_id: str,
        *,
        draft_revision: int | None = None,
    ) -> dict:
        body = _clean(body)
        session = self._session(ctx)

        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._row(conn, ctx, letter_id)
            if row["state"] == "wrapped":
                raise DomainError("conflict", "This letter is wrapped up. Reopen it to reply.")
            if _busy(conn, row):
                raise DomainError(
                    "conflict",
                    "A reply is still being written. Your words are kept as a draft.",
                    retryable=True,
                )
            now = _now(self.clock)
            self._add_owner_message(conn, ctx, letter_id, body, now)
            self._answer(conn, ctx, letter_id, body, request_id, session, now, None)
            if draft_revision is not None:
                _clear_draft(conn, ctx, _reply_slot(letter_id), draft_revision, now)
            return {"id": letter_id}

        payload = {"letter_id": letter_id, "body": body}
        with self.db.write() as conn:
            apply_once(conn, ctx, request_id, "letter.reply", payload, mutation, self.clock)
        return self.get(ctx, letter_id)

    def retry(self, ctx: OwnerContext, letter_id: str, request_id: str) -> dict:
        """Write the reply again after a failure. Only he asks for this; nothing retries a
        paid call on its own."""
        session = self._session(ctx)

        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._row(conn, ctx, letter_id)
            if _busy(conn, row):
                raise DomainError("conflict", "A reply is already being written.")
            last = conn.execute(
                "SELECT author, body FROM letter_messages WHERE letter_id = ?"
                " ORDER BY seq DESC LIMIT 1",
                (letter_id,),
            ).fetchone()
            if last is None or last["author"] != "owner":
                raise DomainError("conflict", "The last message already has a reply.")
            self._answer(
                conn, ctx, letter_id, last["body"], request_id, session, _now(self.clock), None
            )
            return {"id": letter_id}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "letter.retry", {"letter_id": letter_id}, mutation,
                self.clock,
            )  # fmt: skip
        return self.get(ctx, letter_id)

    def cancel(self, ctx: OwnerContext, letter_id: str) -> dict:
        """Stop a reply that is waiting or being written. His words stay."""
        with self.db.read() as conn:
            row = self._row(conn, ctx, letter_id)
        if row["reply_job_id"]:
            self.jobs.cancel(ctx, row["reply_job_id"])
        with self.db.write() as conn:
            conn.execute(
                "UPDATE letters SET reply_state = 'failed', reply_error = ?, hold_until = NULL,"
                " updated_at = ? WHERE id = ? AND owner_id = ? AND reply_state IN"
                " ('writing', 'held')",
                ("You stopped this reply.", _now(self.clock), letter_id, ctx.owner_id),
            )
        return self.get(ctx, letter_id)

    # Reading

    def list(
        self, ctx: OwnerContext, view: str = "ongoing", limit: int = 30, before: str | None = None
    ) -> dict:
        if view not in ("ongoing", "wrapped"):
            raise DomainError("invalid", "View is ongoing or wrapped.")
        limit = max(1, min(limit, 100))
        sql = (
            "SELECT l.*, c.signature AS correspondent FROM letters l"
            " LEFT JOIN correspondents c ON c.id = l.correspondent_id"
            " WHERE l.owner_id = ? AND l.state = ?"
        )
        params: list = [ctx.owner_id, view]
        if before:
            sql += " AND l.last_message_at < ?"
            params.append(before)
        sql += " ORDER BY l.last_message_at DESC, l.id DESC LIMIT ?"
        params.append(limit + 1)
        with self.db.read() as conn:
            rows = conn.execute(sql, params).fetchall()
            items = [self._summary(conn, row) for row in rows[:limit]]
        more = len(rows) > limit
        return {"items": items, "next": items[-1]["last_message_at"] if more else None}

    def unread_count(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM letters l WHERE l.owner_id = ? AND EXISTS ("
                " SELECT 1 FROM letter_messages m WHERE m.letter_id = l.id"
                " AND m.author = 'assistant' AND m.seq > l.read_seq)",
                (ctx.owner_id,),
            ).fetchone()
        return {"count": row[0]}

    def get(self, ctx: OwnerContext, letter_id: str) -> dict:
        with self.db.read() as conn:
            row = self._row(conn, ctx, letter_id, joined=True)
            letter = self._summary(conn, row)
            messages = conn.execute(
                "SELECT * FROM letter_messages WHERE letter_id = ? ORDER BY seq", (letter_id,)
            ).fetchall()
            proposals = conn.execute(
                "SELECT * FROM letter_proposals WHERE letter_id = ? ORDER BY message_id, position",
                (letter_id,),
            ).fetchall()
        by_message: dict[str, list] = {}
        for p in proposals:
            by_message.setdefault(p["message_id"], []).append(_proposal(p))
        letter["messages"] = [_message(m, by_message.get(m["id"], [])) for m in messages]
        with self.db.read() as conn:
            voices = {
                r["id"]: r["voice"]
                for r in conn.execute(
                    "SELECT id, voice FROM correspondents WHERE owner_id = ?", (ctx.owner_id,)
                )
            }
        for m in letter["messages"]:
            m["voice"] = voices.get(m["correspondent_id"]) if m["correspondent_id"] else None
        with self.db.read() as conn:
            letter["commitments"] = follow_through.FollowThrough(self.db, self.clock).for_letter(
                conn, ctx, letter_id
            )
        return letter

    def mark_read(self, ctx: OwnerContext, letter_id: str, seq: int) -> dict:
        """He has seen replies up to `seq`. A reply that arrives later stays unread."""
        with self.db.write() as conn:
            self._row(conn, ctx, letter_id)
            conn.execute(
                "UPDATE letters SET read_seq = MAX(read_seq, ?) WHERE id = ? AND owner_id = ?",
                (seq, letter_id, ctx.owner_id),
            )
        return self.unread_count(ctx)

    def correspondents(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM correspondents WHERE owner_id = ? ORDER BY state, last_used_at DESC",
                (ctx.owner_id,),
            ).fetchall()
        return [_correspondent(r) for r in rows]

    def correspondent(self, ctx: OwnerContext, correspondent_id: str) -> dict:
        """One correspondent and the letters they have written in."""
        with self.db.read() as conn:
            row = _correspondent_row(conn, ctx, correspondent_id)
            letters = conn.execute(
                "SELECT l.*, c.signature AS correspondent FROM letters l"
                " LEFT JOIN correspondents c ON c.id = l.correspondent_id"
                " WHERE l.owner_id = ? AND EXISTS (SELECT 1 FROM letter_messages m"
                " WHERE m.letter_id = l.id AND m.correspondent_id = ?)"
                " ORDER BY l.last_message_at DESC LIMIT 100",
                (ctx.owner_id, correspondent_id),
            ).fetchall()
            return {
                **_correspondent(row),
                "letters_list": [self._summary(conn, r) for r in letters],
            }

    def set_voice(self, ctx: OwnerContext, correspondent_id: str, voice: str | None) -> dict:
        """He can give a correspondent another voice; None goes back to the default."""
        if voice is not None and not VOICE_ID.match(voice):
            raise DomainError("invalid", "Choose one of the voices listed.")
        with self.db.write() as conn:
            _correspondent_row(conn, ctx, correspondent_id)
            conn.execute(
                "UPDATE correspondents SET voice = ? WHERE id = ?", (voice, correspondent_id)
            )
            return _correspondent(_correspondent_row(conn, ctx, correspondent_id))

    # Changing a letter

    def update(
        self,
        ctx: OwnerContext,
        letter_id: str,
        *,
        subject: str | None = None,
        private: bool | None = None,
    ) -> dict:
        with self.db.write() as conn:
            self._row(conn, ctx, letter_id)
            if subject is not None:
                subject = " ".join(subject.split())[:MAX_SUBJECT]
                conn.execute(
                    "UPDATE letters SET subject = ?, subject_by = 'owner', revision = revision + 1"
                    " WHERE id = ?",
                    (subject, letter_id),
                )
            if private is not None:
                conn.execute(
                    "UPDATE letters SET private = ?, revision = revision + 1 WHERE id = ?",
                    (int(private), letter_id),
                )
        return self.get(ctx, letter_id)

    def wrap(self, ctx: OwnerContext, letter_id: str, request_id: str) -> dict:
        return self._set_state(ctx, letter_id, "wrapped", request_id)

    def reopen(self, ctx: OwnerContext, letter_id: str, request_id: str) -> dict:
        return self._set_state(ctx, letter_id, "ongoing", request_id)

    def _set_state(self, ctx: OwnerContext, letter_id: str, state: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._row(conn, ctx, letter_id)
            if state == "wrapped" and _busy(conn, row):
                raise DomainError(
                    "conflict", "A reply is still being written. Wait for it, or stop it first."
                )
            now = _now(self.clock)
            conn.execute(
                "UPDATE letters SET state = ?, wrapped_at = ?, updated_at = ?,"
                " revision = revision + 1 WHERE id = ?",
                (state, now if state == "wrapped" else None, now, letter_id),
            )
            return {"id": letter_id, "state": state}

        payload = {"letter_id": letter_id, "state": state}
        with self.db.write() as conn:
            apply_once(conn, ctx, request_id, "letter.state", payload, mutation, self.clock)
        return self.get(ctx, letter_id)

    # P.S. proposals

    def use_proposal(
        self,
        ctx: OwnerContext,
        letter_id: str,
        proposal_id: str,
        request_id: str,
        *,
        items: list[int] | None = None,
        title: str | None = None,
        mode: str | None = None,
        workspace_id: str | None = None,
        cue: str | None = None,
        action: str | None = None,
        smaller: str | None = None,
    ) -> dict:
        """Act on one P.S.: a next step or chosen plan items become personal tasks (and
        commitments to check in on); a cleaner version is kept with the letter; Talk gets
        the brief; a study session opens a thread in Ask, Teach me or Drill; an experiment
        is proposed in Me for his OK. Nothing else changes in the letter."""
        with self.db.read() as conn:
            self._row(conn, ctx, letter_id)
            row = _proposal_row(conn, ctx, letter_id, proposal_id)
        if row["state"] == "used":
            return _proposal(row)
        if row["state"] == "dismissed":
            raise DomainError("conflict", "This P.S. was set aside.")
        result: dict = {}
        kind = row["kind"]
        actions: list[dict] = []
        if kind in ("next_step", "small_plan"):
            actions = self._make_tasks(ctx, row, request_id, items, title)
            result["action_ids"] = [a["id"] for a in actions]
        elif kind == "talk_it_through":
            result["brief"] = row["body"]
        elif kind == "study_session":
            result.update(self._study_session(ctx, row, request_id, mode, workspace_id))
        elif kind == "experiment":
            result.update(self._experiment(ctx, row, request_id, cue, action, smaller))
        elif kind not in ALL_KINDS:
            raise DomainError("invalid", "This P.S. can't be used.")
        with self.db.write() as conn:
            conn.execute(
                "UPDATE letter_proposals SET state = 'used', result_json = ?, decided_at = ?"
                " WHERE id = ? AND state = 'open'",
                (json.dumps(result), _now(self.clock), proposal_id),
            )
            if kind in ("next_step", "small_plan"):
                follow_through.record(conn, ctx, letter_id, proposal_id, actions, _now(self.clock))
            if kind in ("next_step", "small_plan", "study_session", "experiment"):
                _signal(conn, ctx, letter_id, row["message_id"], "acted")
            row = _proposal_row(conn, ctx, letter_id, proposal_id)
        return _proposal(row)

    def dismiss_proposal(self, ctx: OwnerContext, letter_id: str, proposal_id: str) -> dict:
        with self.db.write() as conn:
            self._row(conn, ctx, letter_id)
            _proposal_row(conn, ctx, letter_id, proposal_id)
            conn.execute(
                "UPDATE letter_proposals SET state = 'dismissed', decided_at = ?"
                " WHERE id = ? AND state = 'open'",
                (_now(self.clock), proposal_id),
            )
            return _proposal(_proposal_row(conn, ctx, letter_id, proposal_id))

    def signal(self, ctx: OwnerContext, letter_id: str, message_id: str, kind: str) -> dict:
        """How a reply landed: helped, not that, too harsh, too soft. Kept per correspondent
        so later letters can lean on the voices that work."""
        if kind not in SIGNALS:
            raise DomainError("invalid", f"Signal is one of {', '.join(SIGNALS)}.")
        with self.db.write() as conn:
            self._row(conn, ctx, letter_id)
            _signal(conn, ctx, letter_id, message_id, kind, replace=True)
        return self.get(ctx, letter_id)

    def _make_tasks(
        self,
        ctx: OwnerContext,
        row: sqlite3.Row,
        request_id: str,
        items: list[int] | None,
        title: str | None,
    ) -> list[dict]:
        if self.coaching is None or self.workspaces is None:
            raise DomainError("invalid", "Tasks aren't available here.")
        space = self.workspaces.personal_space(ctx, f"letter-ps:{row['id']}:space")
        due = self._due(ctx, row["due"])
        if row["kind"] == "next_step":
            chosen = [{"title": (title or row["title"]).strip(), "minutes": row["minutes"] or 0}]
        else:
            plan = json.loads(row["items_json"])
            picks = items if items is not None else list(range(len(plan)))
            if not picks or any(i < 0 or i >= len(plan) for i in picks):
                raise DomainError("invalid", "Choose items from the plan.")
            chosen = [plan[i] for i in sorted(set(picks))]
        ids = []
        for i, item in enumerate(chosen):
            action = self.coaching.create(
                ctx,
                space["workspace_id"],
                ActionDraft(
                    kind="todo",
                    goal_id=None,
                    title=item["title"][:200],
                    reason=(row["body"] or "From a letter.")[:500],
                    minutes=int(item.get("minutes") or 0),
                    finish_condition="",
                    smaller_version=None,
                    origin_message_id=None,
                    due_at=due,
                ),
                # Keyed by the P.S., so a second tab or a retried tap makes the same task.
                f"letter-ps:{row['id']}:{i}",
            )
            ids.append(action)
        return ids

    def _study_session(
        self,
        ctx: OwnerContext,
        row: sqlite3.Row,
        request_id: str,
        mode: str | None,
        workspace_id: str | None,
    ) -> dict:
        """A new study thread on the P.S. topic, in the mode he picked. He writes the first
        message himself, so nothing is spent until he does."""
        if self.workspaces is None:
            raise DomainError("invalid", "Study sessions aren't available here.")
        mode = mode or "ask"
        if mode not in ("ask", "teach", "drill"):
            raise DomainError("invalid", "Choose Ask, Teach me or Drill.")
        with self.db.read() as conn:
            space = _study_space(conn, ctx, workspace_id)
        thread = self.workspaces.create_thread(
            ctx, space, row["title"][:120], "study", f"letter-ps:{row['id']}:thread"
        )
        self.workspaces.set_thread_mode(ctx, thread["id"], mode)
        return {"workspace_id": space, "thread_id": thread["id"], "mode": mode}

    def _experiment(
        self,
        ctx: OwnerContext,
        row: sqlite3.Row,
        request_id: str,
        cue: str | None,
        action: str | None,
        smaller: str | None,
    ) -> dict:
        """Proposes a habit experiment in Me; it starts only when he accepts it there."""
        if self.habits is None or self.coaching is None or self.workspaces is None:
            raise DomainError("invalid", "Experiments aren't available here.")
        cue, action, smaller = (" ".join((v or "").split()) for v in (cue, action, smaller))
        action = action or row["title"]
        if not cue or not smaller:
            raise DomainError("invalid", "Say when it happens (the cue) and a smaller version.")
        space = self.workspaces.personal_space(ctx, f"letter-ps:{row['id']}:space")
        goal_id = self._experiments_goal(ctx, space["workspace_id"], row["id"])
        from assistant.mentor.habit_models import HabitInput

        made = self.habits.propose(
            ctx,
            HabitInput(
                goal_id=goal_id,
                title=row["title"][:120],
                cue=cue[:600],
                action=action[:600],
                obstacle="",
                smaller_action=smaller[:600],
            ),
            f"letter-ps:{row['id']}:experiment",
        )
        return {"experiment_id": made["id"]}

    def _experiments_goal(self, ctx: OwnerContext, workspace_id: str, proposal_id: str) -> str:
        """One personal goal holds experiments that came from letters."""
        with self.db.read() as conn:
            found = conn.execute(
                "SELECT id FROM goals WHERE owner_id = ? AND workspace_id = ? AND personal = 1"
                " AND title = ? AND state = 'active' ORDER BY created_at LIMIT 1",
                (ctx.owner_id, workspace_id, EXPERIMENTS_GOAL),
            ).fetchone()
        if found:
            return found["id"]
        goal = self.coaching.create_goal(
            ctx, workspace_id, EXPERIMENTS_GOAL, True, f"letter-ps:{proposal_id}:goal"
        )
        return goal["id"]

    # Internals

    def _session(self, ctx: OwnerContext) -> str | None:
        return self.study_sessions.current(ctx) if self.study_sessions is not None else None

    def _timezone(self, ctx: OwnerContext) -> str:
        if self.settings is None:
            return "UTC"
        return self.settings.get(ctx).get("timezone") or "UTC"

    def _morning(self, ctx: OwnerContext) -> str:
        tz = ZoneInfo(self._timezone(ctx))
        local = self.clock.now().astimezone(tz)
        day = local.date() + timedelta(days=1)
        return stamp(datetime.combine(day, MORNING, tzinfo=tz))

    def _due(self, ctx: OwnerContext, due: str) -> datetime | None:
        if due not in ("today", "tomorrow"):
            return None
        tz = ZoneInfo(self._timezone(ctx))
        day = self.clock.now().astimezone(tz).date()
        if due == "tomorrow":
            day += timedelta(days=1)
        return datetime.combine(day, time(21, 0), tzinfo=tz)

    def _add_owner_message(
        self, conn: sqlite3.Connection, ctx: OwnerContext, letter_id: str, body: str, now: str
    ) -> str:
        seq = _next_seq(conn, letter_id)
        message_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO letter_messages (id, letter_id, owner_id, seq, author, body, created_at)"
            " VALUES (?, ?, ?, ?, 'owner', ?, ?)",
            (message_id, letter_id, ctx.owner_id, seq, body, now),
        )
        conn.execute(
            "UPDATE letters SET last_message_at = ?, updated_at = ?, revision = revision + 1"
            " WHERE id = ?",
            (now, now, letter_id),
        )
        return message_id

    def _answer(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        letter_id: str,
        body: str,
        request_id: str,
        session: str | None,
        now: str,
        hold: str | None,
    ) -> None:
        """The care reply at once for a crisis message; otherwise queue the reply job."""
        if care.classify(body):
            publish_reply(
                conn, ctx, letter_id, now, body=care.CARE_REPLY, wording="care", signature=None
            )
            return
        job_id = queue_in(
            conn,
            ctx,
            now,
            None,
            REPLY_JOB,
            {"letter_id": letter_id, "kinds": list(self.kinds)},
            f"letter:{request_id}",
            # A reply held for the morning spends against that morning's session.
            study_session_id=None if hold else session,
        )
        conn.execute(
            "UPDATE letters SET reply_state = ?, reply_job_id = ?, reply_error = NULL,"
            " hold_until = ? WHERE id = ?",
            ("held" if hold else "writing", job_id, hold, letter_id),
        )

    def _row(
        self, conn: sqlite3.Connection, ctx: OwnerContext, letter_id: str, *, joined: bool = False
    ) -> sqlite3.Row:
        sql = (
            "SELECT l.*, c.signature AS correspondent FROM letters l"
            " LEFT JOIN correspondents c ON c.id = l.correspondent_id"
            " WHERE l.id = ? AND l.owner_id = ?"
            if joined
            else "SELECT * FROM letters WHERE id = ? AND owner_id = ?"
        )
        row = conn.execute(sql, (letter_id, ctx.owner_id)).fetchone()
        if row is None:
            raise DomainError("not_found", "That letter was not found.")
        return row

    def _summary(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
        last = conn.execute(
            "SELECT author, body, seq FROM letter_messages WHERE letter_id = ?"
            " ORDER BY seq DESC LIMIT 1",
            (row["id"],),
        ).fetchone()
        latest_reply = conn.execute(
            "SELECT MAX(seq) FROM letter_messages WHERE letter_id = ? AND author = 'assistant'",
            (row["id"],),
        ).fetchone()[0]
        state, error = _reply_state(conn, row)
        return {
            "id": row["id"],
            "subject": row["subject"],
            "state": row["state"],
            "private": bool(row["private"]),
            "correspondent": row["correspondent"],
            "reply_state": state,
            "reply_error": error,
            "hold_until": row["hold_until"] if state == "held" else None,
            "unread": bool(latest_reply and latest_reply > row["read_seq"]),
            "read_seq": row["read_seq"],
            "excerpt": excerpt(last["body"], 140) if last else "",
            "last_author": last["author"] if last else None,
            "revision": row["revision"],
            "created_at": row["created_at"],
            "last_message_at": row["last_message_at"],
            "wrapped_at": row["wrapped_at"],
        }


# Publishing a reply (the job, and the care path)


def publish_reply(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    letter_id: str,
    now: str,
    *,
    body: str,
    wording: str,
    signature: str | None,
    correspondent_id: str | None = None,
    reading: dict | None = None,
    note: str | None = None,
    model: str | None = None,
    proposals: list[dict] | None = None,
) -> str:
    seq = _next_seq(conn, letter_id)
    message_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO letter_messages (id, letter_id, owner_id, seq, author, body,"
        " correspondent_id, signature, wording, reading_json, note, model, created_at)"
        " VALUES (?, ?, ?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            message_id, letter_id, ctx.owner_id, seq, body, correspondent_id, signature,
            wording, json.dumps(reading) if reading else None, note, model, now,
        ),
    )  # fmt: skip
    for position, p in enumerate(proposals or []):
        conn.execute(
            "INSERT INTO letter_proposals (id, letter_id, message_id, owner_id, position, kind,"
            " title, body, items_json, minutes, due, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uuid.uuid4().hex, letter_id, message_id, ctx.owner_id, position, p["kind"],
                p["title"], p["body"], json.dumps(p["items"]), p["minutes"] or None, p["due"],
                now,
            ),
        )  # fmt: skip
    conn.execute(
        "UPDATE letters SET reply_state = 'idle', reply_job_id = NULL, reply_error = NULL,"
        " hold_until = NULL, last_message_at = ?, updated_at = ?, revision = revision + 1,"
        " correspondent_id = COALESCE(?, correspondent_id) WHERE id = ?",
        (now, now, correspondent_id, letter_id),
    )
    return message_id


def choose_correspondent(
    conn: sqlite3.Connection, ctx: OwnerContext, chosen: dict, now: str
) -> tuple[str, str]:
    """The correspondent the reply chose: an existing one (its count goes up) or a new one.
    Beyond eight active, the one unused longest rests (it is kept, and can come back)."""
    if chosen["id"]:
        row = conn.execute(
            "SELECT id, signature FROM correspondents WHERE id = ? AND owner_id = ?",
            (chosen["id"], ctx.owner_id),
        ).fetchone()
        if row is not None:
            conn.execute(
                "UPDATE correspondents SET letters = letters + 1, last_used_at = ?,"
                " state = 'active' WHERE id = ?",
                (now, row["id"]),
            )
            return row["id"], row["signature"]
    correspondent_id = uuid.uuid4().hex
    signature = " ".join(chosen["signature"].split())[:60] or "a friend"
    conn.execute(
        "INSERT INTO correspondents (id, owner_id, signature, style, notices, letters,"
        " created_at, last_used_at, voice) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)",
        (
            correspondent_id, ctx.owner_id, signature, chosen["style"], chosen["notices"],
            now, now, _next_voice(conn, ctx),
        ),
    )  # fmt: skip
    active = conn.execute(
        "SELECT id FROM correspondents WHERE owner_id = ? AND state = 'active'"
        " ORDER BY last_used_at DESC",
        (ctx.owner_id,),
    ).fetchall()
    for row in active[MAX_ACTIVE_CORRESPONDENTS:]:
        conn.execute("UPDATE correspondents SET state = 'resting' WHERE id = ?", (row["id"],))
    return correspondent_id, signature


# Helpers


def _study_space(conn: sqlite3.Connection, ctx: OwnerContext, workspace_id: str | None) -> str:
    """The chosen learning workspace, or the one he studied in most recently."""
    if workspace_id:
        row = conn.execute(
            "SELECT id FROM workspaces WHERE id = ? AND owner_id = ? AND personal = 0"
            " AND archived_at IS NULL",
            (workspace_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That workspace was not found.")
        return row["id"]
    row = conn.execute(
        "SELECT w.id FROM workspaces w WHERE w.owner_id = ? AND w.personal = 0"
        " AND w.archived_at IS NULL ORDER BY COALESCE((SELECT MAX(t.created_at) FROM turns t"
        " WHERE t.workspace_id = w.id), w.created_at) DESC LIMIT 1",
        (ctx.owner_id,),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "Make a learning workspace first.")
    return row["id"]


def _next_voice(conn: sqlite3.Connection, ctx: OwnerContext) -> str:
    """The letter voice used least by his active correspondents (first in order on a tie)."""
    used: dict[str, int] = dict.fromkeys(LETTER_VOICES, 0)
    for row in conn.execute(
        "SELECT voice FROM correspondents WHERE owner_id = ? AND state = 'active'",
        (ctx.owner_id,),
    ):
        if row["voice"] in used:
            used[row["voice"]] += 1
    return min(LETTER_VOICES, key=lambda v: used[v])


def _correspondent_row(
    conn: sqlite3.Connection, ctx: OwnerContext, correspondent_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM correspondents WHERE id = ? AND owner_id = ?",
        (correspondent_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That correspondent was not found.")
    return row


def _busy(conn: sqlite3.Connection, row: sqlite3.Row) -> bool:
    return _reply_state(conn, row)[0] in ("writing", "held")


def _reply_state(conn: sqlite3.Connection, row: sqlite3.Row) -> tuple[str, str | None]:
    """The reply's state, noticing a job that ended without publishing (a crash, a
    timeout, a cancel elsewhere) so the letter shows Retry instead of waiting forever."""
    state, error = row["reply_state"], row["reply_error"]
    if state in ("writing", "held") and row["reply_job_id"]:
        job = conn.execute(
            "SELECT state, error_json FROM jobs WHERE id = ?", (row["reply_job_id"],)
        ).fetchone()
        if job is None or job["state"] in ("failed", "cancelled", "needs_reconciliation"):
            message = "The reply couldn't be finished. Your letter is safe; you can retry."
            if job is not None and job["state"] == "needs_reconciliation":
                message = (
                    "The reply may have been sent to the model but didn't come back. Your"
                    " letter is safe; retry when you like (it may cost a second call)."
                )
            return "failed", message
    return state, error


def _signal(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    letter_id: str,
    message_id: str,
    kind: str,
    *,
    replace: bool = False,
) -> None:
    message = conn.execute(
        "SELECT id, correspondent_id, signal FROM letter_messages"
        " WHERE id = ? AND letter_id = ? AND owner_id = ? AND author = 'assistant'",
        (message_id, letter_id, ctx.owner_id),
    ).fetchone()
    if message is None:
        raise DomainError("not_found", "That reply was not found.")
    if message["correspondent_id"] is None:
        return
    row = conn.execute(
        "SELECT signals_json FROM correspondents WHERE id = ?", (message["correspondent_id"],)
    ).fetchone()
    if row is None:
        return
    signals = json.loads(row["signals_json"] or "{}")
    if replace:
        previous = message["signal"]
        if previous == kind:
            return
        if previous:
            signals[previous] = max(0, signals.get(previous, 0) - 1)
        conn.execute("UPDATE letter_messages SET signal = ? WHERE id = ?", (kind, message_id))
    signals[kind] = signals.get(kind, 0) + 1
    conn.execute(
        "UPDATE correspondents SET signals_json = ? WHERE id = ?",
        (json.dumps(signals, sort_keys=True), message["correspondent_id"]),
    )


def _next_seq(conn: sqlite3.Connection, letter_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM letter_messages WHERE letter_id = ?", (letter_id,)
    ).fetchone()
    return row[0] + 1


def _proposal_row(
    conn: sqlite3.Connection, ctx: OwnerContext, letter_id: str, proposal_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM letter_proposals WHERE id = ? AND letter_id = ? AND owner_id = ?",
        (proposal_id, letter_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That P.S. was not found.")
    return row


def _clear_draft(
    conn: sqlite3.Connection, ctx: OwnerContext, slot: str, revision: int, now: str
) -> None:
    """Clear the draft only if it is still the revision that was sent."""
    conn.execute(
        "UPDATE letter_drafts SET body = '', revision = revision + 1, updated_at = ?"
        " WHERE owner_id = ? AND slot = ? AND revision = ?",
        (now, ctx.owner_id, slot, revision),
    )


def _clean(body: str) -> str:
    body = (body or "").replace("\r\n", "\n").strip("\n")
    if not body.strip():
        raise DomainError("invalid", "Write something before sending.")
    _check_length(body)
    return body


def _check_length(body: str) -> None:
    if len(body) > MAX_LETTER_CHARS:
        raise DomainError(
            "too_large", f"A letter can be up to {MAX_LETTER_CHARS:,} characters for now."
        )


def _check_slot(slot: str) -> None:
    if slot != SCRATCHPAD and not (slot.startswith("reply:") and 6 < len(slot) <= 70):
        raise DomainError("invalid", "Draft slot is scratchpad or reply:<letter id>.")


def _reply_slot(letter_id: str) -> str:
    return f"reply:{letter_id}"


def _draft(row: sqlite3.Row) -> dict:
    return {
        "slot": row["slot"],
        "body": row["body"],
        "revision": row["revision"],
        "updated_at": row["updated_at"],
    }


def _message(row: sqlite3.Row, proposals: list[dict]) -> dict:
    reading = json.loads(row["reading_json"]) if row["reading_json"] else None
    return {
        "id": row["id"],
        "seq": row["seq"],
        "author": row["author"],
        "body": row["body"],
        "signature": row["signature"],
        "correspondent_id": row["correspondent_id"],
        "wording": row["wording"],
        "reading": reading,
        "model": row["model"],
        "signal": row["signal"],
        "proposals": proposals,
        "created_at": row["created_at"],
    }


def _proposal(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "message_id": row["message_id"],
        "kind": row["kind"],
        "title": row["title"],
        "body": row["body"],
        "items": json.loads(row["items_json"]),
        "minutes": row["minutes"],
        "due": row["due"],
        "state": row["state"],
        "result": json.loads(row["result_json"]) if row["result_json"] else None,
    }


def _correspondent(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "signature": row["signature"],
        "style": row["style"],
        "notices": row["notices"],
        "state": row["state"],
        "letters": row["letters"],
        "voice": row["voice"],
        "signals": json.loads(row["signals_json"] or "{}"),
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
    }
