"""The single background worker: claim, run with heartbeats and a deadline, record."""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from assistant.config import Settings
from assistant.core.clock import Clock, SystemClock
from assistant.core.db import Database
from assistant.core.migrations import migrate
from assistant.jobs.handlers import HANDLERS, Deferred, Handler, JobRuntime, RetryableError
from assistant.jobs.service import HEARTBEAT_SECONDS, RUNTIME_LIMIT_SECONDS, JobService

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerContext:
    settings: Settings
    db: Database
    clock: Clock


Periodic = Callable[[WorkerContext], None]
_PERIODIC: dict[str, tuple[float, Periodic]] = {}


def register_periodic(name: str, interval_seconds: float, fn: Periodic) -> None:
    """Run `fn` in the worker about every `interval_seconds`, between jobs.

    For work that is due by the clock rather than queued (reminder ticks, idle-session
    sweeps). Keep it short and idempotent: it shares the worker with the job queue.
    """
    if name in _PERIODIC:
        raise ValueError(f"a periodic task named {name!r} is already registered")
    _PERIODIC[name] = (interval_seconds, fn)


Startup = Callable[[WorkerContext], None]
_STARTUP: list[Startup] = []


def register_worker_start(fn: Startup) -> None:
    """Run `fn` once when a worker starts, e.g. to give a job module its model clients."""
    _STARTUP.append(fn)


@dataclass
class PeriodicRunner:
    ctx: WorkerContext
    tasks: dict[str, tuple[float, Periodic]] = field(default_factory=lambda: _PERIODIC)
    last_run: dict[str, float] = field(default_factory=dict)

    def run_due(self, now: float | None = None) -> list[str]:
        """Run every task whose interval has passed. A failing task is logged, not raised."""
        now = time.monotonic() if now is None else now
        ran = []
        for name, (interval, fn) in list(self.tasks.items()):
            last = self.last_run.get(name)
            if last is not None and now - last < interval:
                continue
            self.last_run[name] = now
            ran.append(name)
            try:
                fn(self.ctx)
            except Exception:  # noqa: BLE001 - one bad task must not stop the queue
                log.exception("periodic task %s failed", name)
        return ran


async def run_once(
    service: JobService,
    handlers: dict[str, Handler],
    worker_id: str,
    *,
    runtime_limit: float = RUNTIME_LIMIT_SECONDS,
    heartbeat_interval: float = HEARTBEAT_SECONDS,
) -> bool:
    """Run one job if one is queued. Returns False when the queue was empty."""
    job = service.claim(worker_id)
    if job is None:
        return False
    handler = handlers.get(job.kind)
    if handler is None:
        service.fail(
            job, worker_id, f"no handler for {job.kind}", retryable=False, code="unknown_kind"
        )
        return True

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(heartbeat_interval)
            service.heartbeat(job.id, worker_id)

    beating = asyncio.create_task(heartbeat())
    try:
        result = await asyncio.wait_for(
            handler.run(job, JobRuntime(service, job, worker_id)), runtime_limit
        )
    except TimeoutError:
        service.fail(job, worker_id, "the job ran out of time", retryable=True, code="timeout")
    except Deferred as waiting:
        service.defer(job, worker_id, waiting.until)
    except RetryableError as exc:
        service.fail(job, worker_id, str(exc), retryable=True, code="retryable")
    except Exception as exc:  # noqa: BLE001 - a handler bug must not stop the worker
        log.exception("job %s (%s) failed", job.id, job.kind)
        service.fail(job, worker_id, str(exc) or type(exc).__name__, retryable=False)
    else:
        result = result or {}
        try:
            service.finish(
                job,
                worker_id,
                result,
                publish=handler.publish(job, result) if handler.publish else None,
                revision_of=handler.revision_of(job) if handler.revision_of else None,
            )
        except Exception as exc:  # noqa: BLE001 - a refused publish fails the job, not the worker
            log.exception("job %s (%s) could not publish", job.id, job.kind)
            service.fail(job, worker_id, str(exc) or type(exc).__name__, retryable=False)
    finally:
        beating.cancel()
    return True


async def _loop(
    service: JobService, periodic: PeriodicRunner, worker_id: str, stop: threading.Event | None
) -> None:
    while stop is None or not stop.is_set():
        periodic.run_due()
        if not await run_once(service, HANDLERS, worker_id):
            await asyncio.sleep(1)


def run_worker(settings: Settings, stop: threading.Event | None = None) -> None:
    # Feature modules register their job handlers and periodic tasks on import.
    importlib.import_module("assistant.features")
    db = Database(settings.data_dir / "assistant.sqlite3")
    migrate(db)
    clock = SystemClock()
    worker_id = f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"
    log.info("worker %s started", worker_id)
    ctx = WorkerContext(settings, db, clock)
    for start in _STARTUP:
        start(ctx)
    periodic = PeriodicRunner(ctx)
    asyncio.run(_loop(JobService(db, clock), periodic, worker_id, stop))
