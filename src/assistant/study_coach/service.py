"""Owner-scoped study tracks and plans stored only inside the encrypted vault."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.service import Job, JobService
from assistant.study_coach.context import workspace_context
from assistant.study_coach.engagement import next_contact, should_replan
from assistant.study_coach.practice_lists import MAX_LISTS, practice_lists_for
from assistant.study_coach.selection import schedule_kind, select_today
from assistant.study_coach.subscriptions import (
    latest_subscription,
    prefill_subscription_name,
    subscription_ready,
)
from assistant.study_coach.teaching import (
    OPEN_STATES,
    apply_reading,
    apply_requests,
    delivery_work,
    morning_delivery,
    new_assignment,
    open_assignment,
    outline_from_topics,
    record_report,
    save_teacher_result,
    set_track_status,
    track_status_history,
)
from assistant.study_coach.vault import (
    EncryptedStudyVault,
    RecoveryKeyInvalid,
    StudyVaultError,
    SystemKeyStore,
    VaultCorrupt,
    VaultLocked,
    VaultNotInitialized,
    VaultUnavailable,
)

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_SOURCES = 20
MAX_MILESTONES = 250
PENDING_REPLY_DAYS = 7
MAX_DISCUSSION_MESSAGES = 120


class StudyCoachService:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        vault: EncryptedStudyVault | None = None,
        jobs: JobService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.vault = vault or EncryptedStudyVault(db, SystemKeyStore(), clock.now)
        self.jobs = jobs

    def status(self, ctx: OwnerContext) -> dict:
        return self._vault_call(lambda: self.vault.status(ctx.owner_id))

    def setup(self, ctx: OwnerContext, request_id: str = "setup") -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        status = self._vault_call(lambda: self.vault.status(ctx.owner_id))
        if status["initialized"]:
            if status["recovery_confirmed"]:
                raise DomainError("conflict", "The study vault is already set up.")
            recovery_key, status = self._vault_call(
                lambda: self.vault.rotate_recovery(ctx.owner_id)
            )
            return {"vault": status, "recovery_key": recovery_key}
        status, recovery_key = self._vault_call(lambda: self.vault.initialize(ctx.owner_id))
        return {"vault": status, "recovery_key": recovery_key}

    def confirm_recovery(self, ctx: OwnerContext, recovery_key: str) -> dict:
        return self._vault_call(lambda: self.vault.confirm_recovery(ctx.owner_id, recovery_key))

    def unlock(self, ctx: OwnerContext, recovery_key: str) -> dict:
        return self._vault_call(lambda: self.vault.unlock(ctx.owner_id, recovery_key))

    def rotate_recovery(self, ctx: OwnerContext, request_id: str = "rotate-recovery") -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        recovery_key, status = self._vault_call(lambda: self.vault.rotate_recovery(ctx.owner_id))
        return {"vault": status, "recovery_key": recovery_key}

    def destroy(self, ctx: OwnerContext, request_id: str = "destroy") -> dict:
        if not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        self._vault_call(lambda: self.vault.destroy(ctx.owner_id))
        return {"deleted": True}

    def data(self, ctx: OwnerContext) -> dict:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        visible = {key: value for key, value in document.items() if key != "receipts"}
        visible["discussion"] = _discussion_view(document)
        visible["practice_lists"] = [
            item for item in document.get("practice_lists", [])
            if item["track_id"] is not None
            or item["discussion_id"] == document.get("discussion_id")
        ]
        visible["sources"] = [
            {key: value for key, value in source.items() if key not in {"text", "sha256"}}
            for source in document["sources"]
        ]
        return visible

    def source(self, ctx: OwnerContext, track_id: str, source_id: str) -> dict:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        _track(document, track_id)
        source = next(
            (
                item
                for item in document["sources"]
                if item["id"] == source_id and item["track_id"] == track_id
            ),
            None,
        )
        if source is None or source["state"] != "captured":
            raise DomainError("not_found", "That captured study page was not found.")
        return source

    def track(self, ctx: OwnerContext, track_id: str) -> dict:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        return _track(document, track_id)

    def letter_history(
        self, ctx: OwnerContext, track_id: str, *, local_date: str | None = None,
    ) -> tuple[list[dict], list[dict]]:
        """Return this track's retained discussions and dated schedule changes for a letter."""
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        track = _track(document, track_id)
        discussion = [
            item for item in document["discussion"] if item.get("track_id") == track_id
        ]
        if local_date:
            zone = self._timezone(ctx.owner_id)
            day = datetime.fromisoformat(local_date).replace(tzinfo=zone)
            start, end = day - timedelta(days=1), day + timedelta(days=1)
            # Preserve the actual Telegram exchange in order. The language model, not
            # keyword matching, interprets acknowledgements and progress against this
            # timeline. Include both sides so repeated coach messages are attributed to us.
            with self.db.read() as conn:
                rows = conn.execute(
                    """SELECT m.id, m.role, m.text, m.created_at FROM turns t
                       JOIN messages m ON m.turn_id = t.id AND m.owner_id = t.owner_id
                       WHERE t.owner_id = ? AND t.request_id GLOB 'telegram:[0-9]*'
                         AND m.created_at >= ? AND m.created_at < ?
                         AND m.state = 'complete'
                       ORDER BY m.created_at, m.ordinal""",
                    (ctx.owner_id, start.astimezone(UTC).isoformat(),
                     end.astimezone(UTC).isoformat()),
                ).fetchall()
            existing_ids = {item.get("id") for item in discussion}
            for row in rows:
                if row["id"] in existing_ids:
                    continue
                discussion.append(dict(
                    role=row["role"], text=row["text"], created_at=row["created_at"],
                    track_id=track_id, source="telegram", id=row["id"],
                ))
            discussion.sort(key=lambda item: datetime.fromisoformat(item["created_at"]))
            discussion = [
                {**item, "local_date": datetime.fromisoformat(item["created_at"]).astimezone(
                    zone,
                ).date().isoformat()}
                for item in discussion
            ]
        return discussion, track_status_history(document, track)

    def discussion(self, ctx: OwnerContext) -> list[dict]:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        return _discussion_view(document)[-40:]

    def new_discussion(self, ctx: OwnerContext, request_id: str) -> dict:
        def start(document: dict) -> dict:
            document["discussion_id"] = uuid.uuid4().hex
            return {"discussion_id": document["discussion_id"]}

        return self._once(ctx, "discussion.new", request_id, start)

    def discussion_result(
        self, ctx: OwnerContext, request_id: str, discussion_id: str | None
    ) -> dict | None:
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        if document.get("discussion_id") != discussion_id:
            raise DomainError("conflict", "A new discussion has started. Please send again.")
        receipt_id = f"{_discussion_operation(discussion_id)}:{request_id}"
        receipt = next((item for item in document["receipts"] if item["id"] == receipt_id), None)
        return receipt["result"] if receipt else None

    def save_discussion(
        self,
        ctx: OwnerContext,
        *,
        user_text: str,
        assistant_text: str,
        wording: str,
        request_id: str,
        track_id: str | None = None,
        draft: dict | None = None,
        draft_revision: int | None = None,
        actions: list[dict] | None = None,
        approved_subscription: dict | None = None,
        keep_current_draft: bool = False,
        discussion_id: str | None = None,
    ) -> dict:
        question = _message_text(user_text, "Message", 4000)
        answer = _message_text(assistant_text, "Reply", 4000)
        if wording not in {"model", "template"}:
            raise DomainError("invalid", "The study-coach reply mode is invalid.")
        offered = []
        for action in actions or []:
            option = {"kind": action["kind"]}
            if action["kind"] == "add_subscription":
                option["id"] = action.get("id") or uuid.uuid4().hex
                if action.get("starts_new"):
                    option["starts_new"] = True
                draft_values = _subscription_values(action.get("draft", {}), partial=True)
                if draft_values:
                    option["draft"] = draft_values
                    prefill_subscription_name(option)
            offered.append(option)

        def append(document: dict) -> dict:
            if document.get("discussion_id") != discussion_id:
                raise DomainError("conflict", "A new discussion has started. Please send again.")
            turn_actions = list(offered)
            if approved_subscription:
                latest = latest_subscription([
                    item for item in _discussion_view(document) if item.get("track_id") == track_id
                ])
                if (
                    not subscription_ready(latest)
                    or latest["id"] != approved_subscription["id"]
                    or latest["draft"] != approved_subscription["draft"]
                ):
                    raise DomainError(
                        "conflict", "The subscription draft changed. Review it before approving."
                    )
                if not latest.get("saved"):
                    subscription_request_id = f"chat-subscription:{latest['id']}"
                    cleaned = _subscription_values(latest["draft"])
                    self._apply_once(
                        document,
                        f"subscription.create:{subscription_request_id}",
                        lambda current: self._record_subscription(
                            current, cleaned, subscription_request_id,
                        ),
                    )
                turn_actions.append({**latest, "saved": True})
            action_fields = {"actions": turn_actions} if turn_actions else {}
            now = self.clock.now().isoformat()
            proposal = None
            draft_track = next((t for t in document["tracks"] if t["id"] == track_id), None)
            if draft and (
                (draft_track and draft_track["revision"] == draft_revision)
                or (
                    not track_id and not any(t["status"] != "completed" for t in document["tracks"])
                )
            ):
                try:
                    proposal = {
                        "id": uuid.uuid4().hex,
                        "title": _required_text(draft["title"], "Track title", 160),
                        "goal": _required_text(draft["goal"], "Study goal", 550),
                        "target_date": _date_value(
                            draft["target_date"] or None,
                            "Target date",
                            allow_none=True,
                        ),
                        "weekly_minutes": draft["weekly_minutes"] or None,
                        "track_id": track_id,
                        "revision": draft_revision,
                        **_direction_preferences(draft),
                        "topics": [
                            topic.strip()[:120] for topic in draft.get("topics") or []
                            if isinstance(topic, str) and topic.strip()
                        ][:30],
                    }
                except DomainError:
                    pass  # A malformed draft must not discard an otherwise valid reply.
            elif keep_current_draft:
                latest = next(
                    (
                        item for item in reversed(_current_discussion(document))
                        if item.get("track_id") == track_id
                    ),
                    {},
                )
                previous = latest.get("direction_draft")
                current_revision = draft_track["revision"] if draft_track else None
                if previous and previous.get("revision") == current_revision:
                    proposal = previous
            for track in document["tracks"]:
                if track["id"] == track_id and track["status"] == "replan_needed":
                    track["replan_discussion_started"] = True
            document.setdefault("discussion", []).extend(
                [
                    {
                        "role": "user",
                        "text": question,
                        "created_at": now,
                        "track_id": track_id,
                        "discussion_id": discussion_id,
                    },
                    {
                        "role": "assistant",
                        "text": answer,
                        "wording": wording,
                        "created_at": now,
                        "track_id": track_id,
                        "discussion_id": discussion_id,
                        **({"direction_draft": proposal} if proposal else {}),
                        **action_fields,
                    },
                ]
            )
            document["discussion"] = document["discussion"][-MAX_DISCUSSION_MESSAGES:]
            return {"reply": answer, "wording": wording, **action_fields}

        return self._once(ctx, _discussion_operation(discussion_id), request_id, append)

    def set_verified_email(self, ctx: OwnerContext, address: str) -> dict:
        cleaned = address.strip().lower()
        if not cleaned or len(cleaned) > 320 or "@" not in cleaned:
            raise DomainError("invalid", "Google did not provide a verified email address.")

        def update(document: dict) -> dict:
            document["settings"]["email_address"] = cleaned
            return document

        return self._vault_call(lambda: self.vault.update(ctx.owner_id, update))["settings"]

    def clear_verified_email(self, ctx: OwnerContext) -> dict:
        def update(document: dict) -> dict:
            document["settings"]["email_address"] = None
            return document

        return self._vault_call(lambda: self.vault.update(ctx.owner_id, update))["settings"]

    def deliveries(self, ctx: OwnerContext) -> list[dict]:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        return [item for item in document.get("deliveries", []) if not item.get("erased")][-30:]

    def claim_delivery(self, ctx: OwnerContext, record: dict, stale_before: str) -> dict | None:
        claimed: dict | None = None

        def claim(document: dict) -> dict:
            nonlocal claimed
            deliveries = document.setdefault("deliveries", [])
            existing = next((item for item in deliveries if item["key"] == record["key"]), None)
            if existing is not None:
                if existing["state"] == "dispatching" and existing["updated_at"] < stale_before:
                    existing.update(
                        state="unknown",
                        error="The worker stopped before confirming delivery; it was not retried.",
                        updated_at=self.clock.now().isoformat(),
                    )
                return document
            if _already_delivered_slot(document, record):
                return document
            _check_requested_work(document, record)
            document["deliveries"].append(record)
            document["deliveries"] = document["deliveries"][-120:]
            claimed = record
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, claim))
        return claimed

    def finish_delivery(
        self,
        ctx: OwnerContext,
        delivery_id: str,
        state: str,
        *,
        error: str | None = None,
        provider_ref: str | None = None,
    ) -> dict:
        if state not in {"sent", "failed", "unknown"}:
            raise DomainError("invalid", "The study delivery state is invalid.")
        result: dict = {}

        def finish(document: dict) -> dict:
            delivery = next(
                (item for item in document.get("deliveries", []) if item["id"] == delivery_id),
                None,
            )
            if delivery is None:
                raise DomainError("not_found", "That study delivery was not found.")
            if delivery["state"] not in {"dispatching", "unknown"}:
                result["delivery"] = delivery
                return document
            finished_at = self.clock.now().isoformat()
            if state == "sent" and (draft := delivery.pop("assignment_draft", None)):
                track_id = delivery["track_id"]
                track = next((item for item in document["tracks"] if item["id"] == track_id), None)
                if track:
                    previous = next((
                        item for item in document["assignments"]
                        if item["track_id"] == track_id and item["id"] == draft.get("supersedes_id")
                        and item["state"] in OPEN_STATES
                    ), None)
                    if previous and track["revision"] == delivery["track_revision"]:
                        previous.update(state="replaced", updated_at=finished_at)
                    else:
                        previous = None
                    assignment = new_assignment(
                        document, track_id, draft, move=draft["move"],
                        kind=previous["kind"] if previous else "extra",
                        problems=draft["problems"], local_date=delivery["local_date"],
                        now=finished_at, parent_id=previous["id"] if previous else None,
                    )
                    delivery["assignment_id"] = assignment["id"]
            delivery.update(
                state=state,
                error=_optional_text(error, 500),
                provider_ref=_optional_text(provider_ref, 200),
                updated_at=finished_at,
            )
            result["delivery"] = delivery
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, finish))
        return result["delivery"]

    def retry_delivery(self, ctx: OwnerContext, delivery_id: str) -> dict:
        result: dict = {}

        def retry(document: dict) -> dict:
            delivery = next(
                (item for item in document.get("deliveries", []) if item["id"] == delivery_id),
                None,
            )
            if delivery is None:
                raise DomainError("not_found", "That study delivery was not found.")
            if delivery["state"] != "failed":
                raise DomainError(
                    "conflict",
                    "Only a confirmed failure can be retried; an unknown send is never retried.",
                )
            if _already_delivered_slot(document, delivery):
                raise DomainError(
                    "conflict", "This study note already went out on another channel.",
                )
            _check_requested_work(document, delivery)
            delivery.update(
                state="dispatching",
                attempt=delivery.get("attempt", 1) + 1,
                error=None,
                updated_at=self.clock.now().isoformat(),
            )
            result["delivery"] = delivery
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, retry))
        return result["delivery"]

    def capture_tracks(self, ctx: OwnerContext) -> list[dict]:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        return [
            {"id": track["id"], "title": track["title"]}
            for track in document["tracks"]
            if track["status"] == "active"
        ]

    def queue_milestone_extraction(
        self, ctx: OwnerContext, track_id: str, source_id: str, request_id: str
    ) -> Job:
        if self.jobs is None:
            raise DomainError("unavailable", "Study-plan extraction is not available right now.")
        track = self.track(ctx, track_id)
        self.source(ctx, track_id, source_id)
        return self.jobs.enqueue(
            ctx,
            None,
            "study.milestone.extract",
            {
                "track_id": track_id,
                "source_id": source_id,
                "track_revision": track["revision"],
            },
            request_id,
        )

    def create_subscription(self, ctx: OwnerContext, values: dict, request_id: str) -> dict:
        cleaned = _subscription_values(values)
        return self._once(
            ctx, "subscription.create", request_id,
            lambda document: self._record_subscription(document, cleaned, request_id),
        )

    def _record_subscription(self, document: dict, cleaned: dict, request_id: str) -> dict:
        if len(document["subscriptions"]) >= 100:
            raise DomainError("limit", "A study vault can hold up to 100 subscriptions.")
        record = {"id": uuid.uuid4().hex, **cleaned, "created_at": self.clock.now().isoformat()}
        document["subscriptions"].append(record)
        if request_id.startswith("chat-subscription:"):
            action_id = request_id.removeprefix("chat-subscription:")
            for message in document.get("discussion", []):
                for action in message.get("actions", []):
                    if action["kind"] == "add_subscription" and action.get("id") == action_id:
                        action["saved"] = True
        return record

    def update_subscription(
        self, ctx: OwnerContext, subscription_id: str, values: dict, request_id: str
    ) -> dict:
        allowed = {"name", "provider", "subject", "expires_on", "url", "notes"}
        if not values or set(values) - allowed:
            raise DomainError("invalid", "No valid subscription changes were supplied.")
        cleaned = {}
        for key, label, limit in (
            ("name", "Subscription name", 120),
            ("provider", "Provider", 120),
            ("subject", "Subject", 160),
        ):
            if key in values:
                cleaned[key] = _required_text(values[key], label, limit)
        if "expires_on" in values:
            cleaned["expires_on"] = _date_value(
                values["expires_on"], "Expiry date", allow_none=True
            )
        if "url" in values:
            cleaned["url"] = _optional_url(values["url"])
        if "notes" in values:
            cleaned["notes"] = _optional_text(values["notes"], 1000)

        def update(document: dict) -> dict:
            subscription = next(
                (item for item in document["subscriptions"] if item["id"] == subscription_id),
                None,
            )
            if subscription is None:
                raise DomainError("not_found", "That study subscription was not found.")
            subscription.update(cleaned)
            subscription["updated_at"] = self.clock.now().isoformat()
            return subscription

        return self._once(ctx, "subscription.update", request_id, update)

    def create_track(
        self,
        ctx: OwnerContext,
        values: dict,
        request_id: str,
        *,
        paused: bool = False,
        proposal_id: str | None = None,
    ) -> dict:
        title = _required_text(values.get("title"), "Track title", 160)
        goal = _required_text(values.get("goal"), "Study goal", 1000)
        target_date = _date_value(values.get("target_date"), "Target date", allow_none=True)
        weekly_minutes = _minutes(values.get("weekly_minutes"), "Weekly minutes", allow_none=True)
        workspace_id = self._learning_workspace(ctx, values.get("workspace_id"))
        subscription_ids = values.get("subscription_ids", [])
        if not isinstance(subscription_ids, list) or len(subscription_ids) > 20:
            raise DomainError("invalid", "Choose up to 20 subscriptions for this track.")
        record_id = uuid.uuid4().hex
        local_now = (
            self.clock.now().astimezone(self._timezone(ctx.owner_id)) if proposal_id else None
        )

        def create(document: dict) -> dict:
            if proposal_id:
                latest = _current_discussion(document)[-1:]
                if (
                    not latest
                    or (latest[0].get("direction_draft") or {}).get("id") != proposal_id
                    or any(item["status"] != "completed" for item in document["tracks"])
                ):
                    raise DomainError(
                        "conflict", "This direction has changed. Continue the discussion."
                    )
            if len(document["tracks"]) >= 50:
                raise DomainError("limit", "A study vault can hold up to 50 study tracks.")
            known = {item["id"] for item in document["subscriptions"]}
            if any(not isinstance(item, str) or item not in known for item in subscription_ids):
                raise DomainError("invalid", "A selected subscription does not exist.")
            now = self.clock.now().isoformat()
            record = {
                "id": record_id,
                "title": title,
                "goal": goal,
                "target_date": target_date,
                "weekly_minutes": weekly_minutes,
                "pace": "balanced",
                "tone": "warm",
                "study_preferences": None,
                "workspace_id": workspace_id,
                **_direction_preferences(values),
                "outline": outline_from_topics(values.get("topics")),
                "notebook": "",
                "subscription_ids": list(dict.fromkeys(subscription_ids)),
                "status": "paused" if paused else "active",
                **({"awaiting_start": True} if paused else {}),
                "revision": 1,
                "created_at": now,
                "updated_at": now,
            }
            if local_now is not None:
                self._start_schedule(document, record, local_now)
                for message in _current_discussion(document):
                    if message.get("track_id") is None:
                        message["track_id"] = record_id
            if proposal_id or paused:
                for source in practice_lists_for(document, None):
                    source["track_id"] = record_id
            document["tracks"].append(record)
            return record

        return self._once(
            ctx,
            "direction.start" if proposal_id else "track.create",
            proposal_id or request_id,
            create,
        )

    @staticmethod
    def _start_schedule(document: dict, track: dict, local_now: datetime) -> None:
        settings = document["settings"]
        missed_morning = local_now.strftime("%H:%M") >= settings["morning_time"]
        track["scheduled_from"] = (
            local_now.date() + timedelta(days=int(missed_morning))
        ).isoformat()
        track.pop("awaiting_start", None)
        settings.update(
            engagement_paused=False,
            engagement_since=local_now.astimezone(UTC).isoformat(),
        )

    def start_coaching(
        self,
        ctx: OwnerContext,
        *,
        track_id: str | None,
        proposal_id: str | None,
        request_id: str,
    ) -> dict:
        if bool(track_id) == bool(proposal_id):
            raise DomainError("invalid", "Choose one study direction to start.")
        if proposal_id:
            for item in reversed(self.discussion(ctx)):
                draft = item.get("direction_draft")
                if draft and draft["id"] == proposal_id:
                    if draft.get("track_id"):
                        values = {
                            key: value
                            for key, value in draft.items()
                            if key not in {"id", "track_id", "revision"}
                        }
                        return self.update_track(
                            ctx,
                            draft["track_id"],
                            values,
                            request_id,
                            proposal_id=proposal_id,
                        )
                    return self.create_track(ctx, draft, request_id, proposal_id=proposal_id)
            raise DomainError("not_found", "This setup draft is no longer available.")

        local_now = self.clock.now().astimezone(self._timezone(ctx.owner_id))

        def start(document: dict) -> dict:
            track = _track(document, track_id)
            if track["status"] not in {"paused", "replan_needed"}:
                raise DomainError("conflict", "This study direction is not waiting to start.")
            now = self.clock.now().isoformat()
            set_track_status(track, "active", now)
            track.update(revision=track["revision"] + 1, updated_at=now)
            self._start_schedule(document, track, local_now)
            return track

        return self._once(ctx, "direction.resume", request_id, start)

    def update_track(
        self,
        ctx: OwnerContext,
        track_id: str,
        values: dict,
        request_id: str,
        *,
        proposal_id: str | None = None,
    ) -> dict:
        allowed = {"title", "goal", "target_date", "weekly_minutes", "subscription_ids", "status"}
        allowed.update({"pace", "tone", "study_preferences", "workspace_id", "topics"})
        if not values or set(values) - allowed:
            raise DomainError("invalid", "No valid study-track changes were supplied.")
        cleaned = _direction_preferences(values)
        if "workspace_id" in values:
            cleaned["workspace_id"] = self._learning_workspace(ctx, values["workspace_id"])
        if "title" in values:
            cleaned["title"] = _required_text(values["title"], "Track title", 160)
        if "goal" in values:
            cleaned["goal"] = _required_text(values["goal"], "Study goal", 1000)
        if "target_date" in values:
            cleaned["target_date"] = _date_value(
                values["target_date"], "Target date", allow_none=True
            )
        if "weekly_minutes" in values:
            cleaned["weekly_minutes"] = _minutes(
                values["weekly_minutes"], "Weekly minutes", allow_none=True
            )
        if "topics" in values:
            cleaned["outline"] = outline_from_topics(values["topics"])
        if "status" in values:
            if values["status"] not in {"active", "paused", "completed"}:
                raise DomainError("invalid", "Track status must be active, paused, or completed.")
            cleaned["status"] = values["status"]
        local_now = (
            self.clock.now().astimezone(self._timezone(ctx.owner_id)) if proposal_id else None
        )

        def update(document: dict) -> dict:
            track = _track(document, track_id)
            if proposal_id:
                latest = next(
                    (
                        item
                        for item in reversed(_current_discussion(document))
                        if item.get("track_id") == track_id
                    ),
                    {},
                )
                draft = latest.get("direction_draft") or {}
                if draft.get("id") != proposal_id or draft.get("revision") != track["revision"]:
                    raise DomainError(
                        "conflict", "This direction has changed. Continue the discussion."
                    )
                if track["status"] in {"paused", "replan_needed"}:
                    cleaned["status"] = "active"
            if "subscription_ids" in values:
                ids = values["subscription_ids"]
                known = {item["id"] for item in document["subscriptions"]}
                if (
                    not isinstance(ids, list)
                    or len(ids) > 20
                    or any(not isinstance(item, str) or item not in known for item in ids)
                ):
                    raise DomainError("invalid", "A selected subscription does not exist.")
                cleaned["subscription_ids"] = list(dict.fromkeys(ids))
            if any(
                key in cleaned and cleaned[key] != track[key]
                for key in ("goal", "title", "subscription_ids")
            ):
                self._stale_candidates(document, track_id)
                if "title" in cleaned and cleaned["title"] != track["title"]:
                    cleaned.setdefault("subscription_ids", [])
            now = self.clock.now().isoformat()
            if "status" in cleaned:
                set_track_status(track, cleaned["status"], now)
            track.update(cleaned)
            track["revision"] += 1
            track["updated_at"] = now
            if cleaned.get("status") == "active":
                track.pop("awaiting_start", None)
                if local_now is not None:
                    self._start_schedule(document, track, local_now)
                else:
                    document["settings"].update(
                        engagement_paused=False,
                        engagement_since=track["updated_at"],
                    )
            return track

        return self._once(
            ctx,
            "direction.apply" if proposal_id else "track.update",
            proposal_id or request_id,
            update,
        )

    def delete_track(self, ctx: OwnerContext, track_id: str, request_id: str) -> dict:
        def delete(document: dict) -> dict:
            _track(document, track_id)
            document["tracks"] = [item for item in document["tracks"] if item["id"] != track_id]
            removed_sources = {
                item["id"] for item in document["sources"] if item["track_id"] == track_id
            }
            removed_lists = {
                item["id"] for item in document.get("practice_lists", [])
                if item["track_id"] == track_id
            }
            document["sources"] = [
                item for item in document["sources"] if item["id"] not in removed_sources
            ]
            document["practice_lists"] = [
                item for item in document.get("practice_lists", []) if item["track_id"] != track_id
            ]
            document["milestones"] = [
                item
                for item in document["milestones"]
                if item["track_id"] != track_id and item.get("source_id") not in removed_sources
            ]
            document["checkins"] = [
                item for item in document["checkins"] if item["track_id"] != track_id
            ]
            document["discussion"] = [
                item for item in document.get("discussion", []) if item.get("track_id") != track_id
            ]
            for delivery in document["deliveries"]:
                if delivery.get("track_id") != track_id:
                    continue
                # Keep the delivery key so another track can't send again in the same slot.
                delivery.update(
                    erased=True,
                    track_id=None,
                    body="",
                    subject="",
                    milestone=None,
                    recipient=None,
                    provider_ref=None,
                    accept_reply=False,
                )
            removed_ids = {track_id, *removed_sources, *removed_lists}
            document["receipts"] = [
                item
                for item in document["receipts"]
                if not (
                    isinstance(item.get("result"), dict)
                    and (
                        item["result"].get("id") in removed_ids
                        or item["result"].get("track_id") == track_id
                    )
                )
            ]
            return {"deleted": track_id}

        return self._once(ctx, "track.delete", request_id, delete)

    def add_practice_list(
        self,
        ctx: OwnerContext,
        *,
        track_id: str | None,
        discussion_id: str | None,
        title: str,
        url: str | None,
        problems: list[dict],
        request_id: str,
    ) -> dict:
        title = _optional_text(title, 200) or "Practice list"

        def add(document: dict) -> dict:
            if track_id is not None:
                _track(document, track_id)
            elif discussion_id != document.get("discussion_id"):
                raise DomainError("conflict", "The discussion changed. Add the list again here.")
            lists = document.setdefault("practice_lists", [])
            if len(lists) >= MAX_LISTS:
                raise DomainError(
                    "limit", f"The study vault can hold up to {MAX_LISTS} practice lists.",
                )
            record = {
                "id": uuid.uuid4().hex,
                "track_id": track_id,
                "discussion_id": discussion_id,
                "title": title,
                "url": url,
                "problem_count": len(problems),
                "problems": problems,
            }
            lists.append(record)
            return {key: value for key, value in record.items() if key != "problems"}

        return self._once(ctx, "practice-list.add", request_id, add)

    def delete_practice_list(self, ctx: OwnerContext, list_id: str, request_id: str) -> dict:
        def remove(document: dict) -> dict:
            lists = document.get("practice_lists", [])
            if not any(item["id"] == list_id for item in lists):
                raise DomainError("not_found", "That practice list was not found.")
            document["practice_lists"] = [item for item in lists if item["id"] != list_id]
            for receipt in document["receipts"]:
                if receipt["id"].startswith("practice-list.add:"):
                    if receipt["result"].get("id") == list_id:
                        receipt["result"] = {"id": list_id, "deleted": True}
            return {"deleted": list_id}

        return self._once(ctx, "practice-list.delete", request_id, remove)

    def delete_source(
        self, ctx: OwnerContext, track_id: str, source_id: str, request_id: str
    ) -> dict:
        def delete(document: dict) -> dict:
            _track(document, track_id)
            source = next(
                (
                    item
                    for item in document["sources"]
                    if item["id"] == source_id and item["track_id"] == track_id
                ),
                None,
            )
            if source is None:
                raise DomainError("not_found", "That captured study page was not found.")
            document["sources"] = [item for item in document["sources"] if item["id"] != source_id]
            for milestone in document["milestones"]:
                if milestone.get("source_id") == source_id:
                    milestone.update(state="stale", source_id=None, quote=None)
                    milestone["updated_at"] = self.clock.now().isoformat()
            return {"deleted": source_id}

        return self._once(ctx, "source.delete", request_id, delete)

    def delete_subscription(self, ctx: OwnerContext, subscription_id: str, request_id: str) -> dict:
        def delete(document: dict) -> dict:
            if not any(item["id"] == subscription_id for item in document["subscriptions"]):
                raise DomainError("not_found", "That study subscription was not found.")
            if any(subscription_id in track["subscription_ids"] for track in document["tracks"]):
                raise DomainError("conflict", "Remove this subscription from its tracks first.")
            document["subscriptions"] = [
                item for item in document["subscriptions"] if item["id"] != subscription_id
            ]
            return {"deleted": subscription_id}

        return self._once(ctx, "subscription.delete", request_id, delete)

    def capture_source(
        self,
        ctx: OwnerContext,
        track_id: str,
        *,
        url: str,
        title: str,
        text: str,
        selection: bool,
        request_id: str,
    ) -> dict:
        safe_url = _safe_page_url(url)
        clean_title = _optional_text(title, 300) or urlsplit(safe_url).hostname or "Study page"
        clean_text = _captured_text(text)
        if len(clean_text.encode("utf-8")) > 2_100_000:
            raise DomainError("too_large", "Captured text is limited to 2 MiB.")
        source_id = uuid.uuid4().hex
        result = {
            "id": source_id,
            "track_id": track_id,
            "title": clean_title,
            "url": safe_url,
            "selection": bool(selection),
            "characters": len(clean_text),
        }

        def create(document: dict) -> dict:
            _track(document, track_id)
            if len(document["sources"]) >= MAX_SOURCES:
                raise DomainError(
                    "limit", f"A study vault can hold up to {MAX_SOURCES} captured pages."
                )
            document["sources"].append(
                {
                    **result,
                    "text": clean_text,
                    "sha256": hashlib.sha256(clean_text.encode("utf-8")).hexdigest(),
                    "captured_at": self.clock.now().isoformat(),
                    "state": "captured",
                }
            )
            return result

        return self._once(ctx, "source.capture", request_id, create)

    def propose_milestone(
        self, ctx: OwnerContext, track_id: str, values: dict, request_id: str
    ) -> dict:
        title = _required_text(values.get("title"), "Milestone title", 200)
        finish = _required_text(values.get("finish_condition"), "Finish condition", 500)
        smaller = _optional_text(values.get("smaller_version"), 300)
        minutes = _minutes(values.get("minutes"), "Estimated minutes")
        target_date = _date_value(values.get("target_date"), "Milestone date", allow_none=True)
        source_id = values.get("source_id")
        quote = _optional_text(values.get("quote"), 500)
        milestone_id = uuid.uuid4().hex

        def create(document: dict) -> dict:
            _track(document, track_id)
            if _milestone_count(document) >= MAX_MILESTONES:
                raise DomainError("limit", "A study vault can hold up to 250 milestones.")
            source = None
            if source_id is not None:
                source = next(
                    (
                        item
                        for item in document["sources"]
                        if item["id"] == source_id and item["track_id"] == track_id
                    ),
                    None,
                )
                if source is None or not quote or not _contains_quote(source["text"], quote):
                    raise DomainError(
                        "invalid",
                        "A source-linked milestone must quote text from this track's capture.",
                    )
            now = self.clock.now().isoformat()
            milestone = {
                "id": milestone_id,
                "track_id": track_id,
                "title": title,
                "finish_condition": finish,
                "smaller_version": smaller,
                "minutes": minutes,
                "target_date": target_date,
                "source_id": source_id,
                "quote": quote,
                "state": "proposed",
                "created_at": now,
                "updated_at": now,
            }
            document["milestones"].append(milestone)
            return milestone

        return self._once(ctx, "milestone.propose", request_id, create)

    def save_extracted_milestones(
        self,
        ctx: OwnerContext,
        track_id: str,
        source_id: str,
        expected_track_revision: int,
        values: list[dict],
        request_id: str,
    ) -> list[dict]:
        if not isinstance(values, list) or not 1 <= len(values) <= 12:
            raise DomainError("invalid", "The course-plan proposal must contain 1 to 12 items.")

        def create(document: dict) -> list[dict]:
            track = _track(document, track_id)
            if track["revision"] != expected_track_revision:
                raise DomainError(
                    "stale_revision",
                    "The study track changed while its course plan was being reviewed.",
                )
            source = next(
                (
                    item
                    for item in document["sources"]
                    if item["id"] == source_id and item["track_id"] == track_id
                ),
                None,
            )
            if source is None or source["state"] != "captured":
                raise DomainError("not_found", "That captured study page was not found.")
            if _milestone_count(document) + len(values) > MAX_MILESTONES:
                raise DomainError("limit", "A study vault can hold up to 250 milestones.")
            proposals = []
            now = self.clock.now().isoformat()
            for value in values:
                title = _required_text(value.get("title"), "Milestone title", 200)
                finish = _required_text(value.get("finish_condition"), "Finish condition", 500)
                smaller = _optional_text(value.get("smaller_version"), 300)
                minutes = _minutes(value.get("minutes"), "Estimated minutes")
                target_date = _date_value(
                    value.get("target_date") or None, "Milestone date", allow_none=True
                )
                quote = _required_text(value.get("quote"), "Source quote", 500)
                if not _contains_quote(source["text"], quote):
                    raise DomainError(
                        "invalid", "A proposed milestone quote is not in the captured page."
                    )
                proposals.append(
                    {
                        "id": uuid.uuid4().hex,
                        "track_id": track_id,
                        "title": title,
                        "finish_condition": finish,
                        "smaller_version": smaller,
                        "minutes": minutes,
                        "target_date": target_date,
                        "source_id": source_id,
                        "quote": quote,
                        "why_now": _optional_text(value.get("why_now"), 300),
                        "state": "proposed",
                        "created_at": now,
                        "updated_at": now,
                    }
                )
            document["milestones"].extend(proposals)
            return proposals

        return self._once(ctx, "milestone.extract", request_id, create)

    def review_milestone(
        self, ctx: OwnerContext, milestone_id: str, values: dict, request_id: str
    ) -> dict:
        state = values.get("state")
        if state not in {"accepted", "dismissed"}:
            raise DomainError("invalid", "Choose whether to accept or dismiss this proposal.")
        cleaned = {"state": state}
        if "title" in values:
            cleaned["title"] = _required_text(values["title"], "Milestone title", 200)
        if "finish_condition" in values:
            cleaned["finish_condition"] = _required_text(
                values["finish_condition"], "Finish condition", 500
            )
        if "smaller_version" in values:
            cleaned["smaller_version"] = _optional_text(values["smaller_version"], 300)
        if "minutes" in values:
            cleaned["minutes"] = _minutes(values["minutes"], "Estimated minutes")
        if "target_date" in values:
            cleaned["target_date"] = _date_value(
                values["target_date"], "Milestone date", allow_none=True
            )

        def review(document: dict) -> dict:
            milestone = next(
                (item for item in document["milestones"] if item["id"] == milestone_id), None
            )
            if milestone is None:
                raise DomainError("not_found", "That proposed milestone was not found.")
            reviewable_states = {"proposed", "needs_review"}
            if state == "dismissed":
                reviewable_states.add("stale")
            if milestone["state"] not in reviewable_states:
                raise DomainError("conflict", "This milestone is not waiting for review.")
            milestone.update(cleaned)
            milestone["updated_at"] = self.clock.now().isoformat()
            return milestone

        return self._once(ctx, "milestone.review", request_id, review)

    def settings(self, ctx: OwnerContext, values: dict | None = None) -> dict:
        if values is None:
            document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
            return document["settings"]
        allowed = {
            "enabled",
            "morning_time",
            "evening_time",
            "channels",
            "availability",
            "recovery",
        }
        if not values or set(values) - allowed:
            raise DomainError("invalid", "No valid study-coach settings were supplied.")
        cleaned = _clean_settings(values)
        current = self.settings(ctx)
        merged = {**current, **cleaned}
        if merged["evening_time"] <= merged["morning_time"]:
            raise DomainError(
                "invalid", "The evening check-in time must be later than the morning time."
            )

        def update(document: dict) -> dict:
            document["settings"].update(cleaned)
            return document

        updated = self._vault_call(lambda: self.vault.update(ctx.owner_id, update))
        return updated["settings"]

    def today(
        self,
        ctx: OwnerContext,
        at: datetime | None = None,
        *,
        track_id: str | None = None,
        allow_replan: bool = False,
    ) -> dict:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        if track_id:
            track = _track(document, track_id)
            if allow_replan and track["status"] == "replan_needed":
                track = {**track, "status": "active"}
            document["tracks"] = [track]
        now = at or self.clock.now()
        day = now.astimezone(self._timezone(ctx.owner_id)).date()
        plan = self._select_day(ctx, document, day)
        current = open_assignment(document, plan["track"]["id"]) if plan["track"] else None
        if plan["track"] and current is None:
            current = next((
                item for item in reversed(document["assignments"])
                if item["track_id"] == plan["track"]["id"] and item["kind"] == "extra"
                and item["state"] in OPEN_STATES and day.isoformat() in item["issued"]
            ), None)
        plan["assignment"] = {
            key: current[key]
            for key in ("id", "title", "what", "finish_condition", "minutes", "problems")
        } if current else None
        return plan

    def _select_day(self, ctx: OwnerContext, document: dict, day: date) -> dict:
        context = {
            track["id"]: workspace_context(
                self.db,
                self.clock,
                ctx,
                track["workspace_id"],
                day.isoformat(),
            )
            for track in document["tracks"]
            if track["status"] == "active" and track.get("workspace_id")
        }
        return select_today(document, day, context)

    def _learning_workspace(self, ctx: OwnerContext, workspace_id: str | None) -> str | None:
        if workspace_id is None:
            return None
        with self.db.read() as conn:
            # The personal workspace is excluded even when its ID is supplied explicitly.
            row = conn.execute(
                """SELECT id FROM workspaces WHERE owner_id = ? AND id = ?
                   AND archived_at IS NULL AND personal = 0""",
                (ctx.owner_id, workspace_id),
            ).fetchone()
        if row is None:
            raise DomainError("not_found", "Choose one of your active learning workspaces.")
        return row["id"]

    def contact(
        self, ctx: OwnerContext, day: date, track_id: str | None
    ) -> tuple[dict, str] | None:
        """Advance the contact cadence atomically, without altering study history."""
        result = None
        now = self.clock.now().isoformat()
        today = day.isoformat()
        snapshot = self.data(ctx)
        zone = self._timezone(ctx.owner_id)
        last_practiced = ""
        for active in snapshot["tracks"]:
            if active["status"] != "active" or not active.get("workspace_id"):
                continue
            signal = workspace_context(self.db, self.clock, ctx, active["workspace_id"], today)
            if recent := signal.get("last_practiced"):
                last_practiced = max(
                    last_practiced,
                    datetime.fromisoformat(recent).astimezone(zone).date().isoformat(),
                )
        if not any(
            t["status"] == "replan_needed" for t in snapshot["tracks"]
        ) and not should_replan(
            snapshot,
            today,
            snapshot["settings"].get("engagement_since", ""),
            last_practiced,
        ):
            return None

        def advance(document: dict) -> dict:
            nonlocal result
            if document["settings"].get("engagement_paused"):
                return document
            track = next((t for t in document["tracks"] if t["status"] == "replan_needed"), None)
            if track is None:
                track = next((t for t in document["tracks"] if t["id"] == track_id), None)
                if (
                    track is None
                    or track["status"] != "active"
                    or not should_replan(
                        document,
                        today,
                        document["settings"].get("engagement_since", ""),
                        last_practiced,
                    )
                ):
                    return document
                set_track_status(track, "replan_needed", now)
                track.update(updated_at=now, revision=track["revision"] + 1)
                track["replan_key"] = uuid.uuid4().hex
                track["replan_discussion_started"] = False
            if any(item["track_id"] == track["id"] for item in document["pending_replies"]):
                return document
            kind, finished = next_contact(document, track, today)
            if finished:
                set_track_status(track, "paused", now)
                track["updated_at"] = now
                document["settings"]["engagement_paused"] = True
            elif kind:
                result = track, kind
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, advance))
        return result

    def record_report(
        self,
        ctx: OwnerContext,
        *,
        track_id: str,
        outcome: str,
        reason: str,
        reason_text: str,
        source: str,
        local_date: str,
        request_id: str,
        assignment_id: str | None = None,
    ) -> dict | None:
        now = self.clock.now().isoformat()

        def record(document: dict) -> dict:
            track = _track(document, track_id)
            assignment = open_assignment(document, track_id)
            if assignment_id:
                assignment = next((
                    item for item in document["assignments"]
                    if item["track_id"] == track_id and item["id"] == assignment_id
                ), None)
            if source in {"app", "telegram"} and assignment is None:
                assignment = next((
                    item for item in reversed(document["assignments"])
                    if item["track_id"] == track_id and item["state"] in OPEN_STATES
                    and local_date in item["issued"]
                ), None)
            morning = morning_delivery(document, track_id, local_date) if not assignment else None
            milestone = (morning or {}).get("milestone") or {}
            entry = record_report(
                document, track, outcome=outcome, reason=reason, reason_text=reason_text,
                source=source, local_date=local_date, now=now,
                assignment_id=assignment["id"] if assignment else None,
                milestone_id=milestone.get("id"),
            )
            if entry is not None:
                document["settings"]["last_reply_date"] = local_date
            return {"checkin": entry}

        return self._once(ctx, "report.record", request_id, record)["checkin"]

    def apply_changes(
        self, ctx: OwnerContext, track_id: str, requests: list[dict], request_id: str
    ) -> list[str]:
        now = self.clock.now().isoformat()

        def change(document: dict) -> dict:
            track = _track(document, track_id)
            applied = apply_requests(document, track, requests, now)
            return {"applied": [item["kind"] for item in applied]}

        return self._once(ctx, "changes.apply", request_id, change)["applied"]

    def add_pending_reply(
        self,
        ctx: OwnerContext,
        *,
        delivery_id: str,
        message_id: str,
        text: str,
        sent_at: datetime | None = None,
        requested: bool = False,
    ) -> bool:
        """Keep a verified self-reply until the model reads it. Nothing is guessed from it."""
        received_at = self.clock.now()
        today = received_at.astimezone(self._timezone(ctx.owner_id)).date().isoformat()

        def add(document: dict) -> dict:
            delivery = next(
                (item for item in document["deliveries"] if item["id"] == delivery_id), None
            )
            if (
                not delivery
                or delivery["channel"] != "email"
                or delivery["state"] != "sent"
                or delivery["recipient"] != document["settings"].get("email_address")
                or not (
                    document["settings"]["channels"]["email"]
                    or delivery.get("fresh_note") or requested
                )
            ):
                return {"added": False}
            seen = delivery.setdefault("reply_ids", [])
            if message_id in seen:
                return {"added": False}
            seen.append(message_id)
            if not text.strip():
                return {"added": False}
            document["settings"]["last_reply_date"] = today
            if not any(track["id"] == delivery["track_id"] for track in document["tracks"]):
                _append_email_discussion(document, text, received_at.isoformat(), delivery)
                return {"added": False}
            document["pending_replies"].append({
                "id": message_id,
                "delivery_id": delivery_id,
                "track_id": delivery["track_id"],
                "text": text[:2000],
                "sent_at": (sent_at or received_at).isoformat(),
                "received_at": received_at.isoformat(),
            })
            return {"added": True}

        added = self._once(ctx, "correspondence.pending", message_id, add)["added"]
        # The dashboard reads replies found during its refresh before writing the new note.
        if added and not requested:
            self.queue_reply_reads(ctx)
        return added

    def queue_reply_reads(self, ctx: OwnerContext) -> None:
        """Queue a model read for every unread reply; a new job each hour retries a failed read."""
        if self.jobs is None:
            return
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        hour = self.clock.now().strftime("%Y%m%d%H")
        for item in document["pending_replies"]:
            self.jobs.enqueue(
                ctx, None, "study.reply.read", {"message_id": item["id"]},
                f"study-reply:{item['id']}:{hour}",
            )

    def apply_reply_reading(self, ctx: OwnerContext, message_id: str, reading: dict) -> dict:
        timezone = self._timezone(ctx.owner_id)
        now = self.clock.now()

        def apply(document: dict) -> dict:
            pending = next(
                (item for item in document["pending_replies"] if item["id"] == message_id), None
            )
            if pending is None:
                return {"applied": False}
            document["pending_replies"].remove(pending)
            delivery = next(
                (item for item in document["deliveries"] if item["id"] == pending["delivery_id"]),
                None,
            )
            track = next((t for t in document["tracks"] if t["id"] == pending["track_id"]), None)
            if delivery is None or track is None:
                return {"applied": False}
            _append_email_discussion(document, pending["text"], pending["sent_at"], delivery)
            if track["status"] == "completed":
                return {"applied": False}
            sent_day = (
                min(datetime.fromisoformat(pending["sent_at"]), now).astimezone(timezone).date()
            )
            local_date = (
                delivery["local_date"]
                if delivery["kind"] in {"morning", "evening"}
                else sent_day.isoformat()
            )
            assignment_id, milestone = delivery_work(document, delivery)
            result = apply_reading(
                document, track, reading, source="email", local_date=local_date,
                now=now.isoformat(), assignment_id=assignment_id,
                milestone_id=(milestone or {}).get("id"),
            )
            return {"applied": True, **result}

        return self._once(ctx, "correspondence.read", message_id, apply)

    def expire_pending_replies(self, ctx: OwnerContext) -> None:
        cutoff = (self.clock.now() - timedelta(days=PENDING_REPLY_DAYS)).isoformat()
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        if not any(item["received_at"] < cutoff for item in document["pending_replies"]):
            return
        now = self.clock.now().isoformat()

        def expire(document: dict) -> dict:
            for item in [p for p in document["pending_replies"] if p["received_at"] < cutoff]:
                document["pending_replies"].remove(item)
                delivery = next(
                    (d for d in document["deliveries"] if d["id"] == item["delivery_id"]), None
                )
                if delivery:
                    _append_email_discussion(document, item["text"], now, delivery)
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, expire))

    def queue_teacher(
        self, ctx: OwnerContext, track: dict, local_date: str, occasion: str, slot: str
    ) -> Job | None:
        if self.jobs is None:
            return None
        return self.jobs.enqueue(
            ctx,
            None,
            "study.teacher",
            {
                "track_id": track["id"],
                "track_revision": track["revision"],
                "local_date": local_date,
                "occasion": occasion,
                "slot": slot,
            },
            f"study-teacher:{track['id']}:{track['revision']}:{local_date}:{slot}",
        )

    def save_teacher_letter(
        self,
        ctx: OwnerContext,
        track_id: str,
        data: dict,
        *,
        revision: int,
        slot: str,
        occasion: str,
        local_date: str,
        links: list[dict],
        problems: list[dict],
        request_id: str,
        scheduled: bool = False,
    ) -> bool:
        now = self.clock.now()
        local_now = now.astimezone(self._timezone(ctx.owner_id)) if scheduled else None

        def save(document: dict) -> dict:
            settings = document["settings"]
            if local_now is not None and (
                local_date != local_now.date().isoformat()
                or (occasion in {"morning", "evening"} and occasion != schedule_kind(
                    local_now.time(), settings["morning_time"], settings["evening_time"],
                ))
            ):
                return {"saved": False}
            track = next((t for t in document["tracks"] if t["id"] == track_id), None)
            if track is None:
                return {"saved": False}
            return {
                "saved": save_teacher_result(
                    document, track, data, revision=revision, slot=slot, occasion=occasion,
                    local_date=local_date, links=links, problems=problems, now=now.isoformat(),
                )
            }

        return self._once(ctx, "teacher.save", request_id, save)["saved"]

    @staticmethod
    def _stale_candidates(document: dict, track_id: str) -> None:
        for item in document["milestones"]:
            if item["track_id"] == track_id and item["state"] in {
                "accepted",
                "proposed",
                "needs_review",
            }:
                item["state"] = "stale"
        for source in document["sources"]:
            if source["track_id"] == track_id:
                source["excluded_from_fallback"] = True

    def _once(
        self,
        ctx: OwnerContext,
        operation: str,
        request_id: str,
        action: Callable[[dict], dict],
    ) -> dict:
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        receipt_id = f"{operation}:{request_id}"
        response: dict = {}

        def change(document: dict) -> dict:
            response["result"] = self._apply_once(document, receipt_id, action)
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, change))
        return response["result"]

    @staticmethod
    def _apply_once(document: dict, receipt_id: str, action: Callable[[dict], dict]) -> dict:
        existing = next(
            (item for item in document["receipts"] if item["id"] == receipt_id), None
        )
        if existing is not None:
            return existing["result"]
        result = action(document)
        document["receipts"].append({"id": receipt_id, "result": result})
        document["receipts"] = document["receipts"][-512:]
        return result

    def _timezone(self, owner_id: str) -> ZoneInfo:
        with self.db.read() as conn:
            row = conn.execute("SELECT timezone FROM owners WHERE id = ?", (owner_id,)).fetchone()
        if row is None:
            raise DomainError("not_found", "The signed-in owner was not found.")
        try:
            return ZoneInfo(row["timezone"])
        except ZoneInfoNotFoundError:
            raise DomainError("invalid", "Set a valid timezone in your profile first.") from None

    @staticmethod
    def _vault_call(operation: Callable):
        try:
            return operation()
        except VaultUnavailable as exc:
            raise DomainError("unavailable", str(exc)) from exc
        except VaultNotInitialized as exc:
            raise DomainError("not_initialized", str(exc)) from exc
        except VaultLocked as exc:
            raise DomainError("locked", str(exc)) from exc
        except RecoveryKeyInvalid as exc:
            raise DomainError("invalid_recovery_key", str(exc)) from exc
        except VaultCorrupt as exc:
            raise DomainError("vault_corrupt", str(exc)) from exc
        except StudyVaultError as exc:
            raise DomainError("study_vault", str(exc)) from exc


def _already_delivered_slot(document: dict, record: dict) -> bool:
    return record["kind"] in {"morning", "evening"} and any(
        item["kind"] == record["kind"] and item["local_date"] == record["local_date"]
        and item["id"] != record["id"] and item["state"] in {"sent", "unknown", "dispatching"}
        for item in document["deliveries"]
    )


def _check_requested_work(document: dict, record: dict) -> None:
    """Prevent concurrent or repeated requests from sending the same curated problem set."""
    picks = set(record.get("problem_ids", []))
    if record["kind"] != "on_demand" or not picks:
        return
    assignments = {item["id"]: item for item in document["assignments"]}
    for sent in document["deliveries"]:
        if (
            sent["id"] == record["id"] or sent["track_id"] != record["track_id"]
            or sent["local_date"] != record["local_date"]
            or sent["state"] not in {"sent", "unknown", "dispatching"}
            or (
                record["track_id"] is None
                and sent.get("discussion_id") != record.get("discussion_id")
            )
        ):
            continue
        assigned = assignments.get(sent.get("assignment_id")) or sent.get("milestone") or {}
        previous = set(sent.get("problem_ids", [])) or {
            item.get("id") for item in assigned.get("problems", [])
        }
        if picks <= previous:
            raise DomainError(
                "conflict", "Those problems were already included in a study note today.",
            )



def _current_discussion(document: dict) -> list[dict]:
    discussion_id = document.get("discussion_id")
    return [
        item for item in document.get("discussion", [])
        if item.get("discussion_id") == discussion_id
    ]


def _append_email_discussion(document: dict, text: str, now: str, delivery: dict) -> None:
    track_id = delivery["track_id"]
    document.setdefault("discussion", []).append({
        "role": "user",
        "text": text[:1000],
        "created_at": now,
        "source": "email",
        "reply_to": delivery["id"],
        "assignment_id": delivery.get("assignment_id"),
        "track_id": track_id,
        "discussion_id": (
            document.get("discussion_id") if track_id else delivery.get("discussion_id")
        ),
    })
    document["discussion"] = document["discussion"][-MAX_DISCUSSION_MESSAGES:]


def _discussion_view(document: dict) -> list[dict]:
    messages = _current_discussion(document)
    for message in messages:
        for action in message.get("actions", []):
            if action["kind"] == "add_subscription":
                prefill_subscription_name(action)
    return messages


def _discussion_operation(discussion_id: str | None) -> str:
    return f"discussion.append.{discussion_id}" if discussion_id else "discussion.append"


def _track(document: dict, track_id: str) -> dict:
    track = next((item for item in document["tracks"] if item["id"] == track_id), None)
    if track is None:
        raise DomainError("not_found", "That study track was not found.")
    return track


def _milestone_count(document: dict) -> int:
    return sum(not item.get("generated_for") for item in document["milestones"])


def _required_text(value, label: str, limit: int) -> str:
    if not isinstance(value, str):
        raise DomainError("invalid", f"{label} is required.")
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > limit:
        raise DomainError("invalid", f"{label} must be between 1 and {limit} characters.")
    return cleaned


def _message_text(value, label: str, limit: int) -> str:
    if not isinstance(value, str):
        raise DomainError("invalid", f"{label} is required.")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > limit:
        raise DomainError("invalid", f"{label} must be between 1 and {limit} characters.")
    return cleaned


def _optional_text(value, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainError("invalid", "Text fields must be strings.")
    cleaned = " ".join(value.split())
    if len(cleaned) > limit:
        raise DomainError("invalid", f"Text must be no longer than {limit} characters.")
    return cleaned or None


def _date_value(value, label: str, allow_none: bool = False) -> str | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, str):
        raise DomainError("invalid", f"{label} must be a YYYY-MM-DD date.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise DomainError("invalid", f"{label} must be a YYYY-MM-DD date.") from None
    if parsed.isoformat() != value:
        raise DomainError("invalid", f"{label} must be a YYYY-MM-DD date.")
    return value


def _minutes(value, label: str, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4200:
        raise DomainError("invalid", f"{label} must be from 1 to 4,200.")
    return value


def _optional_url(value) -> str | None:
    if value is None or value == "":
        return None
    return _safe_page_url(value)


def _subscription_values(values: dict, *, partial: bool = False) -> dict:
    validators = {
        "name": lambda value: _required_text(value, "Subscription name", 120),
        "provider": lambda value: _required_text(value, "Provider", 120),
        "subject": lambda value: _required_text(value, "Subject", 160),
        "expires_on": lambda value: _date_value(value, "Expiry date", allow_none=True),
        "notes": lambda value: _optional_text(value, 1000),
        "url": _optional_url,
    }
    cleaned = {}
    for field, validate in validators.items():
        if partial and field not in values:
            continue
        try:
            value = validate(values.get(field))
        except DomainError:
            if not partial:
                raise
            continue
        if value is not None or not partial:
            cleaned[field] = value
    return cleaned


def _safe_page_url(value) -> str:
    if not isinstance(value, str) or len(value) > 4000:
        raise DomainError("invalid", "The page address is invalid.")
    try:
        parts = urlsplit(value)
    except ValueError:
        raise DomainError("invalid", "The page address is invalid.") from None
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
    ):
        raise DomainError(
            "invalid", "Only web addresses without embedded credentials can be saved."
        )
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _clean_settings(values: dict) -> dict:
    cleaned = {}
    if "enabled" in values:
        if not isinstance(values["enabled"], bool):
            raise DomainError("invalid", "Study-coach enabled must be on or off.")
        cleaned["enabled"] = values["enabled"]
    for key in ("morning_time", "evening_time"):
        if key in values:
            value = values[key]
            try:
                parsed = datetime.strptime(value, "%H:%M")
            except (TypeError, ValueError):
                label = key.replace("_", " ").capitalize()
                raise DomainError("invalid", f"{label} must be HH:MM.") from None
            if parsed.strftime("%H:%M") != value:
                raise DomainError("invalid", f"{key.replace('_', ' ').capitalize()} must be HH:MM.")
            cleaned[key] = value
    if "channels" in values:
        channels = values["channels"]
        if not isinstance(channels, dict) or set(channels) - {"telegram", "email"}:
            raise DomainError("invalid", "Only Telegram and email can be study-coach channels.")
        if any(not isinstance(enabled, bool) for enabled in channels.values()):
            raise DomainError("invalid", "Channel settings must be on or off.")
        cleaned["channels"] = {**{"telegram": False, "email": False}, **channels}
    if "availability" in values:
        availability = values["availability"]
        if not isinstance(availability, dict) or set(availability) - set(WEEKDAYS):
            raise DomainError("invalid", "Availability must use weekday names.")
        cleaned["availability"] = {
            day: _available_minutes(availability.get(day, 0), day) for day in WEEKDAYS
        }
    if "recovery" in values:
        recovery = values["recovery"]
        if not isinstance(recovery, dict) or set(recovery) - {"enabled", "allowed", "excluded"}:
            raise DomainError("invalid", "Recovery preferences contain unsupported fields.")
        enabled = recovery.get("enabled", False)
        if not isinstance(enabled, bool):
            raise DomainError("invalid", "Recovery suggestions must be on or off.")
        cleaned["recovery"] = {
            "enabled": enabled,
            "allowed": _string_list(recovery.get("allowed", []), 10, 100),
            "excluded": _string_list(recovery.get("excluded", []), 20, 100),
        }
    return cleaned


def _available_minutes(value, day: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 720:
        raise DomainError("invalid", f"Availability for {day} must be from 0 to 720 minutes.")
    return value


def _string_list(value, count_limit: int, length_limit: int) -> list[str]:
    if not isinstance(value, list) or len(value) > count_limit:
        raise DomainError("invalid", "Preference lists contain too many items.")
    return [_required_text(item, "Preference", length_limit) for item in value]


def _direction_preferences(values: dict) -> dict:
    cleaned = {}
    for key, choices in (
        ("pace", ("sustainable", "balanced", "intensive")),
        ("tone", ("warm", "direct")),
    ):
        if key in values:
            if values[key] not in choices:
                raise DomainError("invalid", f"Choose a supported {key}.")
            cleaned[key] = values[key]
    if "study_preferences" in values:
        cleaned["study_preferences"] = _optional_text(values["study_preferences"], 1000)
    return cleaned


def _captured_text(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DomainError("invalid", "There is no captured text to save.")
    if len(value.encode("utf-8")) > 2_100_000:
        raise DomainError("too_large", "Captured text is limited to 2 MiB.")
    return value


def _contains_quote(text: str, quote: str) -> bool:
    normalized_text = " ".join(text.split())
    normalized_quote = " ".join(quote.split())
    return bool(normalized_quote) and normalized_quote in normalized_text
