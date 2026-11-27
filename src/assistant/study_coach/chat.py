"""A study-only conversation whose history and context stay inside the encrypted vault."""

from __future__ import annotations

import json

from assistant.agent.contracts import ModelMessage, is_live, model_for
from assistant.agent.policies import policy
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError, OwnerContext
from assistant.study_coach.service import StudyCoachService
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService


class StudyCoachChat:
    def __init__(self, service: StudyCoachService, models, budgets: BudgetService) -> None:
        self.service = service
        self.models = models
        self.budgets = budgets

    async def respond(self, ctx: OwnerContext, text: str, request_id: str) -> dict:
        saved = self.service.discussion_result(ctx, request_id)
        if saved is not None:
            return saved
        question = text.strip() if isinstance(text, str) else ""
        if not question or len(question) > 4000:
            raise DomainError("invalid", "Write a study-coach message of up to 4,000 characters.")
        history = self.service.discussion(ctx)
        document = self.service.data(ctx)
        context = self._context(ctx, document)
        policy_ = policy(
            "study_coach_chat",
            SettingsService(self.budgets.db, self.budgets.clock).get(ctx),
        )
        model = model_for(self.models, policy_.tier, policy_.name)
        if model is None or not is_live(model):
            today = self.service.today(ctx)
            track = today["track"]["title"] if today["track"] else None
            reply = (
                "I’m in template mode, so I can’t discuss the details of your plan yet. "
                f"Your current track is {track!r}. You can still edit it, capture a plan, "
                "and review milestones here."
                if track
                else "I’m in template mode, so I can’t discuss a plan conversationally yet. "
                "Add a study track, capture a course plan, and review its milestones here."
            )
            wording = "template"
        else:
            session = StudySessions(self.budgets.db, self.budgets.clock).current(ctx)
            request = policy_.request(
                [
                    *[
                        ModelMessage.text(item["role"], item["text"])
                        for item in history[-20:]
                    ],
                    ModelMessage.text("user", question),
                ],
                volatile=context,
                attribution={
                    "owner_id": ctx.owner_id,
                    "study_session_id": session,
                    "kind": "study_coach_chat",
                },
            )
            result = await run_policy(
                ctx,
                policy_,
                request,
                model,
                budgets=self.budgets,
                study_session_id=session,
                request_id=f"study-coach:{request_id}",
            )
            reply = result.data["reply"].strip()
            wording = "model"
        return self.service.save_discussion(
            ctx,
            user_text=question,
            assistant_text=reply,
            wording=wording,
            request_id=request_id,
        )

    def _context(self, ctx: OwnerContext, document: dict) -> str:
        today = self.service.today(ctx)
        context = {
            "today": today,
            "subscriptions": document["subscriptions"],
            "tracks": document["tracks"],
            "sources": [
                {key: source[key] for key in ("id", "track_id", "title", "url", "state")}
                for source in document["sources"]
            ],
            "milestones": [
                {
                    key: milestone[key]
                    for key in (
                        "id", "track_id", "title", "finish_condition", "smaller_version",
                        "minutes", "target_date", "state",
                    )
                }
                for milestone in document["milestones"]
                if milestone["state"] in {"proposed", "accepted", "needs_review"}
            ][-50:],
            "checkins": document["checkins"][-10:],
            "preferences": {
                key: value
                for key, value in document["settings"].items()
                if key != "email_address"
            },
        }
        return (
            "The owner's current study records, as data:\n"
            + json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        )
