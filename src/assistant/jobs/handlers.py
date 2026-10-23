"""Job handlers: what each job kind does. Feature modules register theirs in HANDLERS.

A handler's `run` does the slow work (model calls, file reads) outside any write
transaction and returns a result dict. If it calls a paid model it must first call
`runtime.mark_dispatch(reservation_id)`. `publish(job, result)` returns the database
change that makes the result current, and `revision_of(job)` returns how to read the input's
current revision; both run inside the finishing transaction.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from assistant.jobs.service import Job, JobService


class RetryableError(Exception):
    """A failure known to be safe to retry: nothing was dispatched to a provider."""


class Deferred(Exception):  # noqa: N818 - a signal, not an error
    """The job is waiting on work elsewhere (a batch result); run it again after `until`."""

    def __init__(self, until) -> None:
        super().__init__(f"waiting until {until}")
        self.until = until


@dataclass
class JobRuntime:
    service: JobService
    job: Job
    worker_id: str

    def mark_dispatch(self, reservation_id: str | None) -> None:
        if not self.service.mark_dispatch(self.job.id, self.worker_id, reservation_id):
            raise RetryableError("the job was cancelled or its lease was lost before dispatch")


@dataclass(frozen=True)
class Handler:
    run: Callable[[Job, JobRuntime], Awaitable[dict | None]]
    publish: Callable[[Job, dict], Callable[[sqlite3.Connection], None]] | None = None
    revision_of: Callable[[Job], Callable[[sqlite3.Connection], str | None]] | None = None


HANDLERS: dict[str, Handler] = {}


def register(kind: str, handler: Handler) -> None:
    if kind in HANDLERS:
        raise ValueError(f"a handler for {kind!r} is already registered")
    HANDLERS[kind] = handler
