"""What he does from the editor: check a step or a class, ask about a selection, chat in the
side panel, and see the reviewer's notes on his lines.

Checks go through the reviews that already exist, so nothing is judged twice or differently:
a workshop check is an ordinary workshop submission (kind "file", the files bundled with a
header line each) reviewed by workshop_review, whose quotes must be in the submission; here
those quotes are only placed back on his lines. A DSA check records his code as the session's
code and asks the tutor to look. An interview check is him saying he's done: from then on
the interviewer can see the folder, and the code goes into the transcript so the feedback can
quote it. A study chat gets the code as part of his message.
"""

from __future__ import annotations

import json
import sqlite3

from assistant.continuity.scope import clean_text
from assistant.conversations.service import MAX_MESSAGE_CHARS
from assistant.core.contracts import DomainError, OwnerContext
from assistant.ide import files as F
from assistant.ide.nudges import _open_offer, latest_nudge
from assistant.ide.service import IdeService, _step_files
from assistant.learning.service import MAX_ANSWER

SCOPES = ("step", "file", "class")
MAX_BUNDLE_FILES = 12
MAX_SELECTION = 6_000


class IdeActions:
    def __init__(self, ide: IdeService, services) -> None:
        self.ide = ide
        self.services = services
        self.db = ide.db

    # Checks

    async def check(
        self,
        ctx: OwnerContext,
        link_id: str,
        request_id: str,
        *,
        device_id: str | None = None,
        scope: str = "step",
        path: str | None = None,
        symbol: str | None = None,
        start_line: int | None = None,
        end_line: int | None = None,
    ) -> dict:
        if scope not in SCOPES:
            raise DomainError("invalid", f"Check a {', '.join(SCOPES)}.")
        with self.db.read() as conn:
            link = self.ide._link(conn, ctx, link_id, device_id)
            if link["state"] == "ended":
                raise DomainError("conflict", "This link has ended. Link the folder again.")
            parts = self._parts(conn, link, scope, path, symbol, start_line, end_line)
        bundle = _bundle(parts)
        what = _describe(parts, symbol)
        kind = link["target_kind"]
        result: dict = {"kind": kind}
        record = {
            "scope": scope,
            "revisions": {p["path"]: p["revision"] for p in parts},
            "ranges": {p["path"]: [p["start"], p["end"]] for p in parts},
        }
        if kind == "workshop":
            workshops = self.services.workshops
            with self.db.read() as conn:
                step = conn.execute(
                    "SELECT id FROM workshop_steps WHERE workshop_id = ? AND state = 'current'",
                    (link["target_id"],),
                ).fetchone()
            if step is None:
                raise DomainError("conflict", "This workshop has no step open to check.")
            if len(bundle) > MAX_ANSWER:
                raise DomainError("too_large", "That's too much code for one check. Check a file.")
            filename = parts[0]["path"] if len(parts) == 1 else f"{len(parts)} files"
            workshop = workshops.submit(
                ctx, step["id"], bundle, "file", f"ide-check:{request_id}", filename=filename
            )
            current = next(s for s in workshop["steps"] if s["id"] == step["id"])
            record["submission_id"] = current["submissions"][-1]["id"]
            record["step_id"] = step["id"]
            result["submission_id"] = record["submission_id"]
        elif kind == "dsa":
            code = bundle if len(parts) > 1 else parts[0]["text"]
            if len(code) > 12_000:
                raise DomainError("too_large", "Code is at most 12,000 characters. Check one file.")
            self.services.dsa.sessions.add_code(ctx, link["target_id"], code=code)
            text = f"I've written my code in {what}. Can you look at it?"
            result["turn"] = self._turn(ctx, link, text, f"ide-check:{request_id}")
        elif kind == "interview":
            with self.db.write() as conn:
                conn.execute("UPDATE ide_links SET revealed = 1 WHERE id = ?", (link_id,))
            text = _with_code("I'm done. Here's my code from my editor", parts)
            result["turn"] = self._turn(ctx, link, text, f"ide-check:{request_id}")
        else:
            text = _with_code(f"Can you check {what}?", parts)
            result["turn"] = self._turn(ctx, link, text, f"ide-check:{request_id}")
        if "turn" in result:
            record["turn_id"] = result["turn"]["turn_id"]
        with self.db.write() as conn:
            self.ide._event(conn, ctx, link_id, "check", record)
        return result

    def _parts(
        self,
        conn: sqlite3.Connection,
        link: sqlite3.Row,
        scope: str,
        path: str | None,
        symbol: str | None,
        start_line: int | None,
        end_line: int | None,
    ) -> list[dict]:
        """The files (or the part of one file) a check covers, from what the app was sent."""
        if scope in ("file", "class"):
            if not path:
                raise DomainError("invalid", "Say which file to check.")
            found = self.ide.text(conn, link["id"], path)
            if found is None:
                raise DomainError("not_found", "The app hasn't been sent that file. Save it first.")
            text, revision = found
            lines = text.splitlines()
            start, end = 1, max(len(lines), 1)
            if scope == "class":
                if start_line and end_line and 1 <= start_line <= end_line:
                    start, end = start_line, min(end_line, len(lines))
                elif symbol:
                    span = F.symbol_range(text, symbol)
                    if span is None:
                        raise DomainError("not_found", f"No class or function {symbol} was found.")
                    start, end = span
                else:
                    raise DomainError("invalid", "Say which class or lines to check.")
                text = "\n".join(lines[start - 1 : end])
            return [{"path": F.clean_path(path), "text": text, "revision": revision,
                     "start": start, "end": end}]  # fmt: skip
        listing = [f for f in self.ide.tree(conn, link["id"]) if f["size"]]
        names = [f["path"] for f in listing]
        if link["target_kind"] == "workshop":
            expected = [f["path"] for f in _step_files(conn, link["target_id"])]
            chosen = [p for p in expected if p in names]
            if not chosen:
                # No files listed (or none made yet): what changed since the last check.
                changed = _changed_since_check(conn, link["id"], listing)
                chosen = changed or names
        else:
            chosen = _changed_since_check(conn, link["id"], listing) or names
        if not chosen:
            raise DomainError("invalid", "There is no code in the linked folder yet. Save a file.")
        if len(chosen) > MAX_BUNDLE_FILES:
            raise DomainError(
                "too_large",
                f"That's {len(chosen)} files. Check a file or a class instead (at most"
                f" {MAX_BUNDLE_FILES} at once).",
            )
        parts = []
        for name in chosen:
            text, revision = self.ide.text(conn, link["id"], name) or ("", 0)
            parts.append({"path": name, "text": text, "revision": revision, "start": 1,
                          "end": max(len(text.splitlines()), 1)})  # fmt: skip
        return parts

    # Asking and chatting from the side panel

    def ask(
        self,
        ctx: OwnerContext,
        link_id: str,
        text: str,
        request_id: str,
        *,
        device_id: str | None = None,
        path: str | None = None,
        start_line: int | None = None,
        end_line: int | None = None,
    ) -> dict:
        text = clean_text(text, "Your message", 4_000)
        with self.db.read() as conn:
            link = self.ide._link(conn, ctx, link_id, device_id)
            if path and link["revealed"]:
                found = self.ide.text(conn, link_id, path)
                if found is None:
                    raise DomainError("not_found", "The app hasn't been sent that file. Save it.")
                lines = found[0].splitlines()
                start = max(1, start_line or 1)
                end = min(len(lines), end_line or start)
                excerpt = F.numbered(found[0], start, end)[:MAX_SELECTION]
                text = (
                    f"{text}\n\nIn {F.clean_path(path)}, lines {start}-{end}:\n```\n{excerpt}\n```"
                )
        return self._turn(ctx, link, text, request_id)

    def messages(self, ctx: OwnerContext, link_id: str, device_id: str | None = None) -> dict:
        with self.db.read() as conn:
            link = self.ide._link(conn, ctx, link_id, device_id)
        return self.services.conversations.messages(ctx, link["thread_id"])

    def turn_events(self, ctx: OwnerContext, link_id: str, turn_id: str, after_seq: int, device_id):
        with self.db.read() as conn:
            link = self.ide._link(conn, ctx, link_id, device_id)
            turn = conn.execute(
                "SELECT thread_id FROM turns WHERE id = ? AND owner_id = ?", (turn_id, ctx.owner_id)
            ).fetchone()
        if turn is None or turn["thread_id"] != link["thread_id"]:
            raise DomainError("not_found", "That turn was not found.")
        return self.services.conversations.events(ctx, turn_id, after_seq)

    def _turn(self, ctx: OwnerContext, link: sqlite3.Row, text: str, request_id: str) -> dict:
        if not link["thread_id"]:
            raise DomainError("conflict", "This link has no chat. Link the folder again.")
        if len(text) > MAX_MESSAGE_CHARS:
            raise DomainError("too_large", "That's too much code for one message. Check a file.")
        started = self.services.conversations.start(ctx, link["thread_id"], text, request_id)
        return {"turn_id": started["turn_id"], "thread_id": link["thread_id"]}

    # What the editor shows: the step, notes on lines, an offer, a nudge

    def state(self, ctx: OwnerContext, link_id: str, device_id: str | None = None) -> dict:
        from assistant.ide.service import link_json

        with self.db.read() as conn:
            link = self.ide._link(conn, ctx, link_id, device_id)
            out = {"link": link_json(conn, link), "step": None, "check": None, "notes": []}
            have = {f["path"] for f in self.ide.tree(conn, link_id)}
            if link["target_kind"] == "workshop":
                out["step"] = _step_state(conn, link["target_id"], have)
            check = conn.execute(
                "SELECT data_json, created_at FROM ide_events WHERE link_id = ? AND kind = 'check'"
                " ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (link_id,),
            ).fetchone()
            if check is not None:
                data = json.loads(check["data_json"])
                out["check"] = {"at": check["created_at"], "scope": data.get("scope"),
                                "turn_id": data.get("turn_id")}  # fmt: skip
                if data.get("submission_id"):
                    review = _review(conn, data["submission_id"])
                    out["check"].update(review["status"])
                    out["notes"] = self._notes(conn, link_id, data, review)
            out["offer"] = _open_offer(conn, link_id, self.ide.clock.now())
            settings = self.ide.settings(ctx)
            # What the extension needs to work out stuck signals on his Mac.
            out["watching"] = {
                "nudges": settings["nudges"] and link["target_kind"] != "interview",
                "stuck_minutes": settings["stuck_minutes"],
                "excludes": settings["excludes"] + json.loads(link["excludes_json"]),
                "pastes": link["target_kind"] == "interview",
            }
            out["nudge"] = latest_nudge(conn, link_id)
            running = conn.execute(
                "SELECT id FROM turns WHERE thread_id = ? AND state = 'running'",
                (link["thread_id"],),
            ).fetchone()
            out["running_turn_id"] = running["id"] if running else None
        return out

    def _notes(self, conn: sqlite3.Connection, link_id: str, check: dict, review: dict) -> list:
        """Each reviewed check, placed on the lines its quote came from (in the version that
        was checked), or left unplaced when it quotes nothing."""
        notes = []
        for item in review["results"][: F.MAX_FILES]:
            note = {
                "check": item["check"], "result": item["result"], "message": item["message"],
                "path": None, "line": None, "end_line": None,
            }  # fmt: skip
            for path, revision in check.get("revisions", {}).items():
                found = self.ide.text(conn, link_id, path, revision)
                if found is None or not item["quote"]:
                    continue
                start, _ = check.get("ranges", {}).get(path, [1, 0])
                lines = found[0].splitlines()[start - 1 :]
                span = F.locate("\n".join(lines), item["quote"])
                if span is not None:
                    note.update(path=path, line=span[0] + start - 1, end_line=span[1] + start - 1)
                    break
            notes.append(note)
        return notes[:30]


# Helpers


def _bundle(parts: list[dict]) -> str:
    return "\n\n".join(f"=== {p['path']} ===\n{p['text']}" for p in parts)


def _describe(parts: list[dict], symbol: str | None) -> str:
    if len(parts) == 1:
        part = parts[0]
        if symbol:
            return f"{symbol} in {part['path']}"
        if part["start"] > 1 or part["end"] < len(part["text"].splitlines()) + part["start"] - 1:
            return f"{part['path']} lines {part['start']}-{part['end']}"
        return part["path"]
    return ", ".join(p["path"] for p in parts)


def _with_code(lead: str, parts: list[dict]) -> str:
    blocks = [
        f"{p['path']}"
        + (f" (lines {p['start']}-{p['end']})" if p["start"] > 1 else "")
        + f":\n```\n{p['text']}\n```"
        for p in parts
    ]
    return f"{lead}:\n\n" + "\n\n".join(blocks)


def _changed_since_check(conn: sqlite3.Connection, link_id: str, listing: list[dict]) -> list[str]:
    event = conn.execute(
        "SELECT data_json FROM ide_events WHERE link_id = ? AND kind = 'check'"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (link_id,),
    ).fetchone()
    if event is None:
        return [f["path"] for f in listing if f["revision"] > 1 or f["size"]]
    seen = json.loads(event["data_json"]).get("revisions", {})
    return [f["path"] for f in listing if seen.get(f["path"]) != f["revision"]]


def _step_state(conn: sqlite3.Connection, workshop_id: str, have: set[str]) -> dict | None:
    step = conn.execute(
        "SELECT s.*, w.title AS workshop_title, (SELECT COUNT(*) FROM workshop_steps"
        " WHERE workshop_id = s.workshop_id) AS total FROM workshop_steps s"
        " JOIN workshops w ON w.id = s.workshop_id WHERE s.workshop_id = ? AND s.state = 'current'",
        (workshop_id,),
    ).fetchone()
    if step is None:
        return None
    return {
        "id": step["id"],
        "workshop": step["workshop_title"],
        "ordinal": step["ordinal"],
        "total": step["total"],
        "title": step["title"],
        "task": step["task"],
        "checks": json.loads(step["checks_json"]),
        "files": [{**f, "exists": f["path"] in have} for f in json.loads(step["files_json"])],
        "hints_used": step["hints_used"],
        "hints_total": len(json.loads(step["hints_json"])),
    }


def _review(conn: sqlite3.Connection, submission_id: str) -> dict:
    row = conn.execute(
        "SELECT s.state, s.results_json, s.summary, st.checks_json FROM workshop_submissions s"
        " JOIN workshop_steps st ON st.id = s.step_id WHERE s.id = ?",
        (submission_id,),
    ).fetchone()
    if row is None:
        return {"status": {"state": "gone"}, "results": []}
    checks = json.loads(row["checks_json"])
    results = [
        {**r, "check": checks[r["index"]] if r["index"] < len(checks) else ""}
        for r in json.loads(row["results_json"])
    ]
    met = sum(r["result"] == "met" for r in results)
    status = {"state": row["state"], "summary": row["summary"], "met": met, "of": len(checks)}
    return {"status": status, "results": results}
