"""The owner's voice preferences (migration 901)."""

from __future__ import annotations

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database

DEFAULTS = {"enabled": False, "voice": None, "speed": 1.0, "auto_read": False, "language": None}


class VoiceSettings:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def get(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT enabled, voice, speed, auto_read, language FROM voice_settings"
                " WHERE owner_id = ?",
                (ctx.owner_id,),
            ).fetchone()
        if row is None:
            return dict(DEFAULTS)
        return {
            "enabled": bool(row["enabled"]),
            "voice": row["voice"],
            "speed": row["speed"],
            "auto_read": bool(row["auto_read"]),
            "language": row["language"],
        }

    def update(self, ctx: OwnerContext, changes: dict) -> dict:
        merged = {**self.get(ctx), **changes}
        with self.db.write() as conn:
            conn.execute(
                "INSERT INTO voice_settings (owner_id, enabled, voice, speed, auto_read,"
                " language, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(owner_id) DO UPDATE SET enabled = excluded.enabled,"
                " voice = excluded.voice, speed = excluded.speed,"
                " auto_read = excluded.auto_read, language = excluded.language,"
                " updated_at = excluded.updated_at",
                (
                    ctx.owner_id, int(merged["enabled"]), merged["voice"], merged["speed"],
                    int(merged["auto_read"]), merged["language"], stamp(self.clock.now()),
                ),
            )  # fmt: skip
        return merged
