"""Model-led study discussion with owner-scoped drafts and actions."""

from __future__ import annotations

import json
import re

from assistant.agent.contracts import ModelMessage, is_live, model_for
from assistant.agent.policies import OutputRejected, policy
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError, OwnerContext
from assistant.study_coach.directions import instructions
from assistant.study_coach.practice_lists import ordered_problems, practice_lists_for
from assistant.study_coach.service import StudyCoachService
from assistant.study_coach.subscriptions import (
    latest_subscription,
    model_subscription_details,
    starts_subscription,
    subscription_history,
    subscription_ready,
)
from assistant.usage.service import BudgetService, StudySessions
from assistant.workspaces.service import SettingsService

_CURRENT_DISCUSSION = object()
_REMINDER_SETUP = re.compile(
    r"\b(?:e-?mail|mail) subscription form\b|\b(?:coaching|study|daily) reminders\b"
    r"|\breminder e-?mails?\b",
    re.IGNORECASE,
)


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
        elif auto_select_track:
            selected = next(
                (
                    track
                    for track in tracks
                    if question.casefold().startswith(f"for {track['title'].casefold()},")
                ),
                tracks[0] if len(tracks) == 1 else None,
            )
        selected_id = selected["id"] if selected else None
        history = [
            item for item in document["discussion"] if item.get("track_id") == selected_id
        ]
        # Older versions could put an actionable setup draft above a selected track.
        recover_legacy = question.rstrip(".!").casefold() == "add this subscription"
        if recover_legacy and not track_id and selected:
            setup = [item for item in document["discussion"] if not item.get("track_id")]
            legacy = latest_subscription(setup)
            if legacy and not legacy.get("id"):
                selected = selected_id = None
                history = setup

        changes = instructions(question) or {}
        direction_request = None
        draft = None
        if changes and selected:
            if "goal" in changes and selected["status"] == "active":
                draft = {
                    key: changes.get(key, selected.get(key))
                    for key in (
                        "title", "goal", "target_date", "weekly_minutes", "pace", "tone",
                        "study_preferences",
                    )
                }
                direction_request = "draft"
            else:
                direction_request = "update"
        elif "goal" in changes and not tracks:
            direction_request = "create_paused"

        fresh_subscription = starts_subscription(question)
        subscription_messages = [] if fresh_subscription else subscription_history(history)
        previous = latest_subscription(subscription_messages)
        pending = previous if previous and not previous.get("saved") else None
        can_approve = subscription_ready(pending)
        can_draft = direction_request is None and (
            selected["status"] in {"paused", "replan_needed"} if selected else not tracks
        )
        practice_lists = practice_lists_for(document, selected_id)
        problems = ordered_problems(
            document, practice_lists, self.budgets.clock.now().date().isoformat(),
        )
        context = {
            "direction": selected,
            "checkins": [r for r in document["checkins"] if r["track_id"] == selected_id][-8:],
            "can_draft_direction": can_draft,
            "direction_draft": (
                history[-1].get("direction_draft") if history and can_draft else None
            ),
            "direction_request": (
                {"kind": direction_request, "changes": changes} if direction_request else None
            ),
            "starting_new_subscription": fresh_subscription,
            "subscription_draft": pending.get("draft", {}) if pending else None,
            "latest_subscription_saved": bool(previous and previous.get("saved")),
            "can_save_reviewed_subscription": can_approve,
        }
        if practice_lists:
            context["practice_lists"] = [
                {key: item[key] for key in ("title", "problem_count")} for item in practice_lists
            ]
            context["practice_candidates"] = problems[:60]
        reminder_setup = not fresh_subscription and pending is None and bool(
            _REMINDER_SETUP.search(question)
        )
        result = await self._discuss(
            ctx, question, request_id, discussion_id, subscription_messages, context,
            reminder_setup=reminder_setup,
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
            starts_new = fresh_subscription or decision == "new"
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
        if direction_request == "update":
            self.service.update_track(ctx, selected_id, changes, request_id)
        elif direction_request == "create_paused":
            selected_id = self.service.create_track(ctx, changes, request_id, paused=True)["id"]
        if can_draft and result["directions"]:
            draft = result["directions"][0]

        return self.service.save_discussion(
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
            keep_current_draft=direction_request is None,
            discussion_id=discussion_id,
        )

    async def _discuss(
        self, ctx, question, request_id, discussion_id, history, context, *, reminder_setup,
    ):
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
        if reminder_setup:
            study_context += (
                "\nThe app's mail subscription form and reminder emails are part of Study Coach. "
                "For the owner's own reminders, choose direction using what they said, "
                "or build on the existing direction. No provider information is needed. "
                "Use a course subscription only if the owner mentions an external course "
                "they want to track."
            )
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
                inputs={
                    "can_save_reviewed_subscription": context["can_save_reviewed_subscription"],
                },
            )
        except OutputRejected as exc:
            raise DomainError(
                exc.code,
                "Study Coach couldn’t generate a usable reply. Try sending your message again.",
                retryable=True,
            ) from exc
        return result.data
