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
from assistant.jobs.service import TERMINAL
from assistant.reminders.scheduler import in_quiet_hours, owner_settings
from assistant.study_coach.email import (
    StudyEmailService,
    StudyMailReconnect,
    StudyMailRejected,
    StudyMailUnknown,
)
from assistant.study_coach.letters import write_requested_note
from assistant.study_coach.selection import schedule_kind
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.teaching import (
    evening_checkin,
    evening_work,
    letter_text,
    open_assignment,
)
from assistant.telegram.service import TelegramBot, TelegramLinks

log = logging.getLogger(__name__)
DISPATCH_STALE = timedelta(minutes=10)
TEACHER_WAIT = timedelta(minutes=10)
REPLY_REFRESH_SECONDS = 6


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
        self._requested_locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = (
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
                if now.minute % 5 == 0:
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
            channel = "email" if settings["channels"]["email"] else "telegram"
            body = (
                "Let's take a break from daily study notes. Has your goal, time, or energy changed?"
                " "
                "Tell me what would make studying feel doable again."
                if slot == "reset"
                else "Would you like to pick things back up with a different pace or focus? "
                "We can start from where you left off."
            )
            plan = {"track": track, "milestone": None}
            kind = "reset" if slot == "reset" else "weekly"
            subject = f"Study Coach · {local_date}"
            check_in = next(
                (
                    item for item in self.coach.data(ctx)["prepared"].values()
                    if item["track_id"] == track["id"] and item["move"] == "check_in"
                    and item["revision"] == track["revision"]
                ),
                None,
            ) if slot == "reset" else None
            if check_in:
                body, subject = letter_text(check_in, self.app_url), check_in["subject"]
            elif channel == "email":
                body = self._email_body(kind, plan, document, local_date)
            else:
                body = f"{body}\n\nTalk it through: {self.app_url}"
            self._deliver(
                ctx,
                channel,
                kind,
                local_date,
                plan,
                body,
                subject,
                settings,
                contact_key=f"replan:{track['id']}:{track['replan_key']}:{slot}",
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
        channels = [name for name in ("telegram", "email") if settings["channels"].get(name)]
        sent_keys = {item["key"] for item in document["deliveries"]}
        if all(f"{local_date}:{channel}:{kind}" in sent_keys for channel in channels):
            return
        slot = f"{local_date}:{kind}"
        prepared = _prepared(document, slot, track)
        if prepared is None:
            job = self.coach.queue_teacher(ctx, track, local_date, kind, slot)
            if (
                job is not None and job.state not in TERMINAL
                and now - datetime.fromisoformat(job.created_at) < TEACHER_WAIT
            ):
                return
            document = self.coach.data(ctx)
            prepared = document["prepared"].get(slot)
            if kind == "morning" and prepared and prepared["move"] == "check_in":
                return  # The track now waits for a conversation; the contact path sends it.
            prepared = _prepared(document, slot, track)
        if kind == "evening" and prepared and not prepared.get("grounded_evening"):
            prepared = None
        if replanning and not prepared:
            return  # Only the teacher can decide whether daily assignments should restart.
        for channel in channels:
            if prepared:
                self._deliver(
                    ctx, channel, kind, local_date,
                    {"track": plan["track"], "milestone": prepared.get("milestone")},
                    letter_text(prepared, self.app_url), prepared["subject"], settings,
                    assignment_id=prepared["assignment_id"],
                )
                continue
            message_plan, assignment_id = self._fallback_plan(kind, plan, document)
            if channel == "email":
                body = self._email_body(kind, message_plan, document, local_date)
                subject = f"Your study note · {local_date}"
            else:
                body, subject = self._message(kind, message_plan, document, local_date)
            if kind == "evening" and assignment_id:
                message_plan["milestone"] = None
            self._deliver(
                ctx, channel, kind, local_date, message_plan, body, subject, settings,
                assignment_id=assignment_id,
            )

    def _fallback_plan(
        self, kind: str, plan: dict, document: dict
    ) -> tuple[dict, str | None]:
        """Template content when the teacher can't write: re-issue the open assignment."""
        if kind == "evening":
            track_id, local_date = plan["track"]["id"], plan["local_date"]
            assignment_id, milestone = evening_work(document, track_id, local_date)
            assigned = next(
                (
                    item for item in document["assignments"]
                    if item["id"] == assignment_id and item["track_id"] == track_id
                ),
                None,
            )
            return {
                **plan,
                "milestone": {"title": assigned["title"]} if assigned else milestone,
                "checkin": evening_checkin(document, track_id, local_date),
            }, assignment_id
        current = open_assignment(document, plan["track"]["id"])
        if current is None:
            return plan, None
        if current["minutes"] > plan.get("session_minutes", 0):
            return {**plan, "milestone": None}, None
        step = {
            "id": current["id"],
            "title": current["title"],
            "finish_condition": current["finish_condition"],
            "suggested_minutes": current["minutes"],
            "suggested_smaller_version": "",
            "why_now": current["what"],
            "source_id": None,
            "problems": current["problems"],
        }
        return {**plan, "milestone": step}, current["id"]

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
        lock_key = (ctx.owner_id, request_id)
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
            except Exception:  # noqa: BLE001 - a failed read must not prevent a requested note
                log.warning("Study Coach could not refresh replies before writing a fresh note")
            document = self.coach.data(ctx)
            if track_id is None and discussion_id != document.get("discussion_id"):
                raise DomainError("conflict", "The discussion changed. Request your note again.")
            track = self.coach.track(ctx, track_id) if track_id is not None else None
            now = self.clock.now().astimezone(self.coach._timezone(ctx.owner_id))
            note = await write_requested_note(
                self.coach, ctx, self.models, document, track, now, request_id, self.app_url,
            )
            if track is not None:
                track = self.coach.track(ctx, track_id)
            await asyncio.to_thread(
                self._deliver, ctx, "email", "on_demand", now.date().isoformat(),
                {"track": track, "milestone": None}, note["body"], note["subject"],
                document["settings"], contact_key=key, fresh_note=True,
                discussion_id=document.get("discussion_id"), assignment_id=note["assignment_id"],
            )
            return self._requested_record(ctx, key)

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
        revised_evening = None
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
            if previous["kind"] == "evening" and not previous.get("grounded_evening"):
                document = self.coach.data(ctx)
                local_date = previous["local_date"]
                track = next(
                    (item for item in document["tracks"] if item["id"] == previous["track_id"]),
                    None,
                )
                if track:
                    plan, assignment_id = self._fallback_plan(
                        "evening", {"track": track, "local_date": local_date}, document,
                    )
                    if previous["channel"] == "email":
                        body = self._email_body("evening", plan, document, local_date)
                        subject = f"Your study note · {local_date}"
                    else:
                        body, _ = self._message("evening", plan, document, local_date)
                        subject = ""
                    milestone = None if assignment_id else plan["milestone"]
                    revised_evening = body, subject, assignment_id, milestone
        record = self.coach.retry_delivery(ctx, delivery_id, revised_evening=revised_evening)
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

    def _email_body(
        self, kind: str, plan: dict, document: dict, local_date: str, *, when: str = "Today"
    ) -> str:
        track, step = plan["track"], plan["milestone"]
        paragraphs = [] if track.get("tone") == "direct" else ["Hi,"]
        if kind == "reset":
            paragraphs.extend(
                [
                    "I'm going to leave a little room between study notes. Before we pick another "
                    "exercise, I'd like to hear whether the goal still fits the time you have.",
                    "What would make studying feel doable again? Reply whenever you feel ready.",
                ]
            )
        elif kind == "weekly":
            paragraphs.append(
                f"If {track['title']} is still on your mind, we can pick up with something "
                "that fits this week. Is there one part you’d like to come back to?"
            )
        elif kind == "evening":
            paragraphs.extend(_evening_letter(plan))
        elif step:
            study_date = plan.get("local_date", local_date)
            paragraphs.extend(_letter_context(track, step, document, study_date))
            title = " ".join(step["title"].split()).rstrip(".")
            finish = _prose_sentence(step["finish_condition"])
            minutes = step["suggested_minutes"]
            duration = f"{minutes} {'minute' if minutes == 1 else 'minutes'}"
            paragraphs.append(f"{when}, I'd give “{title}” about {duration}. {finish}")
            if guidance := _teaching_note(finish):
                paragraphs.append(guidance)
            if practice := _practice_links(step):
                paragraphs.append("\n".join(practice))
            smaller = _prose_sentence(step.get("suggested_smaller_version"))
            if smaller and smaller.casefold() != finish.casefold():
                paragraphs.append(f"If time gets away from you, try the short version. {smaller}")
            if source := _study_resource(step, document):
                paragraphs.append(f"Here's the material I had in mind.\n{source}")
        else:
            paragraphs.append(
                f"When you think about {track['title']}, which bit would you most like to "
                "understand better? We can find a place to start in our study conversation."
            )
        if kind in {"morning", "evening"} and (recovery := settings_recovery(document)):
            paragraphs.append(
                f"You had an idea for a break if you need one. {_prose_sentence(recovery)}"
            )
        paragraphs.append(f"Open our study conversation.\n{self.app_url}")
        return "\n\n".join(paragraphs)

    def _message(self, kind: str, plan: dict, document: dict, local_date: str) -> tuple[str, str]:
        track = plan["track"]
        milestone = plan["milestone"]
        title = track["title"] if track else "your study plan"
        subject = f"Your study note · {local_date}"
        lines = [] if track and track.get("tone") == "direct" else ["Hey,", ""]
        if kind == "morning":
            lines.append(f"Today's focus for {title}:")
            if milestone:
                lines.extend(
                    [
                        f"{milestone['title']} · about {milestone['suggested_minutes']} minutes",
                        milestone.get("why_now") or f"This supports your goal of {track['goal']}.",
                        f"Finish when: {milestone['finish_condition']}",
                    ]
                )
                smaller = milestone.get("suggested_smaller_version")
                lines.extend(_practice_links(milestone))
                if smaller:
                    lines.append(f"If time is tight: {smaller}")
                if link := _study_resource(milestone, document):
                    lines.append(f"Open your study resource: {link}")
            else:
                lines.append(
                    "How about using today to think about which part of your goal matters most?"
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
                lines.append("One focused session is plenty for today. We can adjust from there.")
            elif previous and previous["state"] == "completed":
                lines.append("You made time for the last step. Let's build on that today.")
            recovery = settings_recovery(document)
            if recovery:
                lines.append(f"If a reset would help: {recovery}. Rest does not need to be earned.")
        else:
            lines.extend(_evening_letter(plan))
            recovery = settings_recovery(document)
            if recovery:
                lines.append(f"If a reset would help: {recovery}. Rest does not need to be earned.")
        lines.extend(["", f"Tell me how it goes or open Study Coach: {self.app_url}"])
        return "\n".join(lines), subject


def _letter_context(track: dict, step: dict, document: dict, local_date: str) -> list[str]:
    reason = _prose_sentence(step.get("why_now"))
    goal = track["goal"]
    if not reason or reason in {
        f"This gives you practice toward your goal: {goal}.",
        f"This gives you a starting point for {goal}.",
        f"This supports your goal of {goal}.",
    }:
        reason = (
            f"For {track['title']}, I picked one exercise you can work through in a sitting. "
            "A single example gives you something concrete to explain when you’re done."
        )
    previous = max(
        (
            item
            for item in document["checkins"]
            if item["track_id"] == track["id"] and item["local_date"] < local_date
        ),
        key=lambda item: (item["local_date"], item["created_at"]),
        default=None,
    )
    if not previous or any(
        message["track_id"] == track["id"]
        and message["channel"] == "email"
        and message["state"] == "sent"
        and message["kind"] in {"morning", "on_demand"}
        and message["created_at"] > previous["created_at"]
        for message in document["deliveries"]
    ):
        return [reason]
    if previous["state"] == "completed":
        finished = next(
            (
                item
                for item in document["milestones"]
                if item["id"] == previous["milestone_id"] and item["state"] != "stale"
            ),
            None,
        )
        if finished and finished["title"] not in reason:
            return [
                f"You said you finished “{finished['title']}” last time. That gives us a "
                "concrete example to build from.",
                reason,
            ]
    if previous["state"] == "partial" and not reason.startswith("You said you "):
        return [
            "You got partway through the last exercise. That's useful to know as we go on.",
            reason,
        ]
    if previous["state"] == "not_today":
        return [
            "I'm glad you let me know you didn't get to it. We can pick up with today's work.",
            reason,
        ]
    return [reason]


def _teaching_note(finish: str) -> str | None:
    action = finish.split(" ", 1)[0].casefold()
    if action in {"trace", "work", "walk", "solve"}:
        return (
            "As you go, pause where you have to make a choice. If you can explain why you'd "
            "take that next step, you've got something worth keeping from the exercise. "
            "If you're still unsure, that's a useful question to bring back."
        )
    if action in {"explain", "recall", "describe"}:
        return (
            "Try putting it in your own words first. The place where you reach for your notes "
            "will give us a useful clue about what to revisit."
        )
    if action == "compare":
        return "Try both options against the same example. That's where the trade-off gets clearer."
    if action == "write":
        return (
            "Read back what you wrote as if you were seeing it for the first time. "
            "Where would you ask for an example?"
        )
    if action in {"read", "review"}:
        return (
            "Before you open the material, see what you can remember. "
            "Then check the part you were least sure about."
        )
    return None


def _evening_letter(plan: dict) -> list[str]:
    if plan["checkin"]:
        return [
            "Thanks for checking in already. I've got your update.",
            "Reply if there's more you'd like me to take into account next time.",
        ]
    step = plan["milestone"]
    opening = (
        f"Did you get a chance to try “{step['title']}” today?"
        if step
        else f"How did it go with {plan['track']['title']} today? Did you get a chance to study?"
    )
    return [
        opening,
        "If you started, where did you get stuck, or what started to click? If you didn't get "
        "to it, you can tell me that too. Your reply will help me pick the next step.",
    ]


def _prose_sentence(text: str | None) -> str:
    sentence = " ".join((text or "").split())
    if sentence and sentence[-1] not in ".!?":
        return sentence + "."
    return sentence


def _study_resource(step: dict, document: dict) -> str | None:
    source = next((item for item in document["sources"] if item["id"] == step.get("source_id")), {})
    return source.get("url") or step.get("source_url")


def _practice_links(step: dict) -> list[str]:
    lines = []
    for problem in step.get("problems", []):
        details = ", ".join(
            part for part in (
                problem.get("difficulty"),
                f"{problem['minutes']} min" if problem.get("minutes") else None,
            ) if part
        )
        line = f"{problem['title']} ({details})" if details else problem["title"]
        if url := problem.get("url"):
            line += f"\n{url}"
        lines.append(line)
    return lines


def settings_recovery(document: dict) -> str | None:
    preferences = document["settings"]["recovery"]
    if not preferences["enabled"]:
        return None
    excluded = {item.casefold() for item in preferences["excluded"]}
    return next(
        (item for item in preferences["allowed"] if item.casefold() not in excluded),
        None,
    )


def study_app_url(settings) -> str:
    if settings.public_host:
        return f"https://{settings.public_host}"
    redirect = urlsplit(settings.google_study_mail_redirect_uri)
    if redirect.scheme and redirect.netloc:
        return f"{redirect.scheme}://{redirect.netloc}"
    return f"http://127.0.0.1:{settings.port}"


def _prepared(document: dict, slot: str, track: dict) -> dict | None:
    prepared = document["prepared"].get(slot)
    if not prepared or prepared["track_id"] != track["id"]:
        return None
    return prepared if prepared["revision"] == track["revision"] else None
