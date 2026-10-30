"""Explicit visual practice tools; render and replay stay local and free of model calls."""

import json

from assistant.agent.tools import Tool
from assistant.core.contracts import DomainError
from assistant.learning.boards.catalog import fixture

ID = {"type": "string", "minLength": 1, "maxLength": 200}
REV = {"type": "integer", "minimum": 1}


def visual_tools(services):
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

    def scoped(call, service, target):
        result = service.get(call.ctx, target)
        if result["workspace_id"] != call.workspace_id or result["thread_id"] != call.thread_id:
            raise DomainError("not_found", "That visual practice is not in this conversation.")
        return result

    def open_board(call, args):
        if not call.thread_id:
            raise DomainError("invalid", "Open a board in a study conversation.")
        try:
            scene = (
                json.loads(args["scene_json"])
                if args.get("scene_json")
                else fixture(args.get("fixture_id", "request-path"))
            )
        except (TypeError, ValueError) as exc:
            raise DomainError("invalid", "Supply a structured scene, not drawing code.") from exc
        if scene is None:
            raise DomainError("invalid", "Choose an available board scene.")
        return services.boards.create(
            call.ctx, call.workspace_id, call.thread_id, scene, call.request_id
        )

    def board_action(call, args):
        scoped(call, services.boards, args["board_id"])
        action = {k: args[k] for k in ("type", "node_id", "text", "from_id", "to_id") if k in args}
        return services.boards.act(
            call.ctx, args["board_id"], action, args["expected_revision"], call.request_id
        )

    def start_mission(call, args):
        return services.missions.start(
            call.ctx,
            call.workspace_id,
            args["catalog_id"],
            call.request_id,
            thread_id=call.thread_id,
        )

    def mission_action(call, args):
        current = scoped(call, services.missions, args["mission_id"])
        if args["type"] == "choose":
            with services.workspaces.db.read() as conn:
                message = conn.execute(
                    "SELECT text FROM messages WHERE id = ? AND owner_id = ?"
                    " AND thread_id = ? AND role = 'user'",
                    (call.message_id, call.ctx.owner_id, call.thread_id),
                ).fetchone()
            matches = [
                c["id"]
                for c in current["checkpoint"].get("choices", [])
                if message
                and message[0].strip().casefold() in {c["id"].casefold(), c["text"].casefold()}
            ]
            if matches != [args.get("choice_id")]:
                raise DomainError("invalid", "Use the owner's actual mission choice.")
        action = {
            k: args[k]
            for k in ("type", "choice_id", "checkpoint_id", "activity_run_id")
            if k in args
        }
        return services.missions.act(
            call.ctx, args["mission_id"], action, args["expected_revision"], call.request_id
        )

    return [
        build(
            "open_board",
            "Offer an authored drawing, or a validated JSON scene using version1, title, "
            "nodes(id,label,x0..1000,y0..700), edges(id,from_id,to_id,label), "
            "steps(caption,visible IDs). At most12 nodes/12 steps; plain labels, no SVG/HTML/code. "
            "Scene proposal uses this conversation's budget; stepping adds no calls.",
            {"fixture_id": ID, "scene_json": {"type": "string", "maxLength": 12000}},
            [],
            open_board,
            "write",
        ),
        build(
            "board_state",
            "Read only the exposed drawing steps in this thread.",
            {"board_id": ID},
            ["board_id"],
            lambda c, a: scoped(c, services.boards, a["board_id"]),
        ),
        build(
            "board_action",
            "Persist a drawing step or an owner-requested label/connection. "
            "Never rewrite the teacher scene.",
            {
                "board_id": ID,
                "type": {
                    "type": "string",
                    "enum": ["next", "previous", "restart", "label", "connect", "clear_marks"],
                },
                "node_id": ID,
                "text": {"type": "string", "maxLength": 120},
                "from_id": ID,
                "to_id": ID,
                "expected_revision": REV,
            },
            ["board_id", "type", "expected_revision"],
            board_action,
            "write",
        ),
        build(
            "start_mission",
            "Offer a short authored fictional mission when the owner wants practice.",
            {
                "catalog_id": {
                    **ID,
                    "enum": [
                        "service-investigation",
                        "design-under-constraints",
                        "challenge-the-explanation",
                    ],
                }
            },
            ["catalog_id"],
            start_mission,
            "write",
        ),
        build(
            "mission_state",
            "Read this mission's current checkpoint and traversed path, never future answers.",
            {"mission_id": ID},
            ["mission_id"],
            lambda c, a: scoped(c, services.missions, a["mission_id"]),
        ),
        build(
            "mission_action",
            "Save the owner's explicit choice, attach this checkpoint's saved activity, "
            "or pause/resume/end the mission.",
            {
                "mission_id": ID,
                "type": {
                    "type": "string",
                    "enum": ["choose", "submit_activity", "pause", "resume", "end"],
                },
                "choice_id": ID,
                "checkpoint_id": ID,
                "activity_run_id": ID,
                "expected_revision": REV,
            },
            ["mission_id", "type", "expected_revision"],
            mission_action,
            "write",
        ),
    ]
