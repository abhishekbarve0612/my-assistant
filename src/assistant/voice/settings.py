"""The owner's voice preferences (migrations 901 and 1110)."""

from __future__ import annotations

from assistant.core.clock import Clock, stamp
from assistant.core.contracts import OwnerContext
from assistant.core.db import Database

DEFAULTS = {
    "enabled": False,
    "voice": None,
    "speed": 1.0,
    "auto_read": False,
    "language": None,
    # Live voice mode: the pause that ends the owner's turn, the quiet that turns live mode
    # off (longer in interviews, where thinking out loud has gaps), and whether speaking over
    # a reply interrupts it.
    "live_pause_ms": 1400,
    "live_idle_seconds": 35,
    "live_interview_idle_seconds": 90,
    "live_interrupt": True,
    "live_mode": "rich",
}
COLUMNS = tuple(DEFAULTS)
FLAGS = {"enabled", "auto_read", "live_interrupt"}


class VoiceSettings:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def get(self, ctx: OwnerContext) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                f"SELECT {', '.join(COLUMNS)} FROM voice_settings WHERE owner_id = ?",
                (ctx.owner_id,),
            ).fetchone()
        if row is None:
            return dict(DEFAULTS)
        return {name: bool(row[name]) if name in FLAGS else row[name] for name in COLUMNS}

    def update(self, ctx: OwnerContext, changes: dict) -> dict:
        merged = {**self.get(ctx), **changes}
        values = [int(merged[n]) if n in FLAGS else merged[n] for n in COLUMNS]
        updates = ", ".join(f"{n} = excluded.{n}" for n in COLUMNS)
        with self.db.write() as conn:
            conn.execute(
                f"INSERT INTO voice_settings (owner_id, {', '.join(COLUMNS)}, updated_at)"
                f" VALUES (?, {', '.join('?' for _ in COLUMNS)}, ?)"
                f" ON CONFLICT(owner_id) DO UPDATE SET {updates}, updated_at = excluded.updated_at",
                (ctx.owner_id, *values, stamp(self.clock.now())),
            )
        return merged
