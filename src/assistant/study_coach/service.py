"""Owner-scoped study tracks and plans stored only inside the encrypted vault."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from datetime import date, datetime
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.jobs.service import Job, JobService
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
CHECKIN_STATES = {"completed", "partial", "too_much", "blocked", "not_today"}
ADJUSTMENTS = {"shrink", "defer", "replace", "pause", "drop"}
MAX_SOURCES = 20
MAX_MILESTONES = 250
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
                item for item in document["sources"]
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

    def discussion(self, ctx: OwnerContext) -> list[dict]:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        return document.get("discussion", [])[-40:]

    def discussion_result(self, ctx: OwnerContext, request_id: str) -> dict | None:
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise DomainError("invalid", "A request ID is required.")
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        receipt_id = f"discussion.append:{request_id}"
        receipt = next(
            (item for item in document["receipts"] if item["id"] == receipt_id), None
        )
        return receipt["result"] if receipt else None

    def save_discussion(
        self,
        ctx: OwnerContext,
        *,
        user_text: str,
        assistant_text: str,
        wording: str,
        request_id: str,
    ) -> dict:
        question = _message_text(user_text, "Message", 4000)
        answer = _message_text(assistant_text, "Reply", 4000)
        if wording not in {"model", "template"}:
            raise DomainError("invalid", "The study-coach reply mode is invalid.")

        def append(document: dict) -> dict:
            now = self.clock.now().isoformat()
            document.setdefault("discussion", []).extend(
                [
                    {"role": "user", "text": question, "created_at": now},
                    {
                        "role": "assistant",
                        "text": answer,
                        "wording": wording,
                        "created_at": now,
                    },
                ]
            )
            document["discussion"] = document["discussion"][-MAX_DISCUSSION_MESSAGES:]
            return {"reply": answer, "wording": wording}

        return self._once(ctx, "discussion.append", request_id, append)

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
        return document.get("deliveries", [])[-30:]

    def claim_delivery(
        self, ctx: OwnerContext, record: dict, stale_before: str
    ) -> dict | None:
        claimed: dict | None = None

        def claim(document: dict) -> dict:
            nonlocal claimed
            deliveries = document.setdefault("deliveries", [])
            existing = next(
                (item for item in deliveries if item["key"] == record["key"]), None
            )
            if existing is not None:
                if existing["state"] == "dispatching" and existing["updated_at"] < stale_before:
                    existing.update(
                        state="unknown",
                        error="The worker stopped before confirming delivery; it was not retried.",
                        updated_at=self.clock.now().isoformat(),
                    )
                return document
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
            delivery.update(
                state=state,
                error=_optional_text(error, 500),
                provider_ref=_optional_text(provider_ref, 200),
                updated_at=self.clock.now().isoformat(),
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

    def create_subscription(
        self, ctx: OwnerContext, values: dict, request_id: str
    ) -> dict:
        name = _required_text(values.get("name"), "Subscription name", 120)
        provider = _required_text(values.get("provider"), "Provider", 120)
        subject = _required_text(values.get("subject"), "Subject", 160)
        expires_on = _date_value(values.get("expires_on"), "Expiry date", allow_none=True)
        notes = _optional_text(values.get("notes"), 1000)
        url = _optional_url(values.get("url"))
        record_id = uuid.uuid4().hex

        def create(document: dict) -> dict:
            if len(document["subscriptions"]) >= 100:
                raise DomainError("limit", "A study vault can hold up to 100 subscriptions.")
            record = {
                "id": record_id,
                "name": name,
                "provider": provider,
                "subject": subject,
                "expires_on": expires_on,
                "url": url,
                "notes": notes,
                "created_at": self.clock.now().isoformat(),
            }
            document["subscriptions"].append(record)
            return record

        return self._once(ctx, "subscription.create", request_id, create)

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

    def create_track(self, ctx: OwnerContext, values: dict, request_id: str) -> dict:
        title = _required_text(values.get("title"), "Track title", 160)
        goal = _required_text(values.get("goal"), "Study goal", 1000)
        target_date = _date_value(values.get("target_date"), "Target date")
        weekly_minutes = _minutes(values.get("weekly_minutes"), "Weekly minutes", allow_none=True)
        subscription_ids = values.get("subscription_ids", [])
        if not isinstance(subscription_ids, list) or len(subscription_ids) > 20:
            raise DomainError("invalid", "Choose up to 20 subscriptions for this track.")
        record_id = uuid.uuid4().hex

        def create(document: dict) -> dict:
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
                "subscription_ids": list(dict.fromkeys(subscription_ids)),
                "status": "active",
                "revision": 1,
                "created_at": now,
                "updated_at": now,
            }
            document["tracks"].append(record)
            return record

        return self._once(ctx, "track.create", request_id, create)

    def update_track(
        self, ctx: OwnerContext, track_id: str, values: dict, request_id: str
    ) -> dict:
        allowed = {"title", "goal", "target_date", "weekly_minutes", "subscription_ids", "status"}
        if not values or set(values) - allowed:
            raise DomainError("invalid", "No valid study-track changes were supplied.")
        cleaned = {}
        if "title" in values:
            cleaned["title"] = _required_text(values["title"], "Track title", 160)
        if "goal" in values:
            cleaned["goal"] = _required_text(values["goal"], "Study goal", 1000)
        if "target_date" in values:
            cleaned["target_date"] = _date_value(values["target_date"], "Target date")
        if "weekly_minutes" in values:
            cleaned["weekly_minutes"] = _minutes(
                values["weekly_minutes"], "Weekly minutes", allow_none=True
            )
        if "status" in values:
            if values["status"] not in {"active", "paused", "completed"}:
                raise DomainError("invalid", "Track status must be active, paused, or completed.")
            cleaned["status"] = values["status"]

        def update(document: dict) -> dict:
            track = _track(document, track_id)
            if "subscription_ids" in values:
                ids = values["subscription_ids"]
                known = {item["id"] for item in document["subscriptions"]}
                if not isinstance(ids, list) or len(ids) > 20 or any(
                    not isinstance(item, str) or item not in known for item in ids
                ):
                    raise DomainError("invalid", "A selected subscription does not exist.")
                cleaned["subscription_ids"] = list(dict.fromkeys(ids))
            track.update(cleaned)
            track["revision"] += 1
            track["updated_at"] = self.clock.now().isoformat()
            return track

        return self._once(ctx, "track.update", request_id, update)

    def delete_track(self, ctx: OwnerContext, track_id: str, request_id: str) -> dict:
        def delete(document: dict) -> dict:
            _track(document, track_id)
            document["tracks"] = [
                item for item in document["tracks"] if item["id"] != track_id
            ]
            removed_sources = {
                item["id"] for item in document["sources"] if item["track_id"] == track_id
            }
            document["sources"] = [
                item for item in document["sources"] if item["id"] not in removed_sources
            ]
            document["milestones"] = [
                item
                for item in document["milestones"]
                if item["track_id"] != track_id and item.get("source_id") not in removed_sources
            ]
            document["checkins"] = [
                item for item in document["checkins"] if item["track_id"] != track_id
            ]
            document["deliveries"] = [
                item for item in document["deliveries"]
                if item.get("track_id") != track_id or item["state"] == "dispatching"
            ]
            removed_ids = {track_id, *removed_sources}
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

    def delete_source(
        self, ctx: OwnerContext, track_id: str, source_id: str, request_id: str
    ) -> dict:
        def delete(document: dict) -> dict:
            _track(document, track_id)
            source = next(
                (
                    item for item in document["sources"]
                    if item["id"] == source_id and item["track_id"] == track_id
                ),
                None,
            )
            if source is None:
                raise DomainError("not_found", "That captured study page was not found.")
            document["sources"] = [
                item for item in document["sources"] if item["id"] != source_id
            ]
            for milestone in document["milestones"]:
                if milestone.get("source_id") == source_id:
                    milestone.update(state="stale", source_id=None, quote=None)
                    milestone["updated_at"] = self.clock.now().isoformat()
            return {"deleted": source_id}

        return self._once(ctx, "source.delete", request_id, delete)

    def delete_subscription(
        self, ctx: OwnerContext, subscription_id: str, request_id: str
    ) -> dict:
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
            if len(document["milestones"]) >= MAX_MILESTONES:
                raise DomainError("limit", "A study vault can hold up to 250 milestones.")
            source = None
            if source_id is not None:
                source = next(
                    (
                        item for item in document["sources"]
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
                    item for item in document["sources"]
                    if item["id"] == source_id and item["track_id"] == track_id
                ),
                None,
            )
            if source is None or source["state"] != "captured":
                raise DomainError("not_found", "That captured study page was not found.")
            if len(document["milestones"]) + len(values) > MAX_MILESTONES:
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
            "enabled", "morning_time", "evening_time", "channels",
            "availability", "recovery",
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

    def today(self, ctx: OwnerContext, at: datetime | None = None) -> dict:
        document = self._vault_call(lambda: self.vault.read(ctx.owner_id))
        now = at or self.clock.now()
        local_now = now.astimezone(self._timezone(ctx.owner_id))
        today = local_now.date().isoformat()
        weekday = WEEKDAYS[local_now.weekday()]
        minutes_available = document["settings"]["availability"].get(weekday, 0)
        tracks = [track for track in document["tracks"] if track["status"] == "active"]
        milestones = [
            milestone
            for milestone in document["milestones"]
            if milestone["state"] == "accepted"
            and any(track["id"] == milestone["track_id"] for track in tracks)
        ]
        if not tracks:
            return {
                "local_date": today,
                "track": None,
                "milestone": None,
                "available_minutes": minutes_available,
                "checkin": _latest_checkin(document, today),
            }
        if not minutes_available:
            track = tracks[0]
            return {
                "local_date": today,
                "track": {key: track[key] for key in ("id", "title", "goal", "target_date")},
                "milestone": None,
                "available_minutes": 0,
                "reason": "No study time is scheduled for today.",
                "checkin": _latest_checkin(document, today),
            }
        if not milestones:
            track = min(tracks, key=lambda item: (item["target_date"], item["created_at"]))
            awaiting_review = any(
                item["track_id"] == track["id"] and item["state"] == "needs_review"
                for item in document["milestones"]
            )
            return {
                "local_date": today,
                "track": {key: track[key] for key in ("id", "title", "goal", "target_date")},
                "milestone": None,
                "available_minutes": minutes_available,
                "reason": (
                    "A previous study step is waiting for your decision; no work is carried "
                    "forward."
                    if awaiting_review
                    else "There is no owner-approved milestone in this track yet."
                ),
                "checkin": _latest_checkin(document, today),
            }
        tracks_by_id = {track["id"]: track for track in tracks}
        milestones.sort(
            key=lambda item: (
                item["target_date"] or "9999-12-31",
                tracks_by_id[item["track_id"]]["target_date"] or "9999-12-31",
                item["created_at"],
            )
        )
        milestone = milestones[0]
        track = tracks_by_id[milestone["track_id"]]
        available_days = sum(
            1 for value in document["settings"]["availability"].values() if value > 0
        )
        daily_target = (
            max(1, round(track["weekly_minutes"] / max(1, available_days)))
            if track["weekly_minutes"] is not None
            else minutes_available
        )
        minutes = min(minutes_available, daily_target, milestone["minutes"])
        if milestone["minutes"] > minutes and not milestone["smaller_version"]:
            smaller = f"Spend {max(5, minutes)} minutes on the first part."
        else:
            smaller = milestone["smaller_version"]
        return {
            "local_date": today,
            "track": {key: track[key] for key in ("id", "title", "goal", "target_date")},
            "milestone": {
                key: milestone[key]
                for key in (
                    "id", "title", "finish_condition", "smaller_version",
                    "minutes", "target_date", "source_id", "state",
                )
            }
            | {"suggested_minutes": minutes, "suggested_smaller_version": smaller},
            "available_minutes": minutes_available,
            "checkin": _latest_checkin(document, today),
        }

    def checkin(self, ctx: OwnerContext, values: dict, request_id: str) -> dict:
        local_date = _date_value(values.get("local_date"), "Check-in date")
        state = values.get("state")
        if state not in CHECKIN_STATES:
            raise DomainError(
                "invalid", "Choose completed, partial, too much, blocked, or not today."
            )
        note = _optional_text(values.get("note"), 1000)
        adjustment = values.get("adjustment")
        if adjustment is not None and adjustment not in ADJUSTMENTS:
            raise DomainError("invalid", "Choose a supported plan adjustment.")
        track_id = values.get("track_id")
        milestone_id = values.get("milestone_id")

        def record(document: dict) -> dict:
            track = _track(document, track_id)
            if milestone_id is not None:
                milestone = next(
                    (
                        item for item in document["milestones"]
                        if item["id"] == milestone_id
                        and item["track_id"] == track_id
                        and item["state"] == "accepted"
                    ),
                    None,
                )
                if milestone is None:
                    raise DomainError("not_found", "The planned milestone was not found.")
                if state == "completed":
                    milestone["state"] = "reported_complete"
                    milestone["updated_at"] = self.clock.now().isoformat()
                elif adjustment == "drop":
                    milestone["state"] = "dismissed"
                    milestone["updated_at"] = self.clock.now().isoformat()
                elif adjustment in {"shrink", "defer", "replace"} or state in {
                    "too_much", "blocked", "not_today",
                }:
                    milestone["state"] = "needs_review"
                    milestone["updated_at"] = self.clock.now().isoformat()
            if adjustment == "pause":
                track["status"] = "paused"
                track["revision"] += 1
                track["updated_at"] = self.clock.now().isoformat()
            entry = {
                "id": uuid.uuid4().hex,
                "local_date": local_date,
                "track_id": track["id"],
                "milestone_id": milestone_id,
                "state": state,
                "note": note,
                "adjustment": adjustment,
                "created_at": self.clock.now().isoformat(),
            }
            document["checkins"].append(entry)
            return entry

        return self._once(ctx, "checkin.create", request_id, record)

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
            existing = next(
                (item for item in document["receipts"] if item["id"] == receipt_id), None
            )
            if existing is not None:
                response["result"] = existing["result"]
                return document
            result = action(document)
            document["receipts"].append({"id": receipt_id, "result": result})
            document["receipts"] = document["receipts"][-512:]
            response["result"] = result
            return document

        self._vault_call(lambda: self.vault.update(ctx.owner_id, change))
        return response["result"]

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


def _track(document: dict, track_id: str) -> dict:
    track = next((item for item in document["tracks"] if item["id"] == track_id), None)
    if track is None:
        raise DomainError("not_found", "That study track was not found.")
    return track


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


def _latest_checkin(document: dict, local_date: str) -> dict | None:
    checkins = [item for item in document["checkins"] if item["local_date"] == local_date]
    return checkins[-1] if checkins else None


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
