"""Learning records shared with other modules (plan: cross-task contracts)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

EvidenceType = Literal["self_report", "artifact_submitted", "rubric_reviewed", "execution_checked"]


@dataclass(frozen=True)
class AttemptInput:
    action_id: str | None
    prompt: str
    answer: str
    hints_used: int = 0
    source_refs: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class AttemptResult:
    id: str
    evidence_type: str
    feedback: str | None
    repair_action_id: str | None

    def to_json(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class RecallItem:
    id: str
    question: str
    answer_hint: str
    origin: dict
    interval_days: int
    due_on: str | None
    state: str
    workspace_id: str = ""
    pinned: bool = False
    retired: bool = False
    # Why it is due, from its history (V3 adaptive recall).
    why: str = ""

    def to_json(self) -> dict:
        return asdict(self)
