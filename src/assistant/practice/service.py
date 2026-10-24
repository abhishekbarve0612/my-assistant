"""Project tasks: the assistant hands him a copy of a practice codebase with parts taken out.

A session ties four things together: the starter folder made from the original (prepare.py),
a workshop holding the task's steps, hints and the hidden reference (learning/workshops.py),
a watched IDE link on the folder with its tutor chat (ide/), and this row. Reviews are the
workshop's own, read-only, over the files each step names; this module adds the private
reference and the scope to them. At most one session is open at a time, and the assistant
offers one only when it fits what he has been studying, or when he asks.

Besides the catalogue's tasks there are drafts: tasks the assistant writes itself, from the
codebase map, when he asks for a module done another way (drafts.py). A ready draft is
looked up by its task id like any other task, for the owner who asked for it.
"""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import sqlite3
import subprocess
import uuid
from datetime import timedelta
from pathlib import Path

from assistant.continuity.scope import clean_text, not_found, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.ide.service import IdeService
from assistant.ide.watch import checked_root
from assistant.jobs.service import queue_in
from assistant.learning import workshops as W
from assistant.practice import catalog as C
from assistant.practice import maps
from assistant.practice.drafts import DRAFT_JOB, build_card
from assistant.practice.prepare import apply_edits, prepare

_CURRENT: dict = {"root": C.DEFAULT_ROOT}
REPEAT_DAYS = 14  # a task done this recently ranks below any other that fits
MAX_WISHES = 50
MAX_PREPARING = 3  # drafts being written at once
_WORD = re.compile(r"[a-z][a-z0-9+#-]{2,}")
_STOP = {
    "the", "and", "for", "with", "into", "from", "that", "this", "its", "his", "her", "not",
    "one", "out", "you", "your", "how", "what", "when", "use", "using", "all", "any", "are",
    "write", "build", "add", "make", "task", "module", "code", "java", "class", "method",
}  # fmt: skip


class PracticeService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        workshops: W.Workshops,
        ide: IdeService,
        *,
        base_dir: Path,
        data_dir: Path,
        catalog_root: Path | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.workshops = workshops
        self.ide = ide
        self.base_dir = Path(base_dir).expanduser()
        self.data_dir = Path(data_dir)
        self.root = Path(catalog_root) if catalog_root else C.DEFAULT_ROOT
        # Reviews run in the worker, which has no services; they find the catalogue here.
        _CURRENT["root"] = self.root
        if review_extra not in W.REVIEW_EXTRAS:
            W.REVIEW_EXTRAS.append(review_extra)

    # The catalogue

    def catalog(self) -> C.Catalog:
        return C.load(self.root)

    def projects(self) -> list[dict]:
        return [_project_json(p) for p in self.catalog().projects]

    def project(self, project_id: str) -> dict:
        project = self._project(project_id)
        return {**_project_json(project), "modules": [_module_json(m) for m in project.modules]}

    def module(self, module_id: str) -> dict:
        module = self._module(module_id)
        return {**_module_json(module), "tasks": [_task_json(t) for t in module.tasks]}

    def original_file(self, project_id: str, path: str) -> dict:
        """One file of the original, to read. It is never handed out as a starter."""
        project = self._project(project_id)
        try:
            if not project.has(path):
                raise not_found("file")
            return {"project_id": project.id, "path": path, "text": project.read(path)}
        except C.CatalogError as exc:
            raise DomainError("invalid", str(exc)) from exc

    def map(self, project_id: str, module_id: str | None = None) -> dict:
        """The codebase map as text, with one module's files listed when one is named."""
        project = self._project(project_id)
        focus = self._module(module_id) if module_id else None
        if focus is not None and focus.project_id != project.id:
            raise not_found("practice module")
        return {
            "project_id": project.id,
            "module_id": module_id,
            "text": maps.render(project, focus),
        }

    def files(self, project_id: str) -> list[str]:
        return self._project(project_id).files()

    def tour(self, module_id: str) -> dict:
        """What the module is, the order to read it in, and what it uses from elsewhere."""
        module = self._module(module_id)
        project = self._project(module.project_id)
        first = module.reading[0] if module.reading else None
        return {
            **_module_json(module),
            "project": project.title,
            "first_file": {"path": first, "text": project.read(first)[:6_000]} if first else None,
            "tasks": [_task_json(t) for t in module.tasks],
            "map": maps.render(project, module),
        }

    def find(
        self,
        ctx: OwnerContext,
        query: str = "",
        *,
        kind: str | None = None,
        project_id: str | None = None,
        limit: int = 3,
    ) -> list[dict]:
        """The tasks that fit what he asked for, best first. A task he did within the last two
        weeks goes below the others, so the same pattern comes back in another module."""
        words = _words(query)
        with self.db.read() as conn:
            recent = _recent_tasks(conn, ctx, self.clock)
            mine = _ready_drafts(conn, ctx, self.catalog())
        scored = []
        for task in [*self.catalog().tasks(), *mine]:
            if (kind and task.kind != kind) or (project_id and task.project_id != project_id):
                continue
            module = self.catalog().module(task.module_id)
            own, around = _task_words(task, module)
            score = 2 * len(words & own) + len(words & around) if words else 0
            if words & _words(module.key):
                score += 3  # he named the module
            if words and score == 0:
                continue
            scored.append((task.id in recent, -score, task.minutes, task.id, task))
        scored.sort(key=lambda s: s[:4])
        return [{**_task_json(s[-1]), "done_recently": s[0]} for s in scored[:limit]]

    # Sessions

    def start(self, ctx: OwnerContext, workspace_id: str, task_id: str, request_id: str) -> dict:
        """Make the starter folder, the workshop and the watched link. Idempotent by request."""
        request_id = clean_text(request_id, "The request id", 200)
        with self.db.read() as conn:
            done = conn.execute(
                "SELECT * FROM practice_sessions WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
            if done is not None:
                return self._json(conn, done)
            require_workspace(conn, ctx, workspace_id)
        self._sync(ctx)
        with self.db.read() as conn:
            open_one = _active(conn, ctx)
        if open_one is not None:
            raise DomainError(
                "conflict",
                f'"{open_one["title"]}" is still open. Finish or end it before starting another.',
                details={"session_id": open_one["id"]},
            )
        task = self._task(task_id, ctx)
        module = self.catalog().module(task.module_id)
        project = self.catalog().project(task.project_id)
        current = C.version(project, task)
        if task.written_for != current:
            raise DomainError(
                "conflict",
                "This task was written for an older version of its code and needs a check first.",
                details={"task_id": task.id},
            )
        starter = apply_edits(project, task)
        folder = prepare(project, module, task, self.base_dir, self.clock.now().date())
        try:
            root = checked_root(str(folder), self.data_dir)
            workshop = self.workshops.create_prepared(
                ctx,
                workspace_id,
                f"practice:{request_id}",
                title=task.title,
                brief=f"{project.title} · {module.title}. {task.brief}",
                steps=[
                    {
                        "title": step.title,
                        "task": step.task,
                        "checks": list(step.checks),
                        "files": list(step.files),
                        "hints": list(step.hints),
                        "reference": starter.references.get(i, ""),
                    }
                    for i, step in enumerate(task.steps, 1)
                ],
            )
            link = self.ide.link(
                ctx,
                f"practice-link:{request_id}",
                target_kind="workshop",
                target_id=workshop["id"],
                label=folder.name,
                mode="watch",
                root_path=str(root),
            )
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        now = stamp(self.clock.now())
        new_id = uuid.uuid4().hex
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO practice_sessions (id, owner_id, workspace_id, workshop_id, link_id,"
                " thread_id, project_id, module_id, task_id, kind, title, folder, written_for,"
                " request_id, state, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
                (
                    new_id, ctx.owner_id, workspace_id, workshop["id"], link["id"],
                    link["thread_id"], project.id, module.id, task.id, task.kind, task.title,
                    str(folder), current, request_id, now, now,
                ),
            )  # fmt: skip
            return self._json(conn, _session(conn, ctx, new_id))

    def end(self, ctx: OwnerContext, session_id: str) -> dict:
        """He stops before finishing. The folder stays where it is; the link stops watching."""
        with self.db.write() as conn:
            row = _session(conn, ctx, session_id)
            if row["state"] == "active":
                now = stamp(self.clock.now())
                conn.execute(
                    "UPDATE practice_sessions SET state = 'ended', ended_at = ?, updated_at = ?"
                    " WHERE id = ?",
                    (now, now, session_id),
                )
        if row["state"] == "active" and row["link_id"]:
            try:
                self.ide.set_state(ctx, row["link_id"], "ended")
            except DomainError:
                pass  # the link was already ended from the editor
        return self.get(ctx, session_id)

    def get(self, ctx: OwnerContext, session_id: str) -> dict:
        self._sync(ctx)
        with self.db.read() as conn:
            return self._json(conn, _session(conn, ctx, session_id))

    def list(self, ctx: OwnerContext, limit: int = 20) -> list[dict]:
        self._sync(ctx)
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM practice_sessions WHERE owner_id = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (ctx.owner_id, max(1, min(limit, 100))),
            ).fetchall()
            return [self._json(conn, row) for row in rows]

    def active(self, ctx: OwnerContext) -> dict | None:
        self._sync(ctx)
        with self.db.read() as conn:
            row = _active(conn, ctx)
            return None if row is None else self._json(conn, row)

    def _sync(self, ctx: OwnerContext) -> None:
        """A session whose workshop finished is finished too."""
        with self.db.write() as conn:
            rows = conn.execute(
                "SELECT p.id, p.link_id FROM practice_sessions p JOIN workshops w"
                " ON w.id = p.workshop_id WHERE p.owner_id = ? AND p.state = 'active'"
                " AND w.state = 'finished'",
                (ctx.owner_id,),
            ).fetchall()
            now = stamp(self.clock.now())
            for row in rows:
                conn.execute(
                    "UPDATE practice_sessions SET state = 'finished', ended_at = ?, updated_at = ?"
                    " WHERE id = ?",
                    (now, now, row["id"]),
                )
        for row in rows:
            if row["link_id"]:
                try:
                    self.ide.set_state(ctx, row["link_id"], "ended")
                except DomainError:
                    pass

    def _json(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
        task = find_task(conn, row["owner_id"], row["task_id"], self.catalog())
        module = self.catalog().module(task.module_id) if task else None
        workshop = None
        if row["workshop_id"]:
            w = conn.execute(
                "SELECT state FROM workshops WHERE id = ?", (row["workshop_id"],)
            ).fetchone()
            steps = conn.execute(
                "SELECT ordinal, title, state FROM workshop_steps WHERE workshop_id = ?"
                " ORDER BY ordinal",
                (row["workshop_id"],),
            ).fetchall()
            workshop = {
                "id": row["workshop_id"],
                "state": w["state"] if w else None,
                "steps": [dict(s) for s in steps],
            }
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "task_id": row["task_id"],
            "written_by": _written_by(row["task_id"]),
            "project_id": row["project_id"],
            "module_id": row["module_id"],
            "kind": row["kind"],
            "title": row["title"],
            "folder": row["folder"],
            "state": row["state"],
            "thread_id": row["thread_id"],
            "link_id": row["link_id"],
            "workshop": workshop,
            "scope": list(module.scope) if module else [],
            "reading": list(module.reading) if module else [],
            "stale": task is None or task.written_for != row["written_for"],
            "created_at": row["created_at"],
            "ended_at": row["ended_at"],
        }

    # Wishes: things he asked to practise that the catalogue doesn't have yet

    def wish(self, ctx: OwnerContext, text: str, closest_task_id: str | None = None) -> dict:
        text = clean_text(text, "The wish", 500)
        if closest_task_id is not None:
            self._task(closest_task_id)
        with self.db.write() as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM practice_wishes WHERE owner_id = ? AND state = 'open'",
                (ctx.owner_id,),
            ).fetchone()[0]
            if count >= MAX_WISHES:
                raise DomainError("conflict", "There are already 50 open wishes.")
            same = conn.execute(
                "SELECT id FROM practice_wishes WHERE owner_id = ? AND state = 'open'"
                " AND lower(text) = lower(?)",
                (ctx.owner_id, text),
            ).fetchone()
            now = stamp(self.clock.now())
            wish_id = same["id"] if same else uuid.uuid4().hex
            if same is None:
                conn.execute(
                    "INSERT INTO practice_wishes (id, owner_id, text, closest_task_id, state,"
                    " created_at, updated_at) VALUES (?, ?, ?, ?, 'open', ?, ?)",
                    (wish_id, ctx.owner_id, text, closest_task_id, now, now),
                )
            row = conn.execute(
                "SELECT id, text, closest_task_id, state, created_at FROM practice_wishes"
                " WHERE id = ?",
                (wish_id,),
            ).fetchone()
            return dict(row)

    def wishes(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT id, text, closest_task_id, state, created_at FROM practice_wishes"
                " WHERE owner_id = ? ORDER BY created_at DESC",
                (ctx.owner_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def set_wish(self, ctx: OwnerContext, wish_id: str, state: str) -> dict:
        if state not in ("open", "done", "dropped"):
            raise DomainError("invalid", "A wish is open, done or dropped.")
        with self.db.write() as conn:
            cur = conn.execute(
                "UPDATE practice_wishes SET state = ?, updated_at = ?"
                " WHERE id = ? AND owner_id = ?",
                (state, stamp(self.clock.now()), wish_id, ctx.owner_id),
            )
            if cur.rowcount == 0:
                raise not_found("wish")
        return next(w for w in self.wishes(ctx) if w["id"] == wish_id)

    # What chat turns see

    def context_block(self, ctx: OwnerContext, thread_id: str) -> str:
        """For the tutor chat of a project task: the task, its scope, and where he is."""
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM practice_sessions WHERE owner_id = ? AND thread_id = ?"
                " ORDER BY created_at DESC LIMIT 1",
                (ctx.owner_id, thread_id),
            ).fetchone()
            if row is None:
                return ""
            step = conn.execute(
                "SELECT ordinal, title, task, files_json FROM workshop_steps"
                " WHERE workshop_id = ? AND state = 'current'",
                (row["workshop_id"],),
            ).fetchone()
            total = conn.execute(
                "SELECT COUNT(*) FROM workshop_steps WHERE workshop_id = ?", (row["workshop_id"],)
            ).fetchone()[0]
            task = find_task(conn, ctx.owner_id, row["task_id"], self.catalog())
            answer = _original_is_answer(conn, ctx.owner_id, row["task_id"])
        if task is None:
            return ""
        module = self.catalog().module(task.module_id)
        project = self.catalog().project(task.project_id)
        lines = [
            "## Project task",
            f"{project.title} · {module.title} · {task.title} ({task.kind}, about"
            f" {task.minutes} minutes). State: {row['state']}. Folder: {row['folder']}",
            f"Scope: only {', '.join(module.scope)}. Talk about and review files in scope."
            " Everything else in the project is context; don't send him there.",
            f"Read in this order: {', '.join(Path(p).name for p in module.reading)}",
        ]
        if module.reads_from:
            lines.append(
                "It uses (read-only): "
                + ", ".join(
                    f"{Path(r['path']).name} ({r.get('why', '')})" for r in module.reads_from
                )
            )
        lines.append(maps.plumbing(project, module))
        lines.append(f"Teaches: {', '.join(task.teaches)}")
        if step is not None:
            lines.append(
                f"Now on step {step['ordinal']} of {total}: {step['title']}. {step['task']}"
            )
        outside = _changed_outside(Path(row["folder"]), module)
        if outside:
            lines.append(
                "He changed files outside the scope: "
                + ", ".join(outside[:8])
                + ". Mention it once, plainly, and don't review them."
            )
        reference = (
            "The original code is the private reference: compare against it, never paste it."
            if answer
            else "You wrote this task to try another design than the original's; the original"
            " is context for how the module looks now, not the answer. Never paste it."
        )
        lines.append(
            "Hints come from the workshop's ladder (nudge, pointer, worked step); give one rung"
            f" at a time and don't write the step for him. {reference} {JUDGING}"
        )
        if row["state"] == "finished" or step is None:
            if task.ask:
                lines.append("He has finished. Ask, one at a time: " + " | ".join(task.ask))
            if module.left_out:
                lines.append("Left out on purpose, good next steps: " + "; ".join(module.left_out))
        return "\n".join(lines)

    def signal_line(self, ctx: OwnerContext, workspace_id: str) -> str:
        """For study chats: an open task to mention, or one task that fits recent study."""
        self._sync(ctx)
        with self.db.read() as conn:
            open_one = _active(conn, ctx)
            if open_one is not None:
                return (
                    "## Project task\n"
                    f"He has a project task open: {open_one['title']} (in {open_one['folder']})."
                    " Don't offer another until it's finished or he ends it."
                )
            waiting = conn.execute(
                "SELECT d.task_id, d.card_json FROM practice_drafts d WHERE d.owner_id = ?"
                " AND d.workspace_id = ? AND d.state = 'ready' AND NOT EXISTS (SELECT 1 FROM"
                " practice_sessions p WHERE p.owner_id = d.owner_id AND p.task_id = d.task_id)"
                " ORDER BY d.updated_at DESC LIMIT 1",
                (ctx.owner_id, workspace_id),
            ).fetchone()
            if waiting is not None:
                title = json.loads(waiting["card_json"])["title"]
                return (
                    "## Project task\n"
                    f"The task you wrote for him is ready and not started: {title}"
                    f" ({waiting['task_id']}). Mention it once if he asks what to practise;"
                    " start_project_task starts it."
                )
            topics = [
                r[0]
                for r in conn.execute(
                    "SELECT statement || ' ' || topic FROM misconceptions WHERE owner_id = ?"
                    " AND workspace_id = ? AND state IN ('open', 'repairing')"
                    " ORDER BY updated_at DESC LIMIT 5",
                    (ctx.owner_id, workspace_id),
                )
            ]
            since = stamp(self.clock.now() - timedelta(days=7))
            topics += [
                r[0]
                for r in conn.execute(
                    "SELECT title FROM library_nodes WHERE owner_id = ? AND workspace_id = ?"
                    " AND kind = 'study_guide' AND trashed_at IS NULL AND created_at >= ?"
                    " ORDER BY created_at DESC LIMIT 5",
                    (ctx.owner_id, workspace_id, since),
                )
            ]
        if not topics:
            return ""
        fits = self.find(ctx, " ".join(topics), limit=1)
        if not fits or fits[0]["done_recently"]:
            return ""
        best = fits[0]
        return (
            "## Project task\n"
            f"A hands-on task fits what he's been studying: {best['title']} ({best['id']},"
            f" {best['project']} · {best['module']}, about {best['minutes']} minutes)."
            " Offer it once, when a guide or a repeated mistake makes it timely; don't push."
            " start_project_task starts it if he says yes."
        )

    # Lookups

    def _project(self, project_id: str) -> C.Project:
        try:
            return self.catalog().project(project_id)
        except KeyError:
            raise not_found("practice project") from None

    def _module(self, module_id: str) -> C.Module:
        try:
            return self.catalog().module(module_id)
        except KeyError:
            raise not_found("practice module") from None

    def _task(self, task_id: str, ctx: OwnerContext | None = None) -> C.Task:
        """A catalogue task, or (with ctx) one of his ready drafts."""
        try:
            return self.catalog().task(task_id)
        except KeyError:
            pass
        if ctx is not None:
            with self.db.read() as conn:
                task = find_task(conn, ctx.owner_id, task_id, self.catalog(), ready_only=True)
            if task is not None:
                return task
        raise not_found("practice task")

    # Drafts: tasks the assistant writes itself

    def draft(
        self, ctx: OwnerContext, workspace_id: str, module_id: str, ask: str, request_id: str
    ) -> dict:
        """Queue one drafted task for a module. The job writes and checks it (drafts.py)."""
        request_id = clean_text(request_id, "The request id", 200)
        ask = clean_text(ask, "What the task should practise", 1_000)
        module = self._module(module_id)
        with self.db.write() as conn:
            done = conn.execute(
                "SELECT * FROM practice_drafts WHERE owner_id = ? AND request_id = ?",
                (ctx.owner_id, request_id),
            ).fetchone()
            if done is not None:
                return self._draft_json(done)
            require_workspace(conn, ctx, workspace_id)
            preparing = conn.execute(
                "SELECT COUNT(*) FROM practice_drafts WHERE owner_id = ? AND state = 'preparing'",
                (ctx.owner_id,),
            ).fetchone()[0]
            if preparing >= MAX_PREPARING:
                raise DomainError("conflict", "Three tasks are already being written; wait.")
            draft_id = uuid.uuid4().hex
            now = stamp(self.clock.now())
            conn.execute(
                "INSERT INTO practice_drafts (id, owner_id, workspace_id, module_id, task_id, ask,"
                " state, request_id, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'preparing', ?, ?, ?)",
                (
                    draft_id, ctx.owner_id, workspace_id, module.id,
                    f"{module.id}.mine-{draft_id[:6]}", ask, request_id, now, now,
                ),
            )  # fmt: skip
            job_id = queue_in(
                conn, ctx, now, workspace_id, DRAFT_JOB, {"draft_id": draft_id},
                f"practice-draft:{draft_id}",
            )  # fmt: skip
            conn.execute("UPDATE practice_drafts SET job_id = ? WHERE id = ?", (job_id, draft_id))
            return self._draft_json(_draft(conn, ctx, draft_id))

    def drafts(self, ctx: OwnerContext, limit: int = 20) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM practice_drafts WHERE owner_id = ? AND state != 'dropped'"
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (ctx.owner_id, max(1, min(limit, 100))),
            ).fetchall()
            return [self._draft_json(row) for row in rows]

    def get_draft(self, ctx: OwnerContext, draft_id: str) -> dict:
        with self.db.read() as conn:
            return self._draft_json(_draft(conn, ctx, draft_id))

    def drop_draft(self, ctx: OwnerContext, draft_id: str) -> dict:
        """He doesn't want it. A session already started from it keeps working."""
        with self.db.write() as conn:
            _draft(conn, ctx, draft_id)
            conn.execute(
                "UPDATE practice_drafts SET state = 'dropped', updated_at = ? WHERE id = ?",
                (stamp(self.clock.now()), draft_id),
            )
            return self._draft_json(_draft(conn, ctx, draft_id))

    def _draft_json(self, row: sqlite3.Row) -> dict:
        task = _card_task(self.catalog(), row) if row["card_json"] else None
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "module_id": row["module_id"],
            "task_id": row["task_id"],
            "ask": row["ask"],
            "state": row["state"],
            "problem": row["problem"],
            "original_is_answer": bool(row["original_is_answer"]),
            "task": _task_json(task) if task else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


# How every project task is judged, the catalogue's and the drafted ones alike.
JUDGING = (
    "Judge it the way an interviewer or a tutor reads a design: does the pattern fit, does it"
    " connect to the code around it (who calls it, what it calls), and would it hold up when"
    " the next case is added. Nothing is compiled, run or tested. Stubs are fine (a method"
    ' that returns "charged via Razorpay" is a real answer), and so are missing details the'
    " task doesn't ask for: don't mark those down. Many designs are right; say what works."
    " Flaws and missing cases are things to talk through and teach, not reasons to fail a"
    " check: fail a check only when the design itself doesn't do what the check asks."
)


def review_extra(conn: sqlite3.Connection, workshop_id: str, step_id: str) -> str | None:
    """For a project task's review: how it's judged, the scope, and the original, private."""
    row = conn.execute(
        "SELECT p.owner_id, p.task_id, s.ordinal, s.reference FROM practice_sessions p"
        " JOIN workshop_steps s ON s.workshop_id = p.workshop_id"
        " WHERE p.workshop_id = ? AND s.id = ?",
        (workshop_id, step_id),
    ).fetchone()
    if row is None:
        return None
    catalog = C.load(_CURRENT["root"])
    task = find_task(conn, row["owner_id"], row["task_id"], catalog)
    scope = ", ".join(catalog.module(task.module_id).scope) if task else "the module"
    parts = [
        f"This is a project task. Review only files under: {scope}. Don't mark a check down"
        " for code outside it, and don't ask for tests or edge cases the task leaves out.",
        JUDGING,
    ]
    if row["reference"]:
        if _original_is_answer(conn, row["owner_id"], row["task_id"]):
            parts.append(
                "The original code this step was taken from, private: compare his version with"
                " it (a different but sound approach is fine), never quote it or paste it in"
                f" your messages, and only quote his submission.\n{row['reference']}"
            )
        else:
            parts.append(
                "This task asks for another design than the codebase has. The original code of"
                " these files, private, as context only: it shows what calls in and what the"
                " module looked like, not the answer. Never quote it; only quote his"
                f" submission.\n{row['reference']}"
            )
    return "\n\n".join(parts)


def find_task(
    conn: sqlite3.Connection,
    owner_id: str,
    task_id: str,
    catalog: C.Catalog,
    *,
    ready_only: bool = False,
) -> C.Task | None:
    """A catalogue task, else the owner's drafted one (a dropped draft still serves a session
    started from it), else None."""
    try:
        return catalog.task(task_id)
    except KeyError:
        pass
    row = conn.execute(
        "SELECT * FROM practice_drafts WHERE owner_id = ? AND task_id = ? AND card_json IS NOT"
        " NULL AND state IN ('ready', 'dropped')",
        (owner_id, task_id),
    ).fetchone()
    if row is None or (ready_only and row["state"] != "ready"):
        return None
    return _card_task(catalog, row)


def _card_task(catalog: C.Catalog, row: sqlite3.Row) -> C.Task | None:
    try:
        module = catalog.module(row["module_id"])
        project = catalog.project(module.project_id)
        task = build_card(
            project, module, row["task_id"].rsplit(".", 1)[1], json.loads(row["card_json"])
        )
    except (KeyError, C.CatalogError, LookupError, FileNotFoundError, ValueError):
        return None  # the module changed under it
    return dataclasses.replace(task, written_for=row["written_for"] or "")


def _ready_drafts(conn: sqlite3.Connection, ctx: OwnerContext, catalog: C.Catalog) -> list:
    rows = conn.execute(
        "SELECT * FROM practice_drafts WHERE owner_id = ? AND state = 'ready'", (ctx.owner_id,)
    ).fetchall()
    return [t for t in (_card_task(catalog, r) for r in rows) if t is not None]


def _original_is_answer(conn: sqlite3.Connection, owner_id: str, task_id: str) -> bool:
    row = conn.execute(
        "SELECT original_is_answer FROM practice_drafts WHERE owner_id = ? AND task_id = ?",
        (owner_id, task_id),
    ).fetchone()
    return row is None or bool(row["original_is_answer"])


def _written_by(task_id: str) -> str:
    return "assistant" if task_id.rsplit(".", 1)[-1].startswith("mine-") else "catalogue"


def _draft(conn: sqlite3.Connection, ctx: OwnerContext, draft_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM practice_drafts WHERE id = ? AND owner_id = ?", (draft_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise not_found("drafted task")
    return row


def _active(conn: sqlite3.Connection, ctx: OwnerContext) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM practice_sessions WHERE owner_id = ? AND state = 'active'"
        " ORDER BY created_at DESC LIMIT 1",
        (ctx.owner_id,),
    ).fetchone()


def _session(conn: sqlite3.Connection, ctx: OwnerContext, session_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM practice_sessions WHERE id = ? AND owner_id = ?",
        (session_id, ctx.owner_id),
    ).fetchone()
    if row is None:
        raise not_found("project task")
    return row


def _recent_tasks(conn: sqlite3.Connection, ctx: OwnerContext, clock: Clock) -> set[str]:
    since = stamp(clock.now() - timedelta(days=REPEAT_DAYS))
    return {
        r[0]
        for r in conn.execute(
            "SELECT task_id FROM practice_sessions WHERE owner_id = ? AND created_at >= ?",
            (ctx.owner_id, since),
        )
    }


def _words(text: str) -> set[str]:
    found = set()
    for word in _WORD.findall(text.lower()):
        if word in _STOP:
            continue
        found.add(_stem(word))
    return found


def _stem(word: str) -> str:
    """Enough to match "limiter", "limiting" and "limits" with "limit"."""
    for suffix in ("ing", "er", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _task_words(task: C.Task, module: C.Module) -> tuple[set[str], set[str]]:
    """The task's own words (they count double) and its module's."""
    own = _words(" ".join([task.title, task.brief, *task.teaches]))
    return own, _words(" ".join([module.title, *module.shows])) - own


def _changed_outside(folder: Path, module: C.Module) -> list[str]:
    """Files he changed or added that sit outside the module (git knows the starter)."""
    git = shutil.which("git")
    if git is None or not (folder / ".git").is_dir():
        return []
    try:
        out = subprocess.run(
            [git, "status", "--porcelain", "--untracked-files=all"],
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    paths = [line[3:].split(" -> ")[-1].strip('"') for line in out.splitlines() if line]
    return [
        p
        for p in paths
        if not module.in_scope(p) and not C._ignored(p) and p not in ("TASK.md", ".practice.json")
    ]


def _project_json(project: C.Project) -> dict:
    return {
        "id": project.id,
        "title": project.title,
        "summary": project.summary,
        "stack": project.stack,
        "build": project.build,
        "run": project.run,
        "modules": len(project.modules),
        "tasks": sum(len(m.tasks) for m in project.modules),
    }


def _module_json(module: C.Module) -> dict:
    return {
        "id": module.id,
        "title": module.title,
        "summary": module.summary,
        "scope": list(module.scope),
        "reads_from": list(module.reads_from),
        "reading": list(module.reading),
        "shows": list(module.shows),
        "left_out": list(module.left_out),
    }


def _task_json(task: C.Task) -> dict:
    catalog = C.load(_CURRENT["root"])
    try:
        project = catalog.project(task.project_id).title
        module = catalog.module(task.module_id).title
    except KeyError:
        project, module = task.project_id, task.module_id
    return {
        "id": task.id,
        "written_by": _written_by(task.id),
        "kind": task.kind,
        "title": task.title,
        "brief": task.brief,
        "minutes": task.minutes,
        "teaches": list(task.teaches),
        "steps": [{"title": s.title, "task": s.task, "files": list(s.files)} for s in task.steps],
        "project": project,
        "module": module,
    }
