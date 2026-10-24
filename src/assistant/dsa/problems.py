"""Opening a problem: from the saved copy, from LeetCode, or from text the owner gives.

`open` never raises for a fetch that fails. It returns either the problem or a failure the UI
shows as one line with ways forward, in order: capture the page with the Chrome extension
(how premium problems come in), paste it, or start from the assistant's memory once the owner
confirms the title. A problem fetched once is kept, so opening it again needs no network.

LeetCode is reached only when the owner asks, at most `daily_limit` times a day, and after a
block or rate limit not again for an hour. The problem list is kept locally and refreshed at
most once a week, or when a number isn't in it.
"""

from __future__ import annotations

import difflib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta

from assistant.continuity.scope import clean_text
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.dsa.budget import budget
from assistant.dsa.leetcode import (
    HOST,
    IndexEntry,
    LeetCodeClient,
    LeetCodeError,
    Problem,
    from_text,
    parse_ref,
    slugify,
)
from assistant.jobs.service import JobService

BRIEF_JOB = "dsa.brief"
DAILY_LIMIT = 30
BLOCK_HOURS = 1
INDEX_DAYS = 7
MAX_STATEMENT = 20_000
MAX_PASTE = 60_000
MEMORY_NOTE = (
    "Not fetched: the assistant is working from its memory of this problem. Read the exact"
    " statement and constraints on your screen; they may differ."
)
WAYS = {
    "capture": "Open the problem in Chrome and press the capture button.",
    "paste": "Paste the problem text here.",
    "memory": "Start from the assistant's memory of the problem, once you confirm the title.",
    "retry": "Try again in a moment.",
}


def _failure(reason: str, message: str, *, entry: IndexEntry | None = None, **extra) -> dict:
    ways = ["capture", "paste"]
    if reason in ("unreachable",):
        ways.insert(0, "retry")
    memory = None
    if entry is not None:
        memory = {"number": entry.number, "title": entry.title, "slug": entry.slug}
        ways.append("memory")
    elif extra.get("number") is not None:
        ways.append("memory")
    return {
        "found": False,
        "failure": {
            "reason": reason,
            "message": message,
            "ways": [{"way": w, "text": WAYS[w]} for w in ways],
            "url": f"https://{HOST}/problems/{entry.slug}/" if entry else None,
            "memory": memory,
            "suggestions": extra.get("suggestions", []),
        },
    }


class ProblemService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        jobs: JobService,
        client: LeetCodeClient | None = None,
        *,
        enabled: bool = True,
        daily_limit: int = DAILY_LIMIT,
    ) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs
        self.client = client or LeetCodeClient()
        self.enabled = enabled
        self.daily_limit = daily_limit

    # Opening

    async def open(self, ctx: OwnerContext, ref_text: str) -> dict:
        try:
            ref = parse_ref(ref_text)
        except LeetCodeError as exc:
            return _failure(exc.reason, exc.message)
        with self.db.read() as conn:
            cached = _cached(conn, ctx, number=ref.number, slug=ref.slug or _named(ref.name))
        if cached is not None:
            return {"found": True, "cached": True, "problem": self.get(ctx, cached)}
        if not self.enabled:
            return _failure(
                "off", "Fetching from LeetCode is turned off (ASSISTANT_LEETCODE=off).",
                number=ref.number,
            )  # fmt: skip
        entry, failure = await self._entry(ref)
        if failure is not None:
            return failure
        with self.db.read() as conn:
            cached = _cached(conn, ctx, number=entry.number, slug=entry.slug)
        if cached is not None:
            return {"found": True, "cached": True, "problem": self.get(ctx, cached)}
        if entry.premium:
            return _failure(
                "premium",
                f"{entry.number}. {entry.title} is a premium problem, so I can't fetch it"
                " without your login.",
                entry=entry,
            )
        problem = None
        for attempt in range(2):
            refused = self._allowance()
            if refused is not None:
                return _failure(*refused, entry=entry)
            try:
                problem = await self.client.problem(entry.slug)
                break
            except LeetCodeError as exc:
                if exc.reason == "blocked":
                    self._set("blocked_until", stamp(self.clock.now() + timedelta(hours=1)))
                if exc.reason != "unreachable" or attempt == 1:
                    return _failure(exc.reason, exc.message, entry=entry)
        assert problem is not None
        with self.db.read() as conn:
            # A stand-in from memory becomes the real problem, keeping its sessions.
            stand_in = _cached(conn, ctx, number=problem.number, slug=problem.slug, any_origin=True)
        url = f"https://{HOST}/problems/{problem.slug}/"
        problem_id = self._store(ctx, problem, "leetcode", url, replace=stand_in)
        return {"found": True, "cached": False, "problem": self.get(ctx, problem_id)}

    async def _entry(self, ref) -> tuple[IndexEntry | None, dict | None]:
        """The problem list entry for a reference, refreshing the list when it is old or
        doesn't have it."""
        with self.db.read() as conn:
            entry = _lookup(conn, ref)
        if entry is not None:
            return entry, None
        if ref.slug:
            # A link names the problem directly; the list only adds its number and title.
            return IndexEntry(0, ref.slug, ref.slug.replace("-", " ").title(), "", False), None
        if self._index_fresh(hours=24 if ref.number else 24 * INDEX_DAYS) and not self._empty():
            return None, self._missing(ref)
        refused = self._allowance()
        if refused is not None:
            return None, _failure(*refused, number=ref.number)
        try:
            entries = await self.client.index()
        except LeetCodeError as exc:
            if exc.reason == "blocked":
                self._set("blocked_until", stamp(self.clock.now() + timedelta(hours=BLOCK_HOURS)))
            return None, _failure(exc.reason, exc.message, number=ref.number)
        self._save_index(entries)
        with self.db.read() as conn:
            entry = _lookup(conn, ref)
        return (entry, None) if entry is not None else (None, self._missing(ref))

    def _missing(self, ref) -> dict:
        with self.db.read() as conn:
            if ref.number is not None:
                return _failure("not_found", f"There's no LeetCode problem {ref.number}.")
            titles = [r["title"] for r in conn.execute("SELECT title FROM leetcode_index")]
        close = difflib.get_close_matches(ref.name or "", titles, n=3, cutoff=0.5)
        with self.db.read() as conn:
            suggestions = [
                dict(r)
                for t in close
                for r in conn.execute(
                    "SELECT number, title, difficulty FROM leetcode_index WHERE title = ?", (t,)
                )
            ]
        message = f"I couldn't find a LeetCode problem called {ref.name!r}."
        if suggestions:
            message += " Closest: " + ", ".join(f"{s['number']}. {s['title']}" for s in suggestions)
        return _failure("not_found", message, suggestions=suggestions)

    # Fetch bookkeeping

    def _allowance(self) -> tuple[str, str] | None:
        """None when a request may go out now (and it is counted), else (reason, message)."""
        now = self.clock.now()
        with self.db.write() as conn:
            blocked = _state(conn, "blocked_until")
            if blocked and datetime.fromisoformat(blocked) > now:
                return "blocked", "LeetCode was blocking requests, so I'm waiting an hour."
            day, _, count = (_state(conn, "day") or "::0").partition(":")
            today = now.date().isoformat()
            used = int(count or 0) if day == today else 0
            if used >= self.daily_limit:
                return (
                    "limit",
                    f"That's {self.daily_limit} LeetCode lookups today, the daily limit.",
                )
            _put(conn, "day", f"{today}:{used + 1}")
        return None

    def _set(self, key: str, value: str) -> None:
        with self.db.write() as conn:
            _put(conn, key, value)

    def _index_fresh(self, *, hours: int) -> bool:
        with self.db.read() as conn:
            at = _state(conn, "index_at")
        return bool(at) and datetime.fromisoformat(at) > self.clock.now() - timedelta(hours=hours)

    def _empty(self) -> bool:
        with self.db.read() as conn:
            return conn.execute("SELECT 1 FROM leetcode_index LIMIT 1").fetchone() is None

    def _save_index(self, entries: list[IndexEntry]) -> None:
        with self.db.write() as conn:
            conn.execute("DELETE FROM leetcode_index")
            seen: set[str] = set()
            for e in entries:
                if e.slug in seen:
                    continue
                seen.add(e.slug)
                conn.execute(
                    "INSERT OR REPLACE INTO leetcode_index (number, slug, title, difficulty,"
                    " premium) VALUES (?, ?, ?, ?, ?)",
                    (e.number, e.slug, e.title, e.difficulty, int(e.premium)),
                )
            _put(conn, "index_at", stamp(self.clock.now()))

    # Text the owner gives

    def paste(
        self,
        ctx: OwnerContext,
        text: str,
        *,
        title: str = "",
        number: int | None = None,
        origin: str = "paste",
        url: str | None = None,
    ) -> dict:
        """A pasted or captured problem. Captured page text is cut at LeetCode's page
        furniture, and constraints that lost their superscripts are read as powers of ten."""
        text = str(text).strip()
        if not 20 <= len(text) <= MAX_PASTE:
            raise DomainError("invalid", f"Paste the problem: 20 to {MAX_PASTE:,} characters.")
        title = " ".join(str(title).split())[:200]
        if number is None and title:
            ref = parse_ref(title)
            number = ref.number
        problem = from_text(text, title)
        slug = None
        if url:
            try:
                slug = parse_ref(url).slug
            except LeetCodeError:
                slug = None
        if number is not None or slug:
            with self.db.read() as conn:
                entry = _lookup(conn, parse_ref(url) if slug else parse_ref(str(number)))
            if entry is not None:
                number, slug = entry.number, entry.slug
                problem.title = problem.title if title else entry.title
                problem.difficulty = entry.difficulty
        problem.number, problem.slug = number, slug
        with self.db.read() as conn:
            known = _cached(conn, ctx, number=number, slug=slug, any_origin=True)
        return self.get(ctx, self._store(ctx, problem, origin, url, replace=known))

    def captured(self, ctx: OwnerContext, url: str, title: str, text: str) -> str | None:
        """Hook for the capture extension: a LeetCode problem page becomes a problem."""
        try:
            ref = parse_ref(url)
        except LeetCodeError:
            return None
        if not ref.slug:
            return None
        title = title.split(" - LeetCode")[0].strip()
        try:
            return self.paste(ctx, text, title=title, origin="capture", url=url)["id"]
        except (DomainError, LeetCodeError):
            return None

    def from_memory(self, ctx: OwnerContext, *, title: str, number: int | None = None) -> dict:
        """The owner confirmed the title; the assistant works from its memory of it."""
        title = clean_text(title, "The title", 200)
        slug = None
        with self.db.read() as conn:
            entry = _lookup(conn, parse_ref(str(number))) if number else None
            if entry is not None:
                title, slug = entry.title, entry.slug
            known = _cached(conn, ctx, number=number, slug=slug or slugify(title), any_origin=True)
        if known is not None:
            return self.get(ctx, known)
        problem = Problem(title=title, statement=MEMORY_NOTE, number=number, slug=slug)
        if entry is not None:
            problem.difficulty = entry.difficulty
        return self.get(ctx, self._store(ctx, problem, "memory", None))

    # Storing and reading

    def _store(
        self,
        ctx: OwnerContext,
        problem: Problem,
        origin: str,
        url: str | None,
        *,
        replace: str | None = None,
    ) -> str:
        now = stamp(self.clock.now())
        values = (
            origin, problem.number, problem.slug, problem.title[:200], problem.difficulty,
            problem.statement[:MAX_STATEMENT], json.dumps(problem.examples),
            json.dumps(problem.constraints), json.dumps(problem.tags), json.dumps(problem.hints),
            json.dumps(problem.similar), json.dumps(problem.starter), int(problem.premium), url,
        )  # fmt: skip
        with self.db.write() as conn:
            if replace is not None:
                problem_id = replace
                conn.execute(
                    "UPDATE dsa_problems SET origin = ?, number = ?, slug = ?, title = ?,"
                    " difficulty = ?, statement = ?, examples_json = ?, constraints_json = ?,"
                    " tags_json = ?, hints_json = ?, similar_json = ?, starter_json = ?,"
                    " premium = ?, url = ?, updated_at = ? WHERE id = ?",
                    (*values, now, problem_id),
                )
            else:
                problem_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO dsa_problems (id, owner_id, origin, number, slug, title,"
                    " difficulty, statement, examples_json, constraints_json, tags_json,"
                    " hints_json, similar_json, starter_json, premium, url, created_at,"
                    " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (problem_id, ctx.owner_id, *values, now, now),
                )
        self.request_brief(ctx, problem_id)
        return problem_id

    def request_brief(self, ctx: OwnerContext, problem_id: str) -> None:
        with self.db.read() as conn:
            _owned(conn, ctx, problem_id)
            tries = conn.execute(
                "SELECT COUNT(*) FROM dsa_briefs WHERE problem_id = ?", (problem_id,)
            ).fetchone()[0]
        self.jobs.enqueue(
            ctx, None, BRIEF_JOB, {"problem_id": problem_id}, f"dsa-brief:{problem_id}:{tries}"
        )

    def get(self, ctx: OwnerContext, problem_id: str) -> dict:
        with self.db.read() as conn:
            return problem_json(conn, _owned(conn, ctx, problem_id))

    def list(self, ctx: OwnerContext) -> list[dict]:
        with self.db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM dsa_problems WHERE owner_id = ? ORDER BY updated_at DESC",
                (ctx.owner_id,),
            ).fetchall()
            return [problem_json(conn, row, full=False) for row in rows]


# Rows


def _owned(conn: sqlite3.Connection, ctx: OwnerContext, problem_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM dsa_problems WHERE id = ? AND owner_id = ?", (problem_id, ctx.owner_id)
    ).fetchone()
    if row is None:
        raise DomainError("not_found", "That problem was not found.")
    return row


def _named(name: str | None) -> str | None:
    return slugify(name) if name else None


def _cached(
    conn: sqlite3.Connection,
    ctx: OwnerContext,
    *,
    number: int | None = None,
    slug: str | None = None,
    any_origin: bool = False,
) -> str | None:
    """A kept problem with this number or name. A memory stand-in counts only when asked."""
    origins = "" if any_origin else " AND origin != 'memory'"
    for column, value in (("slug", slug), ("number", number)):
        if value is None:
            continue
        row = conn.execute(
            f"SELECT id FROM dsa_problems WHERE owner_id = ? AND {column} = ?{origins}"
            " ORDER BY updated_at DESC LIMIT 1",
            (ctx.owner_id, value),
        ).fetchone()
        if row is not None:
            return row["id"]
    return None


def _lookup(conn: sqlite3.Connection, ref) -> IndexEntry | None:
    if ref.number is not None:
        row = conn.execute(
            "SELECT * FROM leetcode_index WHERE number = ?", (ref.number,)
        ).fetchone()
    elif ref.slug:
        row = conn.execute("SELECT * FROM leetcode_index WHERE slug = ?", (ref.slug,)).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM leetcode_index WHERE slug = ?", (slugify(ref.name or ""),)
        ).fetchone()
    if row is None:
        return None
    return IndexEntry(
        row["number"], row["slug"], row["title"], row["difficulty"], bool(row["premium"])
    )


def _state(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM leetcode_state WHERE key = ?", (key,)).fetchone()
    return None if row is None else row["value"]


def _put(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO leetcode_state (key, value) VALUES (?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def current_brief(conn: sqlite3.Connection, problem_id: str) -> tuple[str, dict | None]:
    """(state, brief): ready with the brief, or pending, no_model or rejected."""
    row = conn.execute(
        "SELECT state, brief_json FROM dsa_briefs WHERE problem_id = ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (problem_id,),
    ).fetchone()
    ready = conn.execute(
        "SELECT brief_json FROM dsa_briefs WHERE problem_id = ? AND state = 'ready'"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (problem_id,),
    ).fetchone()
    if ready is not None:
        return "ready", json.loads(ready["brief_json"])
    return ("pending" if row is None else row["state"]), None


def problem_json(conn: sqlite3.Connection, row: sqlite3.Row, *, full: bool = True) -> dict:
    constraints = json.loads(row["constraints_json"])
    state, brief = current_brief(conn, row["id"])
    data = {
        "id": row["id"],
        "origin": row["origin"],
        "number": row["number"],
        "slug": row["slug"],
        "title": row["title"],
        "label": f"{row['number']}. {row['title']}" if row["number"] else row["title"],
        "difficulty": row["difficulty"],
        "premium": bool(row["premium"]),
        "url": row["url"],
        "brief_state": state,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if full:
        data.update(
            {
                "statement": row["statement"],
                "examples": json.loads(row["examples_json"]),
                "constraints": constraints,
                "tags": json.loads(row["tags_json"]),
                "hints": json.loads(row["hints_json"]),
                "similar": json.loads(row["similar_json"]),
                "starter": json.loads(row["starter_json"]),
                "budget": budget(constraints, guess_powers=row["origin"] in ("capture", "paste")),
            }
        )
    return data
