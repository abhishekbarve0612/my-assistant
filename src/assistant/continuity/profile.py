"""The About me profile and the proposals that change it.

The owner edits the profile directly with the expected revision. Anything the assistant
infers is stored as a ProfileProposal and changes nothing until the owner accepts it,
possibly after correcting the value. Directness and language are the owner's delivery
settings: the profile reads them from, and writes them through, the settings service, so
there is one source of truth.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic import Field as PydanticField

from assistant.continuity import refs
from assistant.continuity.scope import clean_text, not_found
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.workspaces.service import Directness, Language, SettingsService

INITIAL_REVISION = "initial"
STYLE_FIELDS = ("directness", "language")

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
Anchor = Literal["wake", "morning", "lunch", "evening", "night", "sleep"]
Clock24 = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Item = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class WorkSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: Clock24
    end: Clock24

    @model_validator(mode="after")
    def _ordered(self) -> WorkSpan:
        if self.start >= self.end:
            raise ValueError("work hours must end after they start")
        return self


FIELD_TYPES: dict[str, TypeAdapter] = {
    "work_hours": TypeAdapter(dict[Weekday, WorkSpan | None]),
    "work_location": TypeAdapter(dict[Weekday, Short | None]),
    # "HH:MM", "HH:MM-HH:MM", or short text such as "after the gym".
    "routine": TypeAdapter(dict[Anchor, Short]),
    "weekly_availability": TypeAdapter(dict[Weekday, Annotated[int, PydanticField(ge=0, le=960)]]),
    "goals": TypeAdapter(Annotated[list[Item], PydanticField(max_length=20)]),
    "directness": TypeAdapter(Directness),
    "language": TypeAdapter(Language),
    "motivators": TypeAdapter(Annotated[list[Item], PydanticField(max_length=20)]),
    "avoid_topics": TypeAdapter(Annotated[list[Item], PydanticField(max_length=20)]),
}
LIST_FIELDS = {"goals", "motivators", "avoid_topics"}
DICT_FIELDS = {"work_hours", "work_location", "routine", "weekly_availability"}
EMPTY = {
    "work_hours": {},
    "work_location": {},
    "routine": {},
    "weekly_availability": {},
    "goals": [],
    "motivators": [],
    "avoid_topics": [],
}


@dataclass(frozen=True)
class Profile:
    work_hours: dict = field(default_factory=dict)
    work_location: dict = field(default_factory=dict)
    routine: dict = field(default_factory=dict)
    weekly_availability: dict = field(default_factory=dict)
    goals: list[str] = field(default_factory=list)
    directness: str = "direct"
    language: str = "english"
    motivators: list[str] = field(default_factory=list)
    avoid_topics: list[str] = field(default_factory=list)
    revision: str = INITIAL_REVISION


@dataclass(frozen=True)
class ProfileProposal:
    field: str
    value: object
    reason: str
    origin_message_id: str | None


def validate_field(name: str, value: object) -> object:
    adapter = FIELD_TYPES.get(name)
    if adapter is None:
        raise DomainError("invalid", f"About me has no field called {name}.")
    try:
        return adapter.dump_python(adapter.validate_python(value), mode="json")
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in (name, *first["loc"]))
        raise DomainError("invalid", f"{where}: {first['msg']}") from exc


def _proposal(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "field": row["field"],
        "value": json.loads(row["value_json"]),
        "reason": row["reason"],
        "origin_message_id": row["origin_message_id"],
        "refs": json.loads(row["refs_json"]),
        "created_at": row["created_at"],
    }


class ProfileService:
    def __init__(self, db: Database, clock: Clock, settings: SettingsService | None = None) -> None:
        self.db = db
        self.clock = clock
        self.settings = settings or SettingsService(db, clock)

    def get(self, ctx: OwnerContext) -> Profile:
        data = self.view(ctx)["profile"]
        data.pop("onboarded_at")
        return Profile(**data)

    def minutes_for(self, ctx: OwnerContext, weekday: int) -> int | None:
        """Declared study minutes for a weekday (Monday is 0), or None if not set."""
        day = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[weekday]
        return self.get(ctx).weekly_availability.get(day)

    def view(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            return {"profile": self._profile(conn, ctx), "proposals": self._open(conn, ctx)}

    def update(
        self,
        ctx: OwnerContext,
        changes: dict,
        expected_revision: str,
        request_id: str,
        *,
        complete_onboarding: bool = False,
    ) -> dict:
        cleaned = {name: validate_field(name, value) for name, value in changes.items()}
        payload = {
            "changes": cleaned,
            "expected_revision": expected_revision,
            "complete_onboarding": complete_onboarding,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            return self._write(conn, ctx, cleaned, expected_revision, complete_onboarding)

        with self.db.write() as conn:
            profile = apply_once(
                conn, ctx, request_id, "profile.update", payload, mutation, self.clock
            )
        return self._finish(ctx, profile, cleaned, request_id)

    def propose(
        self,
        ctx: OwnerContext,
        proposal: ProfileProposal,
        request_id: str,
        supporting_refs: list[dict] | None = None,
    ) -> dict:
        value = self._proposed_value(proposal.field, proposal.value)
        reason = clean_text(proposal.reason, "The reason", 500)
        supporting = refs.clean(supporting_refs or [])
        payload = {
            "field": proposal.field,
            "value": value,
            "reason": reason,
            "origin_message_id": proposal.origin_message_id,
            "refs": supporting,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            proposal_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO profile_proposals (id, owner_id, field, value_json, reason,"
                " origin_message_id, refs_json, state, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'proposed', ?)",
                (
                    proposal_id,
                    ctx.owner_id,
                    proposal.field,
                    json.dumps(value),
                    reason,
                    proposal.origin_message_id,
                    json.dumps(supporting),
                    stamp(self.clock.now()),
                ),
            )
            return _proposal(self._proposal_row(conn, ctx, proposal_id))

        with self.db.write() as conn:
            return apply_once(
                conn, ctx, request_id, "profile.propose", payload, mutation, self.clock
            )

    def accept(
        self,
        ctx: OwnerContext,
        proposal_id: str,
        expected_revision: str,
        request_id: str,
        *,
        value: object = None,
    ) -> dict:
        """Apply a proposal, or the owner's corrected value for it, to the profile."""
        corrected = value
        state: dict = {}

        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._proposal_row(conn, ctx, proposal_id)
            if row["state"] != "proposed":
                raise DomainError("conflict", f"This proposal was already {row['state']}.")
            name = row["field"]
            chosen = json.loads(row["value_json"]) if corrected is None else corrected
            chosen = self._proposed_value(name, chosen)
            current = self._profile(conn, ctx)[name]
            if name in LIST_FIELDS and isinstance(chosen, list) and isinstance(current, list):
                chosen = current + [item for item in chosen if item not in current]
            elif name in DICT_FIELDS:
                chosen = {**current, **chosen}
            state["changes"] = {name: chosen}
            conn.execute(
                "UPDATE profile_proposals SET state = 'accepted', decided_at = ?,"
                " value_json = ? WHERE id = ?",
                (stamp(self.clock.now()), json.dumps(chosen), proposal_id),
            )
            return self._write(conn, ctx, {name: chosen}, expected_revision, False)

        payload = {"id": proposal_id, "expected_revision": expected_revision, "value": value}
        with self.db.write() as conn:
            profile = apply_once(
                conn, ctx, request_id, "profile.accept", payload, mutation, self.clock
            )
        return self._finish(ctx, profile, state.get("changes", {}), request_id)

    def dismiss(self, ctx: OwnerContext, proposal_id: str, request_id: str) -> dict:
        def mutation(conn: sqlite3.Connection) -> dict:
            row = self._proposal_row(conn, ctx, proposal_id)
            if row["state"] == "proposed":
                conn.execute(
                    "UPDATE profile_proposals SET state = 'dismissed', decided_at = ? WHERE id = ?",
                    (stamp(self.clock.now()), proposal_id),
                )
            elif row["state"] != "dismissed":
                raise DomainError("conflict", f"This proposal was already {row['state']}.")
            return {}

        with self.db.write() as conn:
            apply_once(
                conn, ctx, request_id, "profile.dismiss", {"id": proposal_id}, mutation, self.clock
            )
        return self.view(ctx)

    def _proposed_value(self, name: str, value: object) -> object:
        if name in LIST_FIELDS and isinstance(value, str):
            value = [value]
        return validate_field(name, value)

    def _write(
        self,
        conn: sqlite3.Connection,
        ctx: OwnerContext,
        changes: dict,
        expected_revision: str,
        complete_onboarding: bool,
    ) -> dict:
        current = self._profile(conn, ctx)
        if current["revision"] != expected_revision:
            raise DomainError(
                "stale_revision",
                "About me changed since you opened it.",
                details={"current_revision": current["revision"]},
            )
        now = stamp(self.clock.now())
        merged = {**current, **changes, "revision": uuid.uuid4().hex}
        if complete_onboarding and merged["onboarded_at"] is None:
            merged["onboarded_at"] = now
        data = {name: merged[name] for name in EMPTY}
        conn.execute(
            "INSERT INTO profiles (owner_id, data_json, revision, onboarded_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT(owner_id) DO UPDATE SET"
            " data_json = excluded.data_json, revision = excluded.revision,"
            " onboarded_at = excluded.onboarded_at, updated_at = excluded.updated_at",
            (ctx.owner_id, json.dumps(data), merged["revision"], merged["onboarded_at"], now),
        )
        return merged

    def _finish(self, ctx: OwnerContext, profile: dict, changes: dict, request_id: str) -> dict:
        style = {name: changes[name] for name in STYLE_FIELDS if name in changes}
        if style:
            # Replays reuse the same derived request ID, so this is safe to repeat.
            self.settings.update(ctx, style, f"{request_id}:settings")
        with self.db.read() as conn:
            return {"profile": dict(profile), "proposals": self._open(conn, ctx)}

    def _profile(self, conn: sqlite3.Connection, ctx: OwnerContext) -> dict:
        row = conn.execute(
            "SELECT data_json, revision, onboarded_at FROM profiles WHERE owner_id = ?",
            (ctx.owner_id,),
        ).fetchone()
        data = {**EMPTY, **(json.loads(row["data_json"]) if row else {})}
        style = self.settings._get(conn, ctx)  # same transaction, so one consistent read
        return {
            **{name: data[name] for name in EMPTY},
            **{name: style[name] for name in STYLE_FIELDS},
            "revision": row["revision"] if row else INITIAL_REVISION,
            "onboarded_at": row["onboarded_at"] if row else None,
        }

    @staticmethod
    def _open(conn: sqlite3.Connection, ctx: OwnerContext) -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM profile_proposals WHERE owner_id = ? AND state = 'proposed'"
            " ORDER BY created_at, rowid",
            (ctx.owner_id,),
        ).fetchall()
        return [_proposal(row) for row in rows]

    @staticmethod
    def _proposal_row(conn: sqlite3.Connection, ctx: OwnerContext, proposal_id: str):
        row = conn.execute(
            "SELECT * FROM profile_proposals WHERE id = ? AND owner_id = ?",
            (proposal_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise not_found("proposal")
        return row


def profile_json(profile: Profile) -> dict:
    return asdict(profile)
