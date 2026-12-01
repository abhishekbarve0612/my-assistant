"""The mail scan job and its hourly schedule (V4 task J2, J3).

The job lists the owner's label, then reads each unseen message once: the light-tier
mail_extract policy when a live model is configured, the rule in extract.py otherwise. A
message that does not carry the label (Gmail can change labels between list and read) is
marked seen and dropped unread. Only the extracted fields are stored.
"""

from __future__ import annotations

from assistant.agent import jobs as agent_jobs
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService
from assistant.jobs.worker import WorkerContext, register_periodic
from assistant.mail.extract import rule_items, squash
from assistant.mail.service import MAX_BODY_CHARS, SCAN_JOB, MailService, PortFactory

SCAN_SECONDS = 60 * 60
MAX_MESSAGES_PER_SCAN = 25

_factory: dict[str, PortFactory | None] = {}


def configure(port_factory: PortFactory | None) -> None:
    """Give the scan job its Gmail (the app and the worker both call this)."""
    _factory["port"] = port_factory


def _service(runtime: JobRuntime) -> MailService:
    db, clock = runtime.service.db, runtime.service.clock
    return MailService(db, clock, port_factory=_factory.get("port"))


async def extract(job: Job, runtime: JobRuntime, message) -> list[dict]:
    """Items from one message: the policy with a live model, the rule otherwise."""
    body = squash(message.body)[:MAX_BODY_CHARS]
    text = (
        f"Subject: {squash(message.subject)}\nFrom: {squash(message.sender)}\n"
        f"Received: {message.received_at.date().isoformat()}\n\n<email>\n{body}\n</email>"
    )
    try:
        result = await agent_jobs.call_policy(
            job, runtime, "mail_extract", text, inputs={"body": body}, name_suffix=message.id
        )
    except DomainError as exc:
        if exc.code not in {"budget_exceeded", "budget_not_configured", "budget_blocked"}:
            raise
        result = None  # nothing was dispatched; the rule still reads the message
    if result is None:
        return rule_items(message.subject, message.body[: MAX_BODY_CHARS * 2])
    return [{**item, "amount": item["amount"] or ""} for item in result.data["items"]]


async def _run_scan(job: Job, runtime: JobRuntime) -> dict:
    mail = _service(runtime)
    found = mail.new_messages(job.ctx)
    if found is None:
        return {"skipped": "not_connected"}
    port, ids = found
    label_id = mail.label_id(job.ctx)
    read = suggested = dropped = 0
    study_correspondence = getattr(port, "is_study_correspondence", None)
    for message_id in ids[:MAX_MESSAGES_PER_SCAN]:
        if study_correspondence and study_correspondence(message_id):
            dropped += 1
            continue
        message = port.get(message_id)
        if label_id is None or label_id not in message.label_ids:
            mail.record(job.ctx, message, [])  # not under the label: never processed
            dropped += 1
            continue
        items = await extract(job, runtime, message)
        mail.record(job.ctx, message, items)
        read += 1
        suggested += len(items)
    return {"read": read, "suggested": suggested, "dropped": dropped}


register(SCAN_JOB, Handler(run=_run_scan))


def _scan_all(ctx: WorkerContext) -> None:
    """Queue an hourly scan for each owner with mail connected."""
    with ctx.db.read() as conn:
        owners = [
            r["owner_id"]
            for r in conn.execute("SELECT owner_id FROM mail_links WHERE state = 'connected'")
        ]
    hour = ctx.clock.now().strftime("%Y-%m-%dT%H")
    mail = MailService(ctx.db, ctx.clock, jobs=JobService(ctx.db, ctx.clock))
    for owner_id in owners:
        mail.queue_scan(OwnerContext(owner_id=owner_id, auth_session_id="worker:mail"), hour)


register_periodic("mail.scan", SCAN_SECONDS, _scan_all)
