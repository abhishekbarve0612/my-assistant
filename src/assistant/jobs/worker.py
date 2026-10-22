"""The single background worker: claim, run with heartbeats and a deadline, record."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import threading

from assistant.config import Settings
from assistant.core.clock import SystemClock
from assistant.core.db import Database
from assistant.core.migrations import migrate
from assistant.jobs.handlers import HANDLERS, Handler, JobRuntime, RetryableError
from assistant.jobs.service import HEARTBEAT_SECONDS, RUNTIME_LIMIT_SECONDS, JobService

log = logging.getLogger(__name__)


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
    except RetryableError as exc:
        service.fail(job, worker_id, str(exc), retryable=True, code="retryable")
    except Exception as exc:  # noqa: BLE001 - a handler bug must not stop the worker
        log.exception("job %s (%s) failed", job.id, job.kind)
        service.fail(job, worker_id, str(exc) or type(exc).__name__, retryable=False)
    else:
        result = result or {}
        service.finish(
            job,
            worker_id,
            result,
            publish=handler.publish(job, result) if handler.publish else None,
            revision_of=handler.revision_of(job) if handler.revision_of else None,
        )
    finally:
        beating.cancel()
    return True


async def _loop(service: JobService, worker_id: str, stop: threading.Event | None) -> None:
    while stop is None or not stop.is_set():
        if not await run_once(service, HANDLERS, worker_id):
            await asyncio.sleep(1)


def run_worker(settings: Settings, stop: threading.Event | None = None) -> None:
    db = Database(settings.data_dir / "assistant.sqlite3")
    migrate(db)
    worker_id = f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"
    log.info("worker %s started", worker_id)
    asyncio.run(_loop(JobService(db, SystemClock()), worker_id, stop))
