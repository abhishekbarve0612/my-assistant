"""Chat tools for project tasks.

The assistant finds a task that fits, starts it (a starter folder, its workshop and a watched
link), shows a module's reading order, and notes a wish when the catalogue has nothing close.
Reviews are not a tool: he checks a step from his editor or the app, and the workshop review
reads the files the step names.
"""

from __future__ import annotations

from assistant.practice.catalog import KINDS

PRACTICE_TOOLS = frozenset(
    {"find_project_task", "start_project_task", "tour_module", "save_practice_wish"}
)


def practice_tools(services) -> list:
    from assistant.agent.tools import Tool, ToolCall

    practice = services.practice

    def find_project_task(call: ToolCall, arguments: dict) -> dict:
        found = practice.find(
            call.ctx,
            arguments.get("about", ""),
            kind=arguments.get("kind"),
            project_id=arguments.get("project"),
            limit=arguments.get("limit", 3),
        )
        active = practice.active(call.ctx)
        return {
            "tasks": [
                {
                    k: t[k]
                    for k in (
                        "id",
                        "title",
                        "kind",
                        "project",
                        "module",
                        "minutes",
                        "brief",
                        "teaches",
                        "done_recently",
                    )
                }  # fmt: skip
                for t in found
            ],
            "open_task": None if active is None else {"id": active["id"], "title": active["title"]},
            "note": (
                "Nothing fits; offer the closest kind of task and save_practice_wish."
                if not found
                else "Offer one, with its module and time; start_project_task if he says yes."
            ),
        }

    def start_project_task(call: ToolCall, arguments: dict) -> dict:
        session = practice.start(call.ctx, call.workspace_id, arguments["task_id"], call.request_id)
        return {
            "session_id": session["id"],
            "title": session["title"],
            "folder": session["folder"],
            "scope": session["scope"],
            "reading": session["reading"],
            "tutor_thread_id": session["thread_id"],
            "note": (
                "Tell him the folder, that he works only in the scope, the first file to read,"
                " and that TASK.md has the steps. The tutor chat for it opens from the app or"
                " his editor."
            ),
        }

    def tour_module(call: ToolCall, arguments: dict) -> dict:
        tour = practice.tour(arguments["module_id"])
        return {**tour, "note": "Walk him through it in reading order; don't paste whole files."}

    def save_practice_wish(call: ToolCall, arguments: dict) -> dict:
        wish = practice.wish(call.ctx, arguments["text"], arguments.get("closest_task_id"))
        return {"wish_id": wish["id"], "note": "Saved for when the catalogue grows."}

    def schema(properties: dict, required: list[str]) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    text = {"type": "string", "minLength": 1, "maxLength": 500}
    return [
        Tool(
            name="find_project_task",
            description=(
                "Find a hands-on project task: a copy of a practice codebase (Bazaar, a Spring"
                " Boot shop; CityPass, plain Java design rounds) with one module's code taken"
                " out to write, refactor or extend. `about` is a pattern, concept or module"
                ' ("strategy", "rate limiter", "payments"). Tasks done in the last two weeks'
                ' rank last. Says if one is already open. `project` narrows to one ("bazaar").'
            ),
            input_schema=schema(
                {
                    "about": {"type": "string", "maxLength": 300},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "project": {"type": "string", "maxLength": 40},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                [],
            ),
            handler=find_project_task,
            summary=lambda a: f"Looked for a project task on {a.get('about') or 'anything'}",
        ),
        Tool(
            name="start_project_task",
            description=(
                "Start a project task he agreed to: makes its folder under his practice folder,"
                " the steps with hints, and links the folder so you can read it. Only one task"
                " is open at a time."
            ),
            input_schema=schema({"task_id": {"type": "string", "maxLength": 120}}, ["task_id"]),
            handler=start_project_task,
            effect="write",
            summary=lambda a: f"Started project task {a.get('task_id', '')}",
        ),
        Tool(
            name="tour_module",
            description=(
                "A practice module as reading material: what it does, the patterns it shows, the"
                " order to read its files in, what it uses from elsewhere, its first file, and"
                ' its tasks. module_id is like "bazaar.payments".'
            ),
            input_schema=schema({"module_id": {"type": "string", "maxLength": 120}}, ["module_id"]),
            handler=tour_module,
            summary=lambda a: f"Opened module {a.get('module_id', '')}",
        ),
        Tool(
            name="save_practice_wish",
            description=(
                "He asked to practise something no task covers: save it, with the closest task"
                " you offered instead, if any."
            ),
            input_schema=schema(
                {"text": text, "closest_task_id": {"type": "string", "maxLength": 120}}, ["text"]
            ),
            handler=save_practice_wish,
            effect="write",
            summary=lambda a: "Saved a practice wish",
        ),
    ]
