"""Encrypted outbox and one-current-message local schedule for Study Coach."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from weakref import WeakValueDictionary
from zoneinfo import ZoneInfo

from assistant.agent.contracts import ModelPort
from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.reminders.scheduler import in_quiet_hours, owner_settings
from assistant.study_coach.email import (
    StudyEmailService,
    StudyMailReconnect,
    StudyMailRejected,
    StudyMailUnknown,
)
from assistant.study_coach.letters import write_requested_note
from assistant.study_coach.requested import REVIEW_LABELS
from assistant.study_coach.selection import schedule_kind
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import evening_slot, evening_work, letter_text
from assistant.telegram.service import TelegramBot, TelegramLinks

log = logging.getLogger(__name__)
DISPATCH_STALE = timedelta(minutes=10)
REPLY_REFRESH_SECONDS = 30


class StudyCoachDeliveries:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        coach: StudyCoachService,
        email: StudyEmailService,
        telegram: TelegramBot | None,
        app_url: str,
        *,
        models: Mapping[str, ModelPort] | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.coach = coach
        self.email = email
        self.telegram = telegram
        self.links = TelegramLinks(db, clock)
        self.app_url = app_url.rstrip("/") + "/study-coach"
        self.models = models if models is not None else {}
        self._last_reply_poll: dict[str, datetime] = {}
        self._requested_locks: WeakValueDictionary[str, asyncio.Lock] = (
            WeakValueDictionary()
        )

    def tick_all(self, now: datetime | None = None) -> None:
        now = now or self.clock.now()
        with self.db.read() as conn:
            owner_ids = [
                row["owner_id"]
                for row in conn.execute("SELECT owner_id FROM study_vaults ORDER BY owner_id")
            ]
        for owner_id in owner_ids:
            ctx = OwnerContext(owner_id=owner_id, auth_session_id="worker:study-coach")
            try:
                # Read replies before selecting the next recommendation.
                last_poll = self._last_reply_poll.get(owner_id)
                if last_poll is None or now - last_poll >= timedelta(minutes=5):
                    self._last_reply_poll[owner_id] = now
                    try:
                        self.email.poll_replies(ctx)
                    except Exception:  # noqa: BLE001 - a read outage must not block delivery
                        log.warning("Study Coach could not check Gmail replies")
                    self.coach.expire_pending_replies(ctx)
                    self.coach.queue_reply_reads(ctx)
                self.tick_owner(ctx, now)
            except Exception:  # noqa: BLE001 - one owner's delivery must not stop another's
                log.exception("Study Coach delivery tick failed for an owner")

    def tick_owner(self, ctx: OwnerContext, now: datetime) -> None:
        document = self.coach.data(ctx)
        settings = document["settings"]
        if not settings["enabled"]:
            return
        with self.db.read() as conn:
            owner = conn.execute(
                "SELECT timezone FROM owners WHERE id = ?", (ctx.owner_id,)
            ).fetchone()
            reminder_settings = owner_settings(conn, ctx)
        if owner is None:
            return
        zone = ZoneInfo(owner["timezone"])
        if in_quiet_hours(now, reminder_settings, zone):
            return
        local_now = now.astimezone(zone)
        if not any(settings["channels"].values()):
            return
        kind = schedule_kind(local_now.time(), settings["morning_time"], settings["evening_time"])
        if kind is None:
            return
        plan = self.coach.today(ctx, now)
        local_date = local_now.date().isoformat()
        contact = self.coach.contact(
            ctx, local_now.date(), plan["track"]["id"] if plan["track"] else None
        )
        if contact:
            track, slot = contact
            channel = "email" if settings["channels"]["email"] and (
                not settings["channels"]["telegram"]
                or self.email.status(ctx)["state"] == "connected"
            ) else "telegram"
            kind = "reset" if slot == "reset" else "weekly"
            key = f"replan:{track['id']}:{track['replan_key']}:{slot}"
            document = self.coach.data(ctx)
            prepared = next(
                (
                    item for item in document["prepared"].values()
                    if item["track_id"] == track["id"] and item["move"] == "check_in"
                    and item["revision"] == track["revision"] and item.get("model_authored")
                ),
                None,
            ) if kind == "reset" else None
            if prepared is None:
                prepared = _prepared(document, key, track)
            earlier = next((item for item in document["deliveries"] if item["key"] == key), None)
            delivery_key = key
            if (
                earlier and earlier["state"] == "failed" and earlier["channel"] == "email"
                and settings["channels"]["telegram"]
            ):
                channel, delivery_key = "telegram", f"{key}:telegram"
            if prepared is None:
                self.coach.queue_teacher(ctx, track, local_date, kind, key)
            elif prepared["move"] != "skip":
                self._deliver(
                    ctx, channel, kind, local_date, {"track": track, "milestone": None},
                    letter_text(prepared, self.app_url), prepared["subject"], settings,
                    contact_key=delivery_key, authorship=prepared.get("authorship"),
                )
            return
        document = self.coach.data(ctx)
        if document["settings"].get("engagement_paused"):
            return
        waiting = [t for t in document["tracks"] if t["status"] == "replan_needed"]
        replanning = bool(waiting)
        if replanning:
            track = waiting[0]
            if kind != "morning" or not track.get("replan_discussion_started") or any(
                item["track_id"] == track["id"] and item["local_date"] == local_date
                and item["kind"] in {"morning", "reset", "weekly"}
                for item in document["deliveries"]
            ):
                return
            plan = self.coach.today(ctx, now, track_id=track["id"], allow_replan=True)
        if not plan["track"] or not plan["available_minutes"]:
            return
        track = next(t for t in document["tracks"] if t["id"] == plan["track"]["id"])
        if any(item["track_id"] == track["id"] for item in document["pending_replies"]):
            return  # An unread reply may pause or change the plan; wait for the model to read it.
        channels = [name for name in ("email", "telegram") if settings["channels"].get(name)]
        attempts = {
            item["channel"]: item["state"] for item in document["deliveries"]
            if item["kind"] == kind and item["local_date"] == local_date
        }
        if "dispatching" in attempts.values():
            for item in document["deliveries"]:
                if (
                    item["kind"] == kind and item["local_date"] == local_date
                    and item["state"] == "dispatching"
                ):
                    self.coach.claim_delivery(ctx, item, (now - DISPATCH_STALE).isoformat())
        if any(state in {"sent", "unknown", "dispatching"} for state in attempts.values()):
            return
        channel = next((name for name in channels if name not in attempts), None)
        if channel is None:
            return
        if (
            channel == "email" and "telegram" in channels and "telegram" not in attempts
            and self.email.status(ctx)["state"] != "connected"
        ):
            channel = "telegram"
        if kind == "morning" and not plan.get("session_minutes"):
            return
        if kind == "morning" and any(
            item["local_date"] == local_date and item["track_id"] == track["id"]
            and item["kind"] == "on_demand" and item["state"] in {"sent", "unknown"}
            and (item.get("assignment_id") or item.get("assignment_draft"))
            for item in document["deliveries"]
        ):
            return
        if kind == "evening" and not any(evening_work(document, track["id"], local_date)):
            return
        slot = (
            evening_slot(document, track["id"], local_date) if kind == "evening"
            else f"{local_date}:{kind}"
        )
        prepared = _prepared(document, slot, track)
        if prepared is None:
            self.coach.queue_teacher(ctx, track, local_date, kind, slot)
            return
        if prepared["move"] in {"skip", "check_in"}:
            return
        self._deliver(
            ctx, channel, kind, local_date,
            {"track": plan["track"], "milestone": prepared.get("milestone")},
            letter_text(prepared, self.app_url), prepared["subject"], settings,
            assignment_id=prepared["assignment_id"],
            assignment_draft=prepared.get("assignment_draft"),
            authorship=prepared.get("authorship"),
        )

    def recent(self, ctx: OwnerContext) -> list[dict]:
        return self.coach.deliveries(ctx)

    async def prepare_and_send_now(
        self,
        ctx: OwnerContext,
        track_id: str | None,
        request_id: str,
        *,
        discussion_id: str | None = None,
    ) -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        key = f"on-demand:{request_id}"
        lock_key = ctx.owner_id
        lock = self._requested_locks.get(lock_key)
        if lock is None:
            lock = asyncio.Lock()
            self._requested_locks[lock_key] = lock
        async with lock:
            document = self.coach.data(ctx)
            existing = next((item for item in document["deliveries"] if item["key"] == key), None)
            if existing:
                if existing["track_id"] != track_id or (
                    track_id is None and existing.get("discussion_id") != discussion_id
                ):
                    raise DomainError(
                        "conflict", "This request belongs to another study discussion.",
                    )
                if existing["state"] == "dispatching":
                    await asyncio.to_thread(
                        self.coach.claim_delivery, ctx, existing,
                        (self.clock.now() - DISPATCH_STALE).isoformat(),
                    )
                    return self._requested_record(ctx, key)
                return existing
            if track_id is None and discussion_id != document.get("discussion_id"):
                raise DomainError("conflict", "The discussion changed. Request your note again.")
            if track_id is not None:
                self.coach.track(ctx, track_id)
            if self.email.status(ctx)["state"] != "connected":
                raise DomainError("conflict", "Connect Gmail in Email and delivery first.")
            try:
                async with asyncio.timeout(REPLY_REFRESH_SECONDS):
                    await asyncio.to_thread(
                        self.email.poll_replies, ctx, requested=True, track_id=track_id,
                        discussion_id=discussion_id,
                    )
            except Exception as exc:
                log.warning("Study Coach could not refresh replies before writing a fresh note")
                raise DomainError(
                    "fetch_failed", "Couldn't check Gmail replies. Request a fresh note again.",
                    retryable=True,
                ) from exc
            if self.email.status(ctx)["state"] != "connected":
                raise DomainError("conflict", "Reconnect Gmail in Email and delivery first.")
            document = self.coach.data(ctx)
            if track_id is None and discussion_id != document.get("discussion_id"):
                raise DomainError("conflict", "The discussion changed. Request your note again.")
            track = self.coach.track(ctx, track_id) if track_id is not None else None
            now = self.clock.now().astimezone(self.coach._timezone(ctx.owner_id))
            note = await write_requested_note(
                self.coach, ctx, self.models, document, track, now, request_id, self.app_url,
            )
            held = {
                "request_id": request_id, "track_id": track_id,
                "discussion_id": document.get("discussion_id"),
                "local_date": now.date().isoformat(),
                **{key: note[key] for key in (
                    "subject", "body", "assignment", "problem_ids", "track_revision",
                    "authorship",
                )},
            }
            if not note["review"]["approved"]:
                failed = [REVIEW_LABELS[name] for name in note["review"]["failed"]]
                await asyncio.to_thread(self.coach.hold_note, ctx, {**held, "failed": failed})
                raise DomainError(
                    "output_rejected",
                    "The coach's checks still found a problem after one rewrite, so nothing "
                    "was sent. Read the draft, then send it anyway or try again.",
                    retryable=True,
                    details={
                        "stage": "study_note_review", "held_request_id": request_id,
                        "subject": note["subject"], "body": note["body"], "failed": failed,
                        "revision": note["review"]["revision"],
                    },
                )
            await asyncio.to_thread(self._send_requested, ctx, key, held, document["settings"])
            return self._requested_record(ctx, key)

    async def send_held(self, ctx: OwnerContext, request_id: str) -> dict:
        """Send a draft the reviewer would not pass, because the owner chose to."""
        key = f"on-demand:{request_id}"
        lock = self._requested_locks.setdefault(ctx.owner_id, asyncio.Lock())
        async with lock:
            document = self.coach.data(ctx)
            existing = next((item for item in document["deliveries"] if item["key"] == key), None)
            if existing:
                return existing
            held = self.coach.held_note(ctx, request_id)
            if held is None:
                raise DomainError(
                    "not_found", "That draft is no longer held. Request a fresh note.",
                )
            if held["track_id"] is not None:
                track = self.coach.track(ctx, held["track_id"])
                if track["revision"] != held["track_revision"]:
                    raise DomainError(
                        "conflict", "Your study direction changed since this draft. Try again.",
                    )
            if self.email.status(ctx)["state"] != "connected":
                raise DomainError("conflict", "Connect Gmail in Email and delivery first.")
            held = {
                **held,
                "authorship": {**(held["authorship"] or {}), "sent_despite": held["failed"]},
            }
            await asyncio.to_thread(self._send_requested, ctx, key, held, document["settings"])
            await asyncio.to_thread(self.coach.drop_held_note, ctx, request_id)
            return self._requested_record(ctx, key)

    def _send_requested(self, ctx: OwnerContext, key: str, note: dict, settings: dict) -> None:
        track = (
            {"id": note["track_id"], "revision": note["track_revision"]}
            if note["track_id"] is not None else None
        )
        self._deliver(
            ctx, "email", "on_demand", note["local_date"], {"track": track, "milestone": None},
            note["body"], note["subject"], settings, contact_key=key, fresh_note=True,
            discussion_id=note["discussion_id"], assignment_draft=note["assignment"],
            problem_ids=note["problem_ids"], authorship=note["authorship"],
        )

    def _requested_record(self, ctx: OwnerContext, key: str) -> dict:
        return next(item for item in self.coach.data(ctx)["deliveries"] if item["key"] == key)

    def retry(self, ctx: OwnerContext, delivery_id: str, request_id: str) -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        previous = next(
            (item for item in self.coach.deliveries(ctx) if item["id"] == delivery_id),
            None,
        )
        if previous is None:
            raise DomainError("not_found", "That study delivery is no longer in recent history.")
        if previous["state"] == "failed" and previous["kind"] != "on_demand":
            now = self.clock.now()
            zone = self.coach._timezone(ctx.owner_id)
            with self.db.read() as conn:
                reminder_settings = owner_settings(conn, ctx)
            local = now.astimezone(zone)
            settings = self.coach.settings(ctx)
            current = schedule_kind(
                local.time(),
                settings["morning_time"],
                settings["evening_time"],
            )
            if (
                local.date().isoformat() != previous["local_date"]
                or in_quiet_hours(now, reminder_settings, zone)
                or (previous["kind"] in {"morning", "evening"} and previous["kind"] != current)
            ):
                raise DomainError("conflict", "This study note's delivery window has ended.")
        if not previous.get("model_authored") or (
            previous["kind"] == "evening" and not previous.get("grounded_evening")
        ):
            raise DomainError(
                "conflict", "This older note cannot be retried. Request a fresh note.",
            )
        record = self.coach.retry_delivery(ctx, delivery_id)
        self._dispatch(ctx, record)
        return next(item for item in self.coach.deliveries(ctx) if item["id"] == delivery_id)

    def _deliver(
        self,
        ctx: OwnerContext,
        channel: str,
        kind: str,
        local_date: str,
        plan: dict,
        body: str,
        subject: str,
        settings: dict,
        *,
        contact_key: str | None = None,
        fresh_note: bool = False,
        discussion_id: str | None = None,
        assignment_id: str | None = None,
        assignment_draft: dict | None = None,
        problem_ids: list[str] | None = None,
        authorship: dict | None = None,
    ) -> None:
        now = self.clock.now()
        key = contact_key or f"{local_date}:{channel}:{kind}"
        record = {
            "id": uuid.uuid4().hex,
            "key": key,
            "local_date": local_date,
            "channel": channel,
            "kind": kind,
            "track_id": plan["track"]["id"] if plan["track"] else None,
            "track_revision": plan["track"].get("revision") if plan["track"] else None,
            "milestone": plan["milestone"],
            "assignment_id": assignment_id,
            **({"assignment_draft": assignment_draft} if assignment_draft else {}),
            **({"problem_ids": problem_ids} if problem_ids else {}),
            **({"authorship": authorship} if authorship else {}),
            "model_authored": True,
            "grounded_evening": kind == "evening",
            "accept_reply": channel == "email",
            **({"fresh_note": True, "discussion_id": discussion_id} if fresh_note else {}),
            "state": "dispatching",
            "attempt": 1,
            "subject": subject if channel == "email" else "",
            "body": body,
            "recipient": settings.get("email_address") if channel == "email" else None,
            "provider_ref": None,
            "error": None,
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
        }
        claimed = self.coach.claim_delivery(
            ctx,
            record,
            (now - DISPATCH_STALE).isoformat(),
        )
        if claimed is not None:
            self._dispatch(ctx, claimed)

    def _dispatch(self, ctx: OwnerContext, record: dict) -> None:
        try:
            document = self.coach.data(ctx)
            settings = document["settings"]
            track = next((t for t in document["tracks"] if t["id"] == record["track_id"]), None)
            contact = record["kind"] in {"reset", "weekly"}
            requested = record["kind"] == "on_demand"
            required_status = "replan_needed" if contact else "active"
            source_id = (record.get("milestone") or {}).get("source_id")
            if record.get("fresh_note"):
                if record["track_id"] is None:
                    scope_changed = document.get("discussion_id") != record.get("discussion_id")
                else:
                    scope_changed = not track or track["revision"] != record.get("track_revision")
            else:
                scope_changed = (
                    not track or track["status"] != required_status
                    or track["revision"] != record.get("track_revision")
                )
            if (
                scope_changed
                or source_id
                and not any(item["id"] == source_id for item in document["sources"])
                or (
                    not requested
                    and (
                        not settings["enabled"]
                        or not settings["channels"].get(record["channel"])
                        or settings.get("engagement_paused")
                        or (
                            not contact
                            and any(t["status"] == "replan_needed" for t in document["tracks"])
                        )
                    )
                )
            ):
                self._finish(
                    ctx, record, "failed", "The study direction or delivery settings changed."
                )
                return
            if record["channel"] == "telegram":
                chat_id = self.links.chat_of(ctx.owner_id)
                if self.telegram is None or chat_id is None:
                    self._finish(ctx, record, "failed", "Link the private Telegram bot first.")
                    return
                self.telegram.send(chat_id, record["body"])
                self._finish(ctx, record, "sent")
                return
            provider_ref = self.email.send(
                ctx,
                record["recipient"] or "",
                record["subject"],
                record["body"],
                delivery_id=record["id"],
            )
            if not provider_ref:
                raise StudyMailUnknown("Gmail did not return a delivery receipt.")
            self._finish(ctx, record, "sent", provider_ref=provider_ref)
        except StudyMailReconnect as exc:
            self._finish(ctx, record, "failed", str(exc))
        except StudyMailRejected as exc:
            self._finish(ctx, record, "failed", str(exc))
        except StudyMailUnknown as exc:
            log.exception("Study Coach Gmail send result is unknown")
            self._finish(ctx, record, "unknown", str(exc))
        except DomainError as exc:
            self._finish(ctx, record, "failed", exc.message)
        except Exception:  # noqa: BLE001 - network errors can follow a dispatched send
            log.exception("Study Coach delivery result is unknown")
            self._finish(
                ctx,
                record,
                "unknown",
                "The delivery response could not be confirmed; it was not retried.",
            )

    def _finish(
        self,
        ctx: OwnerContext,
        record: dict,
        state: str,
        error: str | None = None,
        provider_ref: str | None = None,
    ) -> None:
        self.coach.finish_delivery(ctx, record["id"], state, error=error, provider_ref=provider_ref)


def study_app_url(settings) -> str:
    if settings.public_host:
        return f"https://{settings.public_host}"
    redirect = urlsplit(settings.google_study_mail_redirect_uri)
    if redirect.scheme and redirect.netloc:
        return f"{redirect.scheme}://{redirect.netloc}"
    return f"http://127.0.0.1:{settings.port}"


def _prepared(document: dict, slot: str, track: dict) -> dict | None:
    prepared = document["prepared"].get(slot)
    if not prepared or prepared["track_id"] != track["id"] or not prepared.get("model_authored"):
        return None
    return prepared if prepared["revision"] == track["revision"] else None
