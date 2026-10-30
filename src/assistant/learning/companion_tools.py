"""Learning tools use the current thread and actual owner submissions."""

import json

from assistant.agent.tools import Tool
from assistant.core.contracts import DomainError

TEXT = {"type": "string", "maxLength": 4000}
ID = {"type": "string", "minLength": 1, "maxLength": 200}
REV = {"type": "integer", "minimum": 1}


def companion_tools(services):
    def actual_message(call):
        with services.workspaces.db.read() as conn:
            row = conn.execute(
                "SELECT text FROM messages WHERE id = ? AND owner_id = ?"
                " AND thread_id = ? AND role = 'user'",
                (call.message_id, call.ctx.owner_id, call.thread_id),
            ).fetchone()
        if row is None:
            raise DomainError("invalid", "A saved owner message is required for this answer.")
        return row["text"].strip()

    def scoped(call, kind, target):
        service = services.activities if kind == "activity" else services.stuck
        value = service.get(call.ctx, target)
        if value["workspace_id"] != call.workspace_id or value["thread_id"] != call.thread_id:
            raise DomainError("not_found", "That learning activity is not in this thread.")
        return value

    def request_activity(call, args):
        return services.activities.request(
            call.ctx,
            call.workspace_id,
            args["kind"],
            call.request_id,
            topic_id=args.get("topic_id"),
            thread_id=call.thread_id,
            fixture_id=args.get("fixture_id"),
        )

    def state(call, args):
        return scoped(call, "activity", args["run_id"])

    def action(call, args):
        run = scoped(call, "activity", args["run_id"])
        value = args.get("value")
        if args["type"] == "submit":
            original = actual_message(call)
            if run["kind"] == "choose":
                matches = [
                    c["id"]
                    for c in run["choices"]
                    if original.casefold() in {c["id"].casefold(), c["text"].casefold()}
                ]
                if matches != [value]:
                    raise DomainError("invalid", "Use the owner's actual selected answer.")
            elif run["kind"] in {"order", "predict", "complete_diagram"}:
                try:
                    submitted, proposed = json.loads(original), json.loads(value)
                except (ValueError, TypeError) as exc:
                    raise DomainError(
                        "invalid", "Use the owner's actual structured answer."
                    ) from exc
                if submitted != proposed:
                    raise DomainError("invalid", "The answer must match the owner's submission.")
                value = submitted
            elif value != original:
                raise DomainError(
                    "invalid", "Quote the owner's actual answer without rewriting it."
                )
        return services.activities.act(
            call.ctx,
            run["id"],
            {"type": args["type"], "value": value},
            args["expected_revision"],
            call.request_id,
        )

    def start(call, args):
        if not call.thread_id:
            raise DomainError("invalid", "Stuck help needs a study thread.")
        return services.stuck.start(
            call.ctx,
            {
                "thread_id": call.thread_id,
                "topic_id": args.get("topic_id"),
                "message": actual_message(call)[:2000],
            },
            call.request_id,
        )

    def intervention(call, args):
        scoped(call, "stuck", args["episode_id"])
        return services.stuck.choose(
            call.ctx,
            args["episode_id"],
            args["intervention"],
            args["expected_revision"],
            call.request_id,
        )

    def outcome(call, args):
        scoped(call, "stuck", args["episode_id"])
        words = actual_message(call).casefold().strip(" .!")
        allowed = {
            "helped": {"helped", "yes", "got it", "that helped"},
            "not_yet": {"not yet", "still confused", "no"},
            "paused": {"pause", "stop", "paused"},
            "dismissed": {"dismiss", "dismissed"},
        }
        if words not in allowed.get(args["outcome"], set()):
            raise DomainError("invalid", "Ask the owner to choose the help outcome.")
        return services.stuck.finish(
            call.ctx,
            args["episode_id"],
            args["outcome"],
            args["expected_revision"],
            call.request_id,
        )

    def build(name, description, props, required, handler, effect="read"):
        return Tool(
            name,
            description,
            {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            },
            handler,
            effect=effect,
        )

    def mark(call, args):
        note = services.library.get_note(call.ctx, args["note_id"], args["revision_id"])
        if note["workspace_id"] != call.workspace_id:
            raise DomainError("not_found", "That note is not in this learning workspace.")
        return services.note_overlays.propose(
            call.ctx,
            {
                "note_id": args["note_id"],
                "revision_id": args["revision_id"],
                "anchor_key": args.get("anchor_key", "whole"),
                "kind": args["kind"],
                "text": args["text"],
                "supporting_refs": [{"kind": "attempt", "id": args["supporting_attempt_id"]}],
            },
            call.request_id,
        )

    return [
        build(
            "propose_learning_mark",
            "Propose a short teaching mark tied to an exact note revision and a real learning "
            "attempt. It waits for owner acceptance; never use personal Me material.",
            {
                "note_id": ID,
                "revision_id": ID,
                "anchor_key": ID,
                "kind": {
                    "type": "string",
                    "enum": ["trap", "helpful_example", "question", "connection", "return_here"],
                },
                "text": {"type": "string", "minLength": 1, "maxLength": 600},
                "supporting_attempt_id": ID,
            },
            ["note_id", "revision_id", "kind", "text", "supporting_attempt_id"],
            mark,
            "propose",
        ),
        build(
            "request_activity",
            "Offer one small activity; specify a topic or authored fixture.",
            {
                "kind": {
                    **TEXT,
                    "enum": [
                        "choose",
                        "order",
                        "predict",
                        "spot_mistake",
                        "explain",
                        "compare",
                        "complete_diagram",
                        "teach_back",
                    ],
                },
                "topic_id": ID,
                "fixture_id": ID,
            },
            ["kind"],
            request_activity,
            "write",
        ),
        build(
            "activity_state",
            "Read the saved activity in this thread.",
            {"run_id": ID},
            ["run_id"],
            state,
        ),
        build(
            "activity_action",
            "Record a hint/reveal or the owner's actual answer; never invent an answer.",
            {
                "run_id": ID,
                "type": {**TEXT, "enum": ["hint", "reveal", "submit", "pause", "resume"]},
                "value": TEXT,
                "expected_revision": REV,
            },
            ["run_id", "type", "expected_revision"],
            action,
            "write",
        ),
        build(
            "start_stuck",
            "Start bounded help for the owner's current difficulty.",
            {"topic_id": ID},
            [],
            start,
            "write",
        ),
        build(
            "stuck_intervention",
            "Choose one small intervention, then ask whether it helped.",
            {
                "episode_id": ID,
                "intervention": {
                    **TEXT,
                    "enum": [
                        "clarify",
                        "prerequisite_check",
                        "new_example",
                        "diagram",
                        "smaller_step",
                        "pause",
                    ],
                },
                "expected_revision": REV,
            },
            ["episode_id", "intervention", "expected_revision"],
            intervention,
            "write",
        ),
        build(
            "stuck_outcome",
            "Save the owner's explicit help outcome.",
            {
                "episode_id": ID,
                "outcome": {**TEXT, "enum": ["helped", "not_yet", "paused", "dismissed"]},
                "expected_revision": REV,
            },
            ["episode_id", "outcome", "expected_revision"],
            outcome,
            "write",
        ),
    ]
