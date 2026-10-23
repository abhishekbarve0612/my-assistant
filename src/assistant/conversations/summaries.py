"""What a long thread said before its oldest messages dropped out of view (V4 task H7).

History is sent in a window of at most HISTORY_LIMIT messages that moves forward in blocks
(conversations/service.py). Once a thread is longer than that, the dropped part is kept in
the slow context layer as "earlier in this thread":

- With a live model, a background job keeps a running summary: the summary so far plus the
  next stretch of dropped messages, rewritten by the thread_summary policy.
- Until that summary covers everything dropped (and always in demo mode), the owner's own
  dropped messages are listed, shortened, so facts they stated early are not lost.

The block changes only when the window moves, which is also when the cached history
changes, so it costs no extra cache misses.
"""

from __future__ import annotations

import json

from assistant.agent import jobs as agent_jobs
from assistant.conversations.service import history_start
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database
from assistant.jobs.handlers import Handler, register
from assistant.jobs.service import Job, JobService

SUMMARY_JOB = "thread.summary"
LINE_CHARS = 160
LIST_CHARS = 2_400


class ThreadSummaries:
    def __init__(self, db: Database, clock: Clock, jobs: JobService | None = None) -> None:
        self.db = db
        self.clock = clock
        self.jobs = jobs

    def block(self, ctx: OwnerContext, thread_id: str) -> str:
        """The slow-layer text for a thread, or "" while nothing has dropped out of view."""
        with self.db.read() as conn:
            thread = conn.execute(
                "SELECT workspace_id FROM threads WHERE id = ? AND owner_id = ?",
                (thread_id, ctx.owner_id),
            ).fetchone()
            if thread is None:
                return ""
            total = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE owner_id = ? AND thread_id = ?",
                (ctx.owner_id, thread_id),
            ).fetchone()[0]
            dropped = history_start(total)
            if dropped == 0:
                return ""
            saved = conn.execute(
                "SELECT upto, text FROM thread_summaries WHERE thread_id = ? AND owner_id = ?",
                (thread_id, ctx.owner_id),
            ).fetchone()
            covered = min(saved["upto"], dropped) if saved else 0
            rest = conn.execute(
                "SELECT role, text FROM messages WHERE owner_id = ? AND thread_id = ?"
                " ORDER BY ordinal LIMIT ? OFFSET ?",
                (ctx.owner_id, thread_id, dropped - covered, covered),
            ).fetchall()
        if covered < dropped:
            self._queue(ctx, thread["workspace_id"], thread_id, dropped)
        parts = [f"Earlier in this thread ({dropped} older messages are no longer shown):"]
        if saved and covered:
            parts.append(f"Summary of messages 1-{covered}:\n{saved['text']}")
        said = _owner_lines([r["text"] for r in rest if r["role"] == "user"])
        if said:
            first = covered + 1
            parts.append(f"What the owner said in messages {first}-{dropped}:\n{said}")
        return "\n\n".join(parts)

    def _queue(self, ctx: OwnerContext, workspace_id: str, thread_id: str, upto: int) -> None:
        if self.jobs is None or agent_jobs.live_model("background") is None:
            return
        self.jobs.enqueue(
            ctx,
            workspace_id,
            SUMMARY_JOB,
            {"thread_id": thread_id, "upto": upto},
            f"thread-summary:{thread_id}:{upto}",
        )


def _owner_lines(texts: list[str]) -> str:
    """The owner's messages, one shortened line each, earliest first, within LIST_CHARS."""
    lines, used = [], 0
    for text in texts:
        line = " ".join(text.split())
        if len(line) > LINE_CHARS:
            line = line[: LINE_CHARS - 1].rstrip() + "…"
        if used + len(line) > LIST_CHARS:
            lines.append("- (more, not shown)")
            break
        lines.append(f"- {line}")
        used += len(line)
    return "\n".join(lines)


# The job


async def _run(job: Job, runtime) -> dict:
    db = runtime.service.db
    thread_id, upto = job.payload["thread_id"], job.payload["upto"]
    with db.read() as conn:
        saved = conn.execute(
            "SELECT upto, text FROM thread_summaries WHERE thread_id = ? AND owner_id = ?",
            (thread_id, job.owner_id),
        ).fetchone()
        start = saved["upto"] if saved else 0
        if start >= upto:
            return {"skipped": "already_covered"}
        rows = conn.execute(
            "SELECT role, text FROM messages WHERE owner_id = ? AND thread_id = ?"
            " ORDER BY ordinal LIMIT ? OFFSET ?",
            (job.owner_id, thread_id, upto - start, start),
        ).fetchall()
    material = {
        "summary_so_far": saved["text"] if saved else "",
        "messages": [{"from": r["role"], "text": r["text"]} for r in rows],
    }
    message = "The thread, as data:\n" + json.dumps(material, ensure_ascii=False)
    result = await agent_jobs.call_policy(job, runtime, "thread_summary", message)
    if result is None:
        return agent_jobs.SKIPPED
    return {
        "upto": upto,
        "summary": result.data["summary"],
        "at": stamp(runtime.service.clock.now()),
    }


def _publish(job: Job, result: dict):
    def publish(conn) -> None:
        if "summary" not in result:
            return
        # A newer summary never gives way to an older one that finished later.
        conn.execute(
            "INSERT INTO thread_summaries (thread_id, owner_id, upto, text, updated_at)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT(thread_id) DO UPDATE SET"
            " upto = excluded.upto, text = excluded.text, updated_at = excluded.updated_at"
            " WHERE excluded.upto > thread_summaries.upto",
            (job.payload["thread_id"], job.owner_id, result["upto"], result["summary"],
             result["at"]),
        )  # fmt: skip

    return publish


register(SUMMARY_JOB, Handler(run=_run, publish=_publish))
