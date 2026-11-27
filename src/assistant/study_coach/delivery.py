"""Encrypted outbox and one-current-message local schedule for Study Coach."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, time, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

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
from assistant.study_coach.service import StudyCoachService
from assistant.telegram.service import TelegramBot, TelegramLinks

log = logging.getLogger(__name__)
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DISPATCH_STALE = timedelta(minutes=10)


class StudyCoachDeliveries:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        coach: StudyCoachService,
        email: StudyEmailService,
        telegram: TelegramBot | None,
        app_url: str,
    ) -> None:
        self.db = db
        self.clock = clock
        self.coach = coach
        self.email = email
        self.telegram = telegram
        self.links = TelegramLinks(db, clock)
        self.app_url = app_url.rstrip("/") + "/study-coach"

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
        weekday = WEEKDAYS[local_now.weekday()]
        if not settings["availability"].get(weekday, 0):
            return
        if not any(track["status"] == "active" for track in document["tracks"]):
            return
        kind = _current_kind(local_now.time(), settings["morning_time"], settings["evening_time"])
        if kind is None:
            return
        plan = self.coach.today(ctx, now)
        body, subject = self._message(kind, plan, document, local_now.date().isoformat())
        for channel in ("telegram", "email"):
            if settings["channels"].get(channel):
                self._deliver(
                    ctx, channel, kind, local_now.date().isoformat(),
                    plan, body, subject, settings,
                )

    def recent(self, ctx: OwnerContext) -> list[dict]:
        return self.coach.deliveries(ctx)

    def retry(self, ctx: OwnerContext, delivery_id: str, request_id: str) -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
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
    ) -> None:
        now = self.clock.now()
        key = f"{local_date}:{channel}:{kind}"
        record = {
            "id": uuid.uuid4().hex,
            "key": key,
            "local_date": local_date,
            "channel": channel,
            "kind": kind,
            "track_id": plan["track"]["id"] if plan["track"] else None,
            "state": "dispatching",
            "attempt": 1,
            "subject": subject if channel == "email" else "",
            "body": (
                body
                + (
                    "\n\nReply /study completed, /study partial, /study too_much, "
                    "/study blocked, or /study not_today."
                    if channel == "telegram" and kind == "evening"
                    else ""
                )
            ),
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
            if record["channel"] == "telegram":
                chat_id = self.links.chat_of(ctx.owner_id)
                if self.telegram is None or chat_id is None:
                    self._finish(ctx, record, "failed", "Link the private Telegram bot first.")
                    return
                self.telegram.send(chat_id, record["body"])
                self._finish(ctx, record, "sent")
                return
            provider_ref = self.email.send(
                ctx, record["recipient"] or "", record["subject"], record["body"]
            )
            self._finish(ctx, record, "sent", provider_ref=provider_ref or None)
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
        self.coach.finish_delivery(
            ctx, record["id"], state, error=error, provider_ref=provider_ref
        )

    def _message(self, kind: str, plan: dict, document: dict, local_date: str) -> tuple[str, str]:
        track = plan["track"]
        milestone = plan["milestone"]
        title = track["title"] if track else "your study plan"
        subject = f"Study Coach - {local_date}"
        lines = [f"Study Coach · {local_date}", ""]
        if kind == "morning":
            lines.append(f"Today's focus for {title}:")
            if milestone:
                lines.extend(
                    [
                        f"{milestone['title']} · about {milestone['suggested_minutes']} minutes",
                        f"Why it fits: {track['goal']}",
                        f"Finish when: {milestone['finish_condition']}",
                    ]
                )
                smaller = milestone.get("suggested_smaller_version")
                if smaller:
                    lines.append(f"If time is tight: {smaller}")
                source = next(
                    (
                        item for item in document["sources"]
                        if item["id"] == milestone.get("source_id")
                    ),
                    None,
                )
                if source:
                    lines.append(f"Captured plan: {source['url']}")
            else:
                lines.append(
                    "There is no owner-approved milestone queued. Review a proposal or "
                    "choose a small next step in the app."
                )
            previous = next(
                (
                    item
                    for item in reversed(document["checkins"])
                    if item["track_id"] == (track["id"] if track else None)
                    and item["local_date"] < local_date
                ),
                None,
            )
            if previous and previous["state"] in {"too_much", "blocked", "not_today"}:
                lines.append(
                    "Your last check-in said the plan was too much, blocked, or not today; "
                    "you can adjust this proposal without carrying missed work as debt."
                )
            recovery = settings_recovery(document)
            if recovery:
                lines.append(f"If a reset would help: {recovery}. Rest does not need to be earned.")
        else:
            if milestone:
                lines.extend(
                    [
                        f"You planned {milestone['title']} "
                        f"(about {milestone['suggested_minutes']} minutes) for {title}.",
                        "How did it go: completed, partly done, too much, blocked, or not today?",
                    ]
                )
            else:
                lines.extend(
                    [
                        f"There was no approved study step queued for {title} today.",
                        "Did you study, change the plan, or leave it for another day?",
                    ]
                )
            checkin = plan["checkin"]
            if checkin:
                lines.append(
                    f"You already recorded: {checkin['state'].replace('_', ' ')}. "
                    "You can still adjust or pause the next step."
                )
            recovery = settings_recovery(document)
            if recovery:
                lines.append(f"If a reset would help: {recovery}. Rest does not need to be earned.")
        lines.extend(["", f"Open Study Coach to check in or edit the plan: {self.app_url}"])
        return "\n".join(lines), subject


def settings_recovery(document: dict) -> str | None:
    preferences = document["settings"]["recovery"]
    if not preferences["enabled"]:
        return None
    excluded = {item.casefold() for item in preferences["excluded"]}
    return next(
        (item for item in preferences["allowed"] if item.casefold() not in excluded),
        None,
    )


def _current_kind(local_time: time, morning: str, evening: str) -> str | None:
    time_value = local_time.strftime("%H:%M")
    if time_value < morning:
        return None
    return "morning" if time_value < evening else "evening"


def study_app_url(settings) -> str:
    if settings.public_host:
        return f"https://{settings.public_host}"
    redirect = urlsplit(settings.google_study_mail_redirect_uri)
    if redirect.scheme and redirect.netloc:
        return f"{redirect.scheme}://{redirect.netloc}"
    return f"http://127.0.0.1:{settings.port}"
