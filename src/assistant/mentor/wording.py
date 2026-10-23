"""Model wording for the day's practice suggestions.

The deterministic rules in MentorService choose what to suggest and how long it may take;
the suggestion policy (Task 13) only words it, in the owner's style. Only paid models are
asked, and each suggestion is asked once: the row is claimed before the call, and any
failure (budget, provider, rejected output) leaves the deterministic wording in place. The
policy's minutes can only shrink a suggestion, never grow it.
"""

from __future__ import annotations

import json

from assistant.agent.contracts import ModelMessage, ModelPort, is_live, model_for
from assistant.agent.policies import policy
from assistant.agent.structured import run_policy
from assistant.core.clock import Clock
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.mentor.models import Suggestion
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService


class SuggestionWording:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        models: dict[str, ModelPort],
        sessions: StudySessions | None = None,
        budgets: BudgetService | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        self.models = models
        self.sessions = sessions or StudySessions(db, clock)
        self.budgets = budgets or BudgetService(db, clock)

    async def reword(self, ctx: OwnerContext, suggestions: list[Suggestion]) -> list[Suggestion]:
        """The suggestions, with any not yet worded asked of the model once."""
        pol = policy("suggestion", SettingsService(self.db, self.clock).get(ctx))
        model = model_for(self.models, pol.tier, pol.name)
        if not is_live(model):
            return suggestions
        out = []
        for item in suggestions:
            practice = self._claim(ctx, item)
            if practice is not None:
                item = await self._word(ctx, pol, model, item, practice)
            out.append(item)
        return out

    def _claim(self, ctx: OwnerContext, item: Suggestion) -> dict | None:
        if item.kind != "practice" or item.state != "suggested" or item.practice_id is None:
            return None
        with self.db.write() as conn:
            claimed = conn.execute(
                "UPDATE mentor_suggestions SET worded = 1 WHERE id = ? AND owner_id = ?"
                " AND state = 'suggested' AND worded = 0",
                (item.id, ctx.owner_id),
            ).rowcount
            if not claimed:
                return None
            row = conn.execute(
                "SELECT title, minutes, smaller_version, smaller_minutes FROM personal_practices"
                " WHERE id = ? AND owner_id = ?",
                (item.practice_id, ctx.owner_id),
            ).fetchone()
        return dict(row) if row else None

    async def _word(
        self, ctx: OwnerContext, pol, model: ModelPort, item: Suggestion, practice: dict
    ) -> Suggestion:
        adapted = "tired" if item.text != practice["title"] else "none"
        brief = {
            "practice": practice["title"],
            "suggest": item.text,
            "minutes": item.minutes,
            "smaller_version": item.smaller_version,
            "adapted_for": adapted,
        }
        request = pol.request(
            [ModelMessage.text("user", json.dumps(brief, sort_keys=True))],
            attribution={"kind": "mentor_suggestion", "id": item.id},
        )
        try:
            result = await run_policy(
                ctx,
                pol,
                request,
                model,
                budgets=self.budgets,
                study_session_id=self.sessions.current(ctx),
                request_id=f"suggestion:{item.id}",
                inputs={"minutes": item.minutes},
            )
        except DomainError:
            return item
        data = result.data
        with self.db.write() as conn:
            changed = conn.execute(
                "UPDATE mentor_suggestions SET text = ?, minutes = ?, smaller_version = ?"
                " WHERE id = ? AND owner_id = ? AND state = 'suggested'",
                (data["text"], data["minutes"], data["smaller_version"], item.id, ctx.owner_id),
            ).rowcount
        if not changed:
            return item
        return Suggestion(
            **{
                **item.to_json(),
                "text": data["text"],
                "minutes": data["minutes"],
                "smaller_version": data["smaller_version"],
            }
        )
