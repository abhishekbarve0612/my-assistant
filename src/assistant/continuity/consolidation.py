"""The session memory pass (memory research R2): after a session, keep memory current.

When a study session closes, continuity queues one `memory.pass` job per workspace used, next to
the bookmark job. The pass reads that session's conversation, the existing memories that look
related (by key words and, when embeddings are on, by meaning) and the open follow-ups, and
decides, in Mem0's terms, what to **add**, **update** (the fact changed) or **retire** (no longer
true). It also writes the session's summary (an episode, for finding the session later) and, in
the Me space, follow-ups with a date ("doctor on Thursday") that the mentor asks about once.

- With a live model this is one structured call (`memory_pass`, or `memory_pass_me` in the Me
  space). The output is checked: a target or follow-up id must be one it was given, dates must
  be dates. Output that fails twice changes nothing beyond what the rules find.
- Without one (demo mode, budget refused, or output rejected twice), rules handle what the
  owner said outright: "remember that ...", "I prefer ...". The summary is made from his own
  messages.
- A session with fewer than two content words in his messages ("hi", "ok thanks") is skipped
  without a call (chatty's skip gate).

Applying follows the save policy (continuity/memory.save_or_propose): what he stated himself
about learning or work is saved or updated at once, undoable for a week; anything inferred,
personal, sensitive or about other people becomes a proposal he confirms. An operation on a
memory that changed while the pass ran is dropped, never merged. The pass runs once per session
and workspace (memory_passes), so a retried job changes nothing twice.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, timedelta

from assistant.agent import jobs as agent_jobs
from assistant.continuity import recall
from assistant.continuity.memory import (
    LIVE,
    MemoryService,
    key_words,
    own_words,
    read_settings,
    sensitive,
)  # fmt: skip
from assistant.continuity.scope import is_personal_workspace, owner_today
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job
from assistant.retrieval import embeddings

MEMORY_PASS = "memory.pass"
MESSAGES = 40
MESSAGE_CHARS = 700
CANDIDATES = 10
RECENT = 5
# No call, or no usable answer: the rules still keep what he said outright.
FALLBACK_CODES = {
    "budget_exceeded", "budget_not_configured", "budget_blocked", "unpriced", "output_rejected"
}
_WORD = re.compile(r"[\w']+", re.UNICODE)
_FILLER = frozenset(
    """a an and are be bye cool do for good great haha hello hey hi hmm i in is it ja just k
    kk lol me my nice no nope of ok okay on or so sure thank thanks thx the to tq ty wow ya yeah
    yep yes you haan han nahi theek thik accha acha shukriya dhanyavad bas chalo""".split()
)
_REMEMBER = re.compile(
    r"\b(?:please\s+|pls\s+)?remember(?:\s+that)?\s*[:,-]?\s+(?P<what>[^.!?\n]{6,280})",
    re.IGNORECASE,
)
_PREFER = re.compile(
    r"\bI\s+(?P<verb>prefer|like|learn best with|find it easier with)\s+(?P<what>[^.!?\n]{4,200})",
    re.IGNORECASE,
)


def content_words(texts: list[str]) -> int:
    return sum(
        1 for text in texts for w in _WORD.findall(text.lower()) if w not in _FILLER and len(w) > 1
    )


def _session_messages(conn, ctx, workspace_id: str, session_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT m.id, m.thread_id, m.role, m.text, m.created_at FROM messages m JOIN turns t"
        " ON t.id = m.turn_id WHERE t.owner_id = ? AND t.workspace_id = ?"
        " AND t.study_session_id = ? AND m.state = 'complete'"
        # Rehearsals are fiction (companion C3): never evidence about him.
        " AND NOT EXISTS (SELECT 1 FROM threads th WHERE th.id = t.thread_id AND th.simulation = 1)"
        " ORDER BY m.created_at DESC, m.rowid DESC LIMIT ?",
        (ctx.owner_id, workspace_id, session_id, MESSAGES),
    ).fetchall()
    out = []
    for row in reversed(rows):
        text = " ".join(row["text"].split())
        if len(text) > MESSAGE_CHARS:
            text = text[: MESSAGE_CHARS - 3] + "..."
        out.append({"id": row["id"], "thread_id": row["thread_id"], "from": row["role"],
                    "text": text, "at": row["created_at"]})  # fmt: skip
    return out


def _source_message(conn, ctx, messages: list[dict], text: str) -> dict | None:
    """His own message in the session that bears out a memory's text (memory.own_words),
    preferring the one that shares the most key words; None when none does."""
    want = key_words(text)
    best, best_shared = None, 0
    for m in messages:
        if m["from"] != "user" or not m.get("thread_id"):
            continue
        shared = len(want & key_words(m["text"]))
        if shared > best_shared and own_words(conn, ctx, m["thread_id"], m["id"], text):
            best, best_shared = m, shared
    return best


def _candidates(
    conn, ctx, clock, workspace_id, personal: bool, today: date, owner_text: str
) -> list:
    found = recall.recall(
        conn, ctx, workspace_id, personal, today, owner_text, clock=clock, exclude=set(),
        embedder=embeddings.current(),
    )  # fmt: skip
    ids = [m["id"] for m in found][:CANDIDATES]
    scope = "" if personal else " AND personal = 0"
    for row in conn.execute(
        f"SELECT id FROM memory_records WHERE owner_id = ? AND {LIVE}"
        " AND (workspace_id IS NULL OR workspace_id IS ?)" + scope
        + " ORDER BY created_at DESC LIMIT ?",
        (ctx.owner_id, workspace_id, RECENT),
    ):
        if row["id"] not in ids:
            ids.append(row["id"])
    rows = []
    for record_id in ids:
        row = conn.execute("SELECT * FROM memory_records WHERE id = ?", (record_id,)).fetchone()
        rows.append(row)
    return rows


def _open_follow_ups(conn, ctx, workspace_id: str, personal: bool) -> list:
    return conn.execute(
        "SELECT * FROM follow_ups WHERE owner_id = ? AND state IN ('open', 'asked')"
        " AND (workspace_id IS ? OR (personal = 1 AND ?)) ORDER BY due_on LIMIT 10",
        (ctx.owner_id, workspace_id, int(personal)),
    ).fetchall()


def rules(owner_lines: list[str]) -> list[dict]:
    """What he said outright, for demo mode: "remember that ...", "I prefer ..."."""
    ops: list[dict] = []
    for line in owner_lines:
        for match in _REMEMBER.finditer(line):
            what = match["what"].strip().rstrip(",;:")
            ops.append({"op": "add", "kind": "note", "text": what[0].upper() + what[1:],
                        "basis": "stated", "about_others": False, "scope": "everywhere",
                        "event_on": "", "valid_until": "", "target_id": ""})  # fmt: skip
        for match in _PREFER.finditer(line):
            verbs = {"prefer": "Prefers", "like": "Likes"}
            verb = verbs.get(match["verb"].lower(), "Learns best with")
            what = match["what"].strip().rstrip(",;:")
            ops.append({"op": "add", "kind": "preference", "text": f"{verb} {what}.",
                        "basis": "stated", "about_others": False, "scope": "everywhere",
                        "event_on": "", "valid_until": "", "target_id": ""})  # fmt: skip
    return ops[:5]


def rules_summary(owner_lines: list[str]) -> dict:
    def short(text: str, limit: int) -> str:
        text = " ".join(text.split())
        return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"

    asked = [short(line, 90) for line in owner_lines if content_words([line]) >= 2]
    title = short(asked[0] if asked else owner_lines[0], 60)
    text = "He asked about: " + "; ".join(asked[:4]) + "." if asked else "A short session."
    return {"title": title, "text": short(text, 800)}


def problems(data: dict, inputs: dict) -> list[str]:
    """The checks a schema can't express (policies.check_output calls this)."""
    out = []
    targets, follow_ups = set(inputs["targets"]), set(inputs["follow_ups"])
    for i, item in enumerate(data["memories"]):
        if item["op"] != "add" and item["target_id"] not in targets:
            out.append(f"memories[{i}] targets a memory it was not given")
        for field in ("event_on", "valid_until"):
            if item[field]:
                try:
                    date.fromisoformat(item[field])
                except ValueError:
                    out.append(f"memories[{i}].{field} is not a YYYY-MM-DD date")
    for i, item in enumerate(data["follow_ups"]):
        try:
            date.fromisoformat(item["due_on"])
        except ValueError:
            out.append(f"follow_ups[{i}].due_on is not a YYYY-MM-DD date")
    for i, item in enumerate(data["follow_ups_done"]):
        if item["id"] not in follow_ups:
            out.append(f"follow_ups_done[{i}] names a follow-up it was not given")
    return out


async def _run(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    ctx, workspace_id = job.ctx, job.workspace_id
    session_id = job.payload["study_session_id"]
    with db.read() as conn:
        if conn.execute(
            "SELECT 1 FROM memory_passes WHERE study_session_id = ? AND workspace_id = ?",
            (session_id, workspace_id),
        ).fetchone():
            return {"skipped": "already_done"}
        if not read_settings(conn, ctx)["memory_enabled"]:
            return {"skipped": "memory_off"}
        personal = is_personal_workspace(conn, ctx, workspace_id)
        today = owner_today(conn, ctx, clock)
        messages = _session_messages(conn, ctx, workspace_id, session_id)
        owner_lines = [m["text"] for m in messages if m["from"] == "user"]
        too_short = content_words(owner_lines) < 2
        if not too_short:
            candidates = _candidates(
                conn, ctx, clock, workspace_id, personal, today, " ".join(owner_lines)
            )
            open_ups = _open_follow_ups(conn, ctx, workspace_id, personal)
    if too_short:
        _record_pass(db, clock, ctx, workspace_id, session_id, "skipped", {})
        return {"skipped": "too_short"}
    seen = {row["id"]: row["revision"] for row in candidates}
    material = {
        "today": today.isoformat(),
        "space": "Me (personal)" if personal else "learning",
        "messages": [{"from": m["from"], "text": m["text"]} for m in messages],
        "memories": [
            {"id": r["id"], "kind": r["kind"], "text": r["text"], "event_on": r["event_on"] or "",
             "valid_until": r["valid_until"] or "", "basis": r["basis"]}
            for r in candidates
        ],
        "open_follow_ups": [
            {"id": f["id"], "text": f["text"], "due_on": f["due_on"]} for f in open_ups
        ],
    }  # fmt: skip
    result = None
    try:
        result = await agent_jobs.call_policy(
            job, runtime, "memory_pass_me" if personal else "memory_pass",
            "The session, as data:\n" + json.dumps(material, ensure_ascii=False),
            inputs={"targets": list(seen), "follow_ups": [f["id"] for f in open_ups]},
        )  # fmt: skip
    except DomainError as exc:
        if exc.code not in FALLBACK_CODES:
            raise
    if result is not None:
        data, origin = result.data, "model"
    else:
        data = {"memories": rules(owner_lines), "follow_ups": [], "follow_ups_done": [],
                "summary": rules_summary(owner_lines)}  # fmt: skip
        origin = "rules"
    counts = apply(
        db, clock, job, data, origin=origin, seen=seen, personal=personal, today=today,
        messages=messages,
        started_on=(messages[0]["at"][:10] if messages else today.isoformat()),
    )  # fmt: skip
    return {"origin": origin, **counts}


def apply(
    db, clock, job: Job, data: dict, *, origin: str, seen: dict, personal: bool, today: date,
    messages: list[dict], started_on: str,
) -> dict:  # fmt: skip
    """Apply a pass's result in one transaction. Exactly once per session and workspace.
    `messages` are the session's (id, thread_id, from, text), as the pass read them."""
    message_ids = [m["id"] for m in messages]
    ctx, workspace_id = job.ctx, job.workspace_id
    session_id = job.payload["study_session_id"]
    memory = MemoryService(db, clock)
    counts = {"added": 0, "updated": 0, "retired": 0, "proposed": 0, "follow_ups": 0}
    touched: list[str] = []
    with db.write() as conn:
        if conn.execute(
            "SELECT 1 FROM memory_passes WHERE study_session_id = ? AND workspace_id = ?",
            (session_id, workspace_id),
        ).fetchone():
            return counts
        if not read_settings(conn, ctx)["memory_enabled"]:
            return counts
        for item in data["memories"]:
            target = None
            if item["op"] != "add":
                target = conn.execute(
                    f"SELECT * FROM memory_records WHERE id = ? AND owner_id = ? AND {LIVE}",
                    (item["target_id"], ctx.owner_id),
                ).fetchone()
                if target is None or seen.get(target["id"]) != target["revision"]:
                    continue  # changed while the pass ran: dropped, never merged
            scope = workspace_id if item["scope"] == "this_workspace" else None
            if target is not None:
                scope, row_personal = target["workspace_id"], bool(target["personal"])
            else:
                row_personal = personal
            # His own message bears the item out (memory.own_words): the one sharing most of
            # its key words. Only then does "stated" count (companion C1: the model's say-so
            # certifies nothing).
            source = _source_message(conn, ctx, messages, item["text"]) if messages else None
            # Retiring names the old wording, not his; it stays in history either way.
            grounded = item["basis"] == "stated" and (source is not None or item["op"] == "retire")
            ask = (
                not grounded or row_personal or item["about_others"]
                or sensitive(item["text"])
                or (target is not None and target["origin"] == "owner" and item["op"] == "update")
            )  # fmt: skip
            when = {
                "event_on": item["event_on"] or None,
                "valid_until": item["valid_until"] or None,
            }
            where = {"thread_id": source["thread_id"], "message_id": source["id"]} if source else {}
            try:
                if ask:
                    made = memory.propose_in(
                        conn, ctx, item["kind"], item["text"], workspace_id=scope,
                        personal=row_personal, origin="session",
                        basis="owner_statement" if grounded else "assistant_hypothesis",
                        op=item["op"], target_id=target["id"] if target is not None else None,
                        source="memory_pass", **when, **where,
                    )  # fmt: skip
                    counts["proposed"] += made["state"] == "proposed"
                elif item["op"] == "add":
                    same = memory._same_live(
                        conn, ctx, item["text"], scope, row_personal, item["kind"]
                    )
                    if same:
                        continue
                    row = memory._insert(
                        conn, ctx, item["kind"], item["text"], [], workspace_id=scope,
                        personal=row_personal, origin="auto", derived_from=[],
                        basis="owner_statement", study_session_id=session_id, **when, **where,
                    )  # fmt: skip
                    touched.append(row["id"])
                    counts["added"] += 1
                elif item["op"] == "update":
                    row = memory.supersede_in(
                        conn, ctx, target, item["text"], basis="owner_statement",
                        origin="auto", study_session_id=session_id, **when, **where,
                    )  # fmt: skip
                    touched.append(row["id"])
                    counts["updated"] += 1
                else:
                    memory._retire(conn, ctx, target["id"])
                    touched.append(target["id"])
                    counts["retired"] += 1
            except DomainError:
                continue  # one unusable item never costs the rest
        settings = conn.execute(
            "SELECT follow_ups FROM memory_settings WHERE owner_id = ?", (ctx.owner_id,)
        ).fetchone()
        follow_ups_on = settings is None or bool(settings["follow_ups"])
        now = stamp(clock.now())
        for item in data["follow_ups"] if follow_ups_on else []:
            due = date.fromisoformat(item["due_on"])
            if due < today or due > today + timedelta(days=60):
                continue
            exists = conn.execute(
                "SELECT 1 FROM follow_ups WHERE owner_id = ? AND state IN ('open', 'asked')"
                " AND lower(text) = lower(?)",
                (ctx.owner_id, item["text"]),
            ).fetchone()
            if exists:
                continue
            conn.execute(
                "INSERT INTO follow_ups (id, owner_id, workspace_id, personal, text, due_on, state,"
                " study_session_id, revision, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?)",
                (uuid.uuid4().hex, ctx.owner_id, workspace_id, int(personal), item["text"],
                 due.isoformat(), session_id, uuid.uuid4().hex, now, now),
            )  # fmt: skip
            counts["follow_ups"] += 1
        for item in data["follow_ups_done"]:
            conn.execute(
                "UPDATE follow_ups SET state = 'done', outcome = ?, revision = ?, updated_at = ?"
                " WHERE id = ? AND owner_id = ? AND state IN ('open', 'asked')",
                (item["outcome"], uuid.uuid4().hex, now, item["id"], ctx.owner_id),
            )
        summary = data.get("summary")
        if summary and message_ids:
            conn.execute(
                "INSERT OR IGNORE INTO episodes (id, owner_id, workspace_id, personal, level,"
                " study_session_id, starts_on, ends_on, title, summary, origin, sources_json,"
                " revision, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, 'session', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (uuid.uuid4().hex, ctx.owner_id, workspace_id, int(personal), session_id,
                 started_on, today.isoformat(), summary["title"], summary["text"], origin,
                 json.dumps({"messages": message_ids, "memories": touched}), uuid.uuid4().hex,
                 now, now),
            )  # fmt: skip
        _insert_pass(conn, ctx, workspace_id, session_id, origin, counts, now)
        recall.refresh_sketch(conn, ctx, clock, today)
    return counts


def _insert_pass(conn, ctx, workspace_id, session_id, origin, counts, now) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO memory_passes (owner_id, study_session_id, workspace_id, origin,"
        " added, updated, retired, proposed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ctx.owner_id, session_id, workspace_id, origin, counts.get("added", 0),
         counts.get("updated", 0), counts.get("retired", 0), counts.get("proposed", 0), now),
    )  # fmt: skip


def _record_pass(db, clock, ctx, workspace_id, session_id, origin, counts) -> None:
    with db.write() as conn:
        _insert_pass(conn, ctx, workspace_id, session_id, origin, counts, stamp(clock.now()))


register(MEMORY_PASS, Handler(run=_run))
