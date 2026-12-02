"""Model-led study discussion with owner-scoped drafts and actions."""

from __future__ import annotations

import json

from assistant.agent.contracts import ModelMessage, is_live, model_for
from assistant.agent.policies import OutputRejected, policy
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError, OwnerContext
from assistant.study_coach.practice_lists import practice_entries, practice_lists_for
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.subscriptions import (
    latest_subscription,
    model_subscription_details,
    subscription_history,
    subscription_ready,
)
from assistant.study_coach.teaching import open_assignment
from assistant.study_coach.traces import CoachTrace
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService

_CURRENT_DISCUSSION = object()


class StudyCoachChat:
    def __init__(self, service: StudyCoachService, models, budgets: BudgetService) -> None:
        self.service = service
        self.models = models
        self.budgets = budgets

    async def respond(
        self,
        ctx: OwnerContext,
        text: str,
        request_id: str,
        track_id: str | None = None,
        *,
        auto_select_track: bool = True,
        expected_discussion: str | None | object = _CURRENT_DISCUSSION,
    ) -> dict:
        document = self.service.data(ctx)
        discussion_id = document.get("discussion_id")
        if expected_discussion is not _CURRENT_DISCUSSION and expected_discussion != discussion_id:
            raise DomainError("conflict", "A new discussion has started. Please send again.")
        saved = self.service.discussion_result(ctx, request_id, discussion_id)
        if saved is not None:
            return saved
        question = text.strip() if isinstance(text, str) else ""
        if not question or len(question) > 4000:
            raise DomainError("invalid", "Write a study-coach message of up to 4,000 characters.")

        tracks = [track for track in document["tracks"] if track["status"] != "completed"]
        selected = None
        if track_id:
            selected = self.service.track(ctx, track_id)
        elif auto_select_track and len(tracks) == 1:
            selected = tracks[0]
        selected_id = selected["id"] if selected else None
        history = [
            item for item in document["discussion"] if item.get("track_id") == selected_id
        ]
        subscription_messages = subscription_history(history)
        previous = latest_subscription(subscription_messages)
        pending = previous if previous and not previous.get("saved") else None
        can_approve = subscription_ready(pending)
        can_draft = selected["status"] != "completed" if selected else not tracks
        current = open_assignment(document, selected_id) if selected else None
        assignments = [
            item for item in document["assignments"] if item["track_id"] == selected_id
        ][-10:] if selected else []
        practice_lists = practice_lists_for(document, selected_id)
        context = {
            "direction": selected,
            "current_assignment": {
                key: current[key] for key in ("id", "title", "what", "finish_condition", "minutes")
            } if current else None,
            "recent_assignments": [
                {
                    key: item[key] for key in ("id", "title", "what", "state", "minutes", "issued")
                } | {"problems": [problem["title"] for problem in item.get("problems", [])]}
                for item in assignments
            ],
            "checkins": [r for r in document["checkins"] if r["track_id"] == selected_id][-8:],
            "can_draft_direction": can_draft,
            "direction_draft": (
                history[-1].get("direction_draft") if history and can_draft else None
            ),
            "subscription_draft": pending.get("draft", {}) if pending else None,
            "latest_subscription_saved": bool(previous and previous.get("saved")),
            "can_save_reviewed_subscription": can_approve,
        }
        if practice_lists:
            context["practice_lists"] = [
                {key: item[key] for key in ("title", "problem_count")} for item in practice_lists
            ]
            context["practice_candidates"] = practice_entries(practice_lists)[:120]
        result = await self._discuss(
            ctx, question, request_id, discussion_id, subscription_messages, context,
        )

        decision = result["decision"]
        approved = pending if decision == "save" else None
        kinds = result.get("actions", [])
        actions = [{"kind": "send_note"}] if decision == "send_note" or "send_note" in kinds else []
        if approved is None and (
            result["subscription"]
            or "add_subscription" in kinds
            or decision in {"subscription", "new"}
        ):
            starts_new = decision == "new"
            draft_history = [] if starts_new else subscription_messages
            owner_text = "\n".join(
                [item["text"] for item in draft_history if item["role"] == "user"] + [question]
            )
            action = {"kind": "add_subscription", "draft": {}}
            if starts_new:
                action["starts_new"] = True
            elif pending:
                action["draft"].update(pending.get("draft", {}))
                if pending.get("name_suggested"):
                    action["draft"].pop("name", None)
                if pending.get("id"):
                    action["id"] = pending["id"]
            action["draft"].update(
                model_subscription_details(result["subscription"], owner_text)
            )
            actions.append(action)

        # A reply in flight must not apply settings to a discussion that was replaced.
        saved = self.service.discussion_result(ctx, request_id, discussion_id)
        if saved is not None:
            return saved
        draft = result["directions"][0] if can_draft and result["directions"] else None
        response = self.service.save_discussion(
            ctx,
            user_text=question,
            assistant_text=result["reply"],
            wording="model",
            request_id=request_id,
            track_id=selected_id,
            draft=draft,
            draft_revision=selected["revision"] if draft and selected else None,
            actions=actions,
            approved_subscription=approved,
            keep_current_draft=True,
            discussion_id=discussion_id,
        )
        if selected and selected["status"] != "completed":
            self._apply_report(ctx, selected_id, result, request_id)
        if decision == "start":
            response = {**response, "started": self._start(ctx, selected_id, request_id)}
        return response

    def _apply_report(self, ctx, track_id: str, result: dict, request_id: str) -> None:
        report = result.get("report") or {}
        if report.get("outcome") in {"done", "partial", "not_done"}:
            zone = self.service._timezone(ctx.owner_id)
            self.service.record_report(
                ctx, track_id=track_id, outcome=report["outcome"], reason=report["reason"],
                reason_text=report["reason_text"], source="app",
                local_date=self.service.clock.now().astimezone(zone).date().isoformat(),
                request_id=f"chat:{request_id}", assignment_id=report.get("assignment_id"),
            )
        # A new goal from chat goes through a revised draft the owner starts, not a direct edit.
        changes = [item for item in result.get("changes") or [] if item["kind"] != "goal"]
        if changes:
            self.service.apply_changes(ctx, track_id, changes, f"chat:{request_id}")

    def _start(self, ctx, track_id: str | None, request_id: str) -> bool:
        draft = next(
            (
                item["direction_draft"] for item in reversed(self.service.discussion(ctx))
                if item.get("track_id") == track_id and item.get("direction_draft")
            ),
            None,
        )
        if draft is None:
            return False
        try:
            self.service.start_coaching(
                ctx, track_id=None, proposal_id=draft["id"], request_id=f"chat-start:{request_id}",
            )
        except DomainError:
            return False
        return True

    async def _discuss(self, ctx, question, request_id, discussion_id, history, context):
        policy_ = policy(
            "study_coach_chat",
            SettingsService(self.budgets.db, self.budgets.clock).get(ctx),
        )
        model = model_for(self.models, policy_.tier, policy_.name)
        if not is_live(model):
            raise DomainError(
                "model_not_configured",
                "Study Coach chat needs a live model. Select an available chat model in Settings.",
            )
        session = StudySessions(self.budgets.db, self.budgets.clock).current(ctx)
        messages: list[ModelMessage] = []
        for item in [*history[-40:], {"role": "user", "text": question}]:
            role, message = item["role"], item["text"]
            if messages and messages[-1].role == role:
                message = f"{messages.pop().plain_text()}\n\n{message}"
            messages.append(ModelMessage.text(role, message))
        if messages[0].role == "assistant":
            messages.pop(0)
        study_context = "Current study records and draft state, as data:\n" + json.dumps(context)
        request = policy_.request(
            messages,
            volatile=study_context,
            attribution={
                "owner_id": ctx.owner_id,
                "study_session_id": session,
                "kind": "study_coach_chat",
            },
        )
        try:
            result = await run_policy(
                ctx,
                policy_,
                request,
                model,
                budgets=self.budgets,
                study_session_id=session,
                request_id=f"study-coach:{discussion_id or 'initial'}:{request_id}",
                trace=CoachTrace(
                    self.service.db, self.service.clock, self.service.vault, ctx.owner_id,
                    f"chat:{request_id}", "chat",
                ),
                inputs={
                    "can_save_reviewed_subscription": context["can_save_reviewed_subscription"],
                    "assignment_ids": [
                        item["id"] for item in context["recent_assignments"]
                    ] + ([context["current_assignment"]["id"]]
                         if context["current_assignment"] else []),
                },
            )
        except OutputRejected as exc:
            raise DomainError(
                exc.code,
                "Study Coach couldn’t generate a usable reply. Try sending your message again.",
                retryable=True,
            ) from exc
        return result.data
