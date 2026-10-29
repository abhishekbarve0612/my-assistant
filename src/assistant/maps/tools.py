"""learning_map: the assistant reads the workspace's maps, opens a topic before teaching it,
and proposes a map (from a starter map or built from his sources) that waits for his OK.
Marking a topic solid or skipped stays his own action in the app."""

from __future__ import annotations

from assistant.core.contracts import DomainError
from assistant.maps.seeds import catalogue


def map_tools(services) -> list:
    from assistant.agent.tools import Tool, ToolCall
    from assistant.maps.builder import enqueue_build

    def run(call: ToolCall, arguments: dict) -> dict:
        maps = services.maps
        action = arguments["action"]
        if action == "overview":
            found = maps.list(call.ctx, call.workspace_id)
            if not found:
                return {
                    "maps": [],
                    "starter_maps": catalogue(),
                    "note": "No map in this workspace yet. Offer a starter map that fits, or"
                    " one built from their sources; it waits for their OK.",
                }
            out = []
            for m in found:
                full = maps.get(call.ctx, m["id"])
                out.append(
                    {
                        "map_id": m["id"],
                        "title": m["title"],
                        "state": m["state"],
                        "next": m["next"],
                        "topics": [
                            {
                                "topic_id": n["id"],
                                "title": n["title"],
                                "status": n["status"],
                                "evidence": n["evidence"]["words"],
                            }
                            for n in full["nodes"]
                        ],  # fmt: skip
                    }
                )
            return {"maps": out}
        if action == "topic":
            topic_id = arguments.get("topic_id") or ""
            if not topic_id:
                raise DomainError("invalid", "Give the topic_id from the overview.")
            node = maps.node(call.ctx, topic_id)
            return {
                "topic_id": node["id"],
                "title": node["title"],
                "why": node["why"],
                "status": node["status"],
                "learner_summary": node["learner_summary"],
                "resources": node["resources"],
                "linked": node["linked"][:10],
                "note": "Teach from the resources (cite source_id and location_id) and check"
                " the prerequisites the summary names first.",
            }
        if action == "propose_starter":
            starter = arguments.get("starter") or ""
            made = maps.adopt_seed(call.ctx, call.workspace_id, starter, call.request_id)
            return {
                "map_id": made["id"],
                "title": made["title"],
                "state": made["state"],
                "note": "Proposed: it shows in the Map page and starts once they accept it.",
            }
        if action == "propose_built":
            subject = arguments.get("subject") or ""
            job = enqueue_build(
                services.jobs, call.ctx, call.workspace_id, subject, call.request_id
            )
            return {
                **job,
                "note": "Being built in the background from their sources; it shows in the Map"
                " page as a proposal in about a minute.",
            }
        raise DomainError("invalid", f"Unknown action: {action}.")

    starters = ", ".join(f"{s['id']} ({s['title']})" for s in catalogue())
    return [
        Tool(
            name="learning_map",
            description=(
                "The workspace's learning maps: a subject's topics in teaching order with his"
                " status and what the evidence says. action overview lists maps and topics;"
                " topic opens one (resources, linked practice, and a learner summary to read"
                " before teaching it); propose_starter proposes a starter map"
                f" ({starters}); propose_built builds one from their sources about a subject."
                " Proposals wait for their OK. Marking a topic is theirs to do in the app."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["overview", "topic", "propose_starter", "propose_built"],
                    },
                    "topic_id": {"type": "string"},
                    "starter": {"type": "string", "enum": [s["id"] for s in catalogue()]},
                    "subject": {"type": "string", "maxLength": 200},
                },
                "required": ["action"],
                "additionalProperties": False,
            },
            handler=run,
            effect="propose",
            summary=lambda a: {
                "overview": "Looked at the learning map",
                "topic": "Opened a topic on the map",
                "propose_starter": "Proposed a starter map",
                "propose_built": "Started building a map from your sources",
            }.get(a.get("action", ""), "Used the learning map"),
        )
    ]
