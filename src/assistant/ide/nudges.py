"""Noticing he's stuck, and offering a nudge without nagging.

The extension works out three simple signals on his Mac (idle in a focused file, the same
error over several saves, rewriting the same lines) and sends them with each minute's
activity summary. Here the app decides whether to *offer* help: never in an interview,
never with nudges off, at most one open offer, at least OFFER_MINUTES between offers, at
most `hourly_cap` an hour, and a longer wait after two ignored offers in a row. An offer
costs nothing. Only when he takes it does the `ide.nudge` job ask the ide_nudge policy for
one question about where he is, which is checked to carry no code. Without a live model he
gets a plain question for the signal instead.

Large pastes are recorded only in an interview, as a fact for the interviewer.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from assistant.agent.jobs import call_policy
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.ide import files as F
from assistant.ide.service import (
    BACKOFF_MINUTES,
    OFFER_MINUTES,
    SIGNALS,
    IdeService,
    _step_files,
)
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService

NUDGE_JOB = "ide.nudge"
PASTE_LINES = 15  # a paste this long is worth noting in an interview
FALLBACK = {
    "idle": "You've been on this part for a while. What is the one thing this piece of code"
    " has to decide or return? Say it in a sentence first.",
    "same_error": "The same error has been there for a few saves. What is it telling you,"
    " in your own words, about the line it points at?",
    "churn": "You've rewritten these lines a few times. What's the part you're unsure"
    " about: what it should do, or how to write it?",
}


class Nudges:
    def __init__(self, ide: IdeService, jobs: JobService) -> None:
        self.ide = ide
        self.jobs = jobs
        self.db = ide.db
        self.clock = ide.clock

    def activity(
        self,
        ctx: OwnerContext,
        link_id: str,
        *,
        device_id: str | None,
        signals: list[str],
        edits: int = 0,
        idle_seconds: int = 0,
        pastes: list[dict] | None = None,
        path: str | None = None,
    ) -> dict:
        """One minute's summary. Returns the open offer, if there is one now."""
        signals = [s for s in dict.fromkeys(signals) if s in SIGNALS]
        settings = self.ide.settings(ctx)
        with self.db.write() as conn:
            row = self.ide._link(conn, ctx, link_id, device_id)
            if row["state"] != "linked":
                return {"state": row["state"], "offer": None}
            if row["target_kind"] == "interview":
                for paste in (pastes or [])[:10]:
                    lines = paste.get("lines") if isinstance(paste, dict) else None
                    if isinstance(lines, int) and lines >= PASTE_LINES:
                        try:
                            where = F.clean_path(paste.get("path"))
                        except DomainError:
                            where = "a file"
                        self.ide._event(
                            conn, ctx, link_id, "paste", {"path": where, "lines": lines}
                        )
            if signals:
                self.ide._event(
                    conn, ctx, link_id, "stuck",
                    {"signals": signals, "edits": int(edits), "idle": int(idle_seconds),
                     "path": path if isinstance(path, str) else None},
                )  # fmt: skip
            offer = _open_offer(conn, link_id, self.clock.now())
            if offer is None and signals and self._may_offer(conn, row, settings):
                offer = {
                    "id": uuid.uuid4().hex,
                    "signal": signals[0],
                    "at": stamp(self.clock.now()),
                }
                self.ide._event(conn, ctx, link_id, "offer", offer)
        return {"state": "linked", "offer": offer}

    def _may_offer(self, conn: sqlite3.Connection, row: sqlite3.Row, settings: dict) -> bool:
        if not settings["nudges"] or row["target_kind"] == "interview":
            return False
        now = self.clock.now()
        offers = conn.execute(
            "SELECT kind, created_at FROM ide_events WHERE link_id = ?"
            " AND kind IN ('offer', 'nudge_taken', 'nudge_ignored') ORDER BY created_at DESC,"
            " rowid DESC LIMIT 20",
            (row["id"],),
        ).fetchall()
        made = [datetime.fromisoformat(r["created_at"]) for r in offers if r["kind"] == "offer"]
        if made and now - made[0] < timedelta(minutes=OFFER_MINUTES):
            return False
        if sum(now - at < timedelta(hours=1) for at in made) >= settings["hourly_cap"]:
            return False
        answers = [r for r in offers if r["kind"] != "offer"][:2]
        if (
            len(answers) == 2
            and all(r["kind"] == "nudge_ignored" for r in answers)
            and now - datetime.fromisoformat(answers[0]["created_at"])
            < timedelta(minutes=BACKOFF_MINUTES)
        ):
            return False
        return True

    def answer(
        self, ctx: OwnerContext, link_id: str, offer_id: str, take: bool, device_id: str | None
    ) -> dict:
        """He takes the offer (a nudge is written) or waves it away (offers back off)."""
        with self.db.write() as conn:
            row = self.ide._link(conn, ctx, link_id, device_id)
            offer = _open_offer(conn, link_id, self.clock.now())
            if offer is None or offer["id"] != offer_id:
                raise DomainError("conflict", "That offer has passed.")
            kind = "nudge_taken" if take else "nudge_ignored"
            self.ide._event(
                conn, ctx, link_id, kind, {"offer": offer_id, "signal": offer["signal"]}
            )
        if take:
            self.jobs.enqueue(
                ctx, row["workspace_id"], NUDGE_JOB,
                {"link_id": link_id, "offer_id": offer_id, "signal": offer["signal"]},
                f"ide-nudge:{offer_id}",
            )  # fmt: skip
        return {"taken": take}

    def ask(self, ctx: OwnerContext, link_id: str, device_id: str | None) -> dict:
        """He asks for a nudge himself, with no offer (allowed in interviews too: asking is
        recorded, like asking for a hint)."""
        with self.db.write() as conn:
            row = self.ide._link(conn, ctx, link_id, device_id)
            offer_id = uuid.uuid4().hex
            self.ide._event(conn, ctx, link_id, "nudge_taken", {"offer": offer_id, "asked": True})
        self.jobs.enqueue(
            ctx, row["workspace_id"], NUDGE_JOB,
            {"link_id": link_id, "offer_id": offer_id, "signal": "asked"}, f"ide-nudge:{offer_id}",
        )  # fmt: skip
        return {"queued": offer_id}


def _open_offer(conn: sqlite3.Connection, link_id: str, now: datetime) -> dict | None:
    last = conn.execute(
        "SELECT kind, data_json, created_at FROM ide_events WHERE link_id = ?"
        " AND kind IN ('offer', 'nudge_taken', 'nudge_ignored') ORDER BY created_at DESC,"
        " rowid DESC LIMIT 1",
        (link_id,),
    ).fetchone()
    if last is None or last["kind"] != "offer":
        return None
    if now - datetime.fromisoformat(last["created_at"]) >= timedelta(minutes=OFFER_MINUTES):
        return None
    return json.loads(last["data_json"])


def latest_nudge(conn: sqlite3.Connection, link_id: str) -> dict | None:
    row = conn.execute(
        "SELECT data_json, created_at FROM ide_events WHERE link_id = ? AND kind = 'nudge'"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (link_id,),
    ).fetchone()
    return {**json.loads(row["data_json"]), "at": row["created_at"]} if row else None


# The job


def _situation(conn: sqlite3.Connection, ide: IdeService, link: sqlite3.Row) -> str:
    lines = []
    if link["target_kind"] == "workshop":
        step = conn.execute(
            "SELECT s.title, s.task, s.checks_json, w.title AS workshop FROM workshop_steps s"
            " JOIN workshops w ON w.id = s.workshop_id WHERE s.workshop_id = ?"
            " AND s.state = 'current'",
            (link["target_id"],),
        ).fetchone()
        if step is not None:
            checks = "; ".join(json.loads(step["checks_json"]))
            lines.append(
                f"Workshop: {step['workshop']}. Step: {step['title']}. {step['task']}\n"
                f"Checks: {checks}"
            )
            expected = _step_files(conn, link["target_id"])
            if expected:
                lines.append("Files the step asks for: " + ", ".join(f["path"] for f in expected))
    elif link["target_kind"] == "dsa":
        problem = conn.execute(
            "SELECT p.title FROM dsa_sessions s JOIN dsa_problems p ON p.id = s.problem_id"
            " WHERE s.id = ?",
            (link["target_id"],),
        ).fetchone()
        if problem is not None:
            lines.append(f"DSA problem: {problem['title']}")
    problems = json.loads(link["problems_json"])
    if problems:
        lines.append(
            "Editor problems:\n"
            + "\n".join(f"- {p['path']}:{p['line']} {p['message']}" for p in problems[:5])
        )
    if link["active_path"]:
        current = ide.text(conn, link["id"], link["active_path"])
        if current is not None:
            excerpt, start, end = F.around(current[0], link["active_line"], 2_500)
            lines.append(f"He is in {link['active_path']}, lines {start}-{end}:\n{excerpt}")
    return "\n\n".join(lines)


async def _run_nudge(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    ide = IdeService(db, clock)
    with db.read() as conn:
        link = conn.execute(
            "SELECT * FROM ide_links WHERE id = ? AND owner_id = ?",
            (job.payload["link_id"], job.owner_id),
        ).fetchone()
        if link is None:
            return {"gone": True}
        situation = _situation(conn, ide, link)
    signal = job.payload["signal"]
    said = {
        "idle": "He has been on the same spot for several minutes without real progress.",
        "same_error": "The same editor error has survived several saves.",
        "churn": "He has deleted and rewritten the same lines a few times.",
        "asked": "He asked for a nudge.",
    }[signal]
    message = f"{said}\n\n{situation or 'Nothing else is known about where he is.'}"
    outcome = {
        "created_at": stamp(clock.now()),
        "question": FALLBACK.get(signal, FALLBACK["idle"]),
        "rung": "nudge",
        "wording": "template",
    }
    try:
        result = await call_policy(job, runtime, "ide_nudge", message, inputs={})
    except DomainError:
        return outcome  # budget refused or a nudge with code in it: the plain question stands
    if result is not None:
        outcome.update(question=result.data["question"], rung=result.data["rung"], wording="model")
    return outcome


def _publish_nudge(job: Job, result: dict):
    def publish(conn: sqlite3.Connection) -> None:
        if result.get("gone"):
            return
        conn.execute(
            "INSERT INTO ide_events (id, owner_id, link_id, kind, data_json, created_at)"
            " VALUES (?, ?, ?, 'nudge', ?, ?)",
            (
                uuid.uuid4().hex, job.owner_id, job.payload["link_id"],
                json.dumps({
                    "offer": job.payload["offer_id"], "signal": job.payload["signal"],
                    "question": result["question"], "rung": result["rung"],
                    "wording": result["wording"],
                }),
                result["created_at"],
            ),
        )  # fmt: skip

    return publish


register(NUDGE_JOB, Handler(run=_run_nudge, publish=_publish_nudge))
