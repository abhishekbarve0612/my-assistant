"""Typed, workspace-scoped tools the model may call, and the registry that runs them.

Only the backend executes tools. Arguments are validated against the tool's JSON schema
before anything runs; a call that fails validation, names an unknown tool, or raises a
domain error comes back to the model as an error result, never as an exception. Tool
results are reference data for the model: nothing a tool returns can grant authority,
and some capabilities (deletion, changing the owner's own notes, external publication,
marking work done) are never model tools at all.

Tools are registered only over services the app has: workspaces, library, coaching,
learning, continuity, retrieval (search_sources, read_source), and research (save_web_page,
which fetches only public addresses).
"""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from assistant.agent import modes
from assistant.agent.contracts import ToolDefinition
from assistant.core.contracts import DomainError, OwnerContext

Effect = Literal["read", "propose", "write"]


@dataclass(frozen=True)
class ToolCall:
    ctx: OwnerContext
    workspace_id: str
    call_id: str
    # The turn's thread and the owner's message it answers, for tools that point back at them.
    thread_id: str | None = None
    message_id: str | None = None
    # The thread's role, for tools whose reach depends on it (personal records).
    role: str | None = None

    @property
    def request_id(self) -> str:
        # Provider call IDs are unique, so a retried write replays instead of repeating.
        return f"tool:{self.call_id}"


Handler = Callable[[ToolCall, dict], dict | Awaitable[dict]]

# Capabilities that must stay explicit owner actions. A tool whose name matches is refused
# at registration.
NEVER_MODEL_TOOLS = re.compile(
    r"delete|remove|purge|publish|share|send|mark_(complete|done)|complete_action"
    r"|edit_my_note|overwrite|credential|password|secret|token"
)
# A tool result longer than this is cut, with a note saying so (V4 task H6).
MAX_RESULT_CHARS = 16_000  # a whole page read (MAX_PAGE_CHARS) plus its details fits
# The tools each thread role is offered (V4 task H3; per role since the agent quality
# review). A role not listed gets every tool.
_MEMORY = {"propose_memory", "update_memory", "forget_memory", "recall_memories"}
_DAY = {"today", "set_reminder", "propose_action", "accept_suggestion"} | _MEMORY
# Study roles see their tools in a few groups, each taking an `action` that names the tool it
# runs (whole-app plan R7): fewer, clearer choices for the model, and one tool list for every
# turn of a thread. The tools keep their names and checks; other roles still see them alone.
GROUPS: dict[str, tuple[str, list[str]]] = {
    "material": (
        "Their material: the workspace, library, sources and earlier conversations.",
        ["workspace_overview", "list_library", "read_library_page", "search_sources",
         "read_source", "search_conversations", "recent_sessions", "save_web_page"],
    ),
    "write": (
        "Writing study guides and notes for them to keep.",
        ["write_study_guide", "start_study_guide", "make_notes", "propose_learning_mark"],
    ),
    "practice": (
        "Practice: recall questions, recorded answers, labs and DSA problems.",
        ["quiz_me", "recall_result", "record_attempt", "run_lab", "open_problem",
         "start_practice", "request_activity", "activity_state", "activity_action",
         "start_stuck", "stuck_intervention", "stuck_outcome", "open_board", "board_state",
         "board_action", "start_mission", "mission_state", "mission_action"],
    ),
    "plan": (
        "Their day and continuity: today, reminders, proposals that wait for their OK,"
        " bookmarks and tangents.",
        ["today", "set_reminder", "propose_action", "accept_suggestion", "propose_memory",
         "update_memory", "forget_memory", "recall_memories", "propose_preference",
         "save_bookmark", "park_tangent"],
    ),
    "project": (
        "Project tasks in practice codebases: one module with code taken out to write.",
        ["find_project_task", "start_project_task", "tour_module", "save_practice_wish",
         "draft_project_task"],
    ),
}  # fmt: skip
_STUDY = frozenset(
    set(GROUPS)
    | {
        "learning_map",
        "learn_step",
        # The web, offered only when research goes through the app's own search.
        "search_web",
        "read_web_page",
        # The linked editor folder (ide/), offered only when this thread has one.
        "ide_files",
        "ide_read_file",
        "ide_diff",
    }
)
ROLE_TOOLS: dict[str, frozenset[str]] = {
    "study": _STUDY,
    "tutor": _STUDY,
    "coach": _STUDY,
    "mentor": frozenset(
        _DAY | {"save_reflection", "search_conversations", "recent_sessions", "propose_about_me"}
    ),
    "interviewer": frozenset(
        {
            "record_attempt",
            "raise_flag",
            "suggest_case",
            "case_result",
            "record_check",
            "ide_files",
            "ide_read_file",
            "ide_diff",
        }
    ),
    # DSA practice (dsa/): the tutor records steps, hints, cases and judgements.
    "dsa_tutor": frozenset(
        {
            "mark_step",
            "record_hint",
            "suggest_case",
            "case_result",
            "record_check",
            "save_bookmark",
            "propose_memory",
            "set_reminder",
            "ide_files",
            "ide_read_file",
            "ide_diff",
        }
    ),
    "thinking_partner": frozenset(
        {
            "propose_action",
            "park_tangent",
            "propose_preference",
            "propose_memory",
            "update_memory",
            "recall_memories",
            "save_decision",
            "search_sources",
            "read_source",
            "search_conversations",
            "today",
            "search_web",
            "read_web_page",
            "run_lab",
        }
    ),
}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Handler
    effect: Effect = "read"
    # A short, owner-facing description of a call, for the activity line.
    summary: Callable[[dict], str] | None = None
    # A group's tools by action name (GROUPS); the group's effect is its widest.
    actions: dict[str, Tool] | None = None

    @property
    def definition(self) -> ToolDefinition:
        return ToolDefinition(self.name, self.description, self.input_schema)

    def describe(self, arguments: dict) -> str:
        if self.summary is not None:
            try:
                return self.summary(arguments)
            except Exception:  # noqa: BLE001 - a summary is cosmetic
                pass
        return self.name.replace("_", " ").capitalize()


def _error(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


# Every tool some role is offered. A tool outside this set (a new or test tool) reaches every
# role except the interviewer, whose list is exact.
KNOWN_TOOLS = frozenset().union(*ROLE_TOOLS.values(), *(members for _, members in GROUPS.values()))
EXACT_ROLES = {"interviewer", "dsa_tutor"}


GROUP_OF = {member: group for group, (_, members) in GROUPS.items() for member in members}


def allowed(role: str | None, name: str, mode: str | None = None) -> bool:
    """Whether a call may run. A grouped tool also runs by its own name, so a call copied
    from an older turn in the history still works. A study role in a mode (agent/modes.py)
    is offered only that mode's tools."""
    if role not in ROLE_TOOLS:
        return True
    chosen = modes.mode_of(role, mode) if mode else None
    if chosen is not None and not modes.offers(chosen, name, GROUP_OF.get(name)):
        # A tool no role knows is a new or test tool: only plain chat offers those.
        return name not in KNOWN_TOOLS and chosen.name == modes.DEFAULT_MODE
    if name in ROLE_TOOLS[role] or GROUP_OF.get(name) in ROLE_TOOLS[role]:
        return True
    return name not in KNOWN_TOOLS and role not in EXACT_ROLES


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self.simulation_check = None
        for tool in tools or []:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", tool.name):
            raise ValueError(f"invalid tool name: {tool.name!r}")
        if NEVER_MODEL_TOOLS.search(tool.name):
            raise ValueError(f"{tool.name!r} must stay an explicit owner action, not a tool")
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} is already registered")
        check_schema(tool.input_schema)
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def definitions(
        self,
        role: str | None = None,
        hidden: frozenset[str] = frozenset(),
        mode: str | None = None,
    ) -> list[ToolDefinition]:
        # Sorted, so the tool list (the first part of the cached prefix) never reorders.
        return [
            self._tools[name].definition
            for name in sorted(self._tools)
            if allowed(role, name, mode) and name not in hidden and not self._in_group(role, name)
        ]

    def _in_group(self, role: str | None, name: str) -> bool:
        """A grouped tool is shown to a role that has its group only as the group's action."""
        group = GROUP_OF.get(name)
        tools = ROLE_TOOLS.get(role or "", frozenset())
        return group in self._tools and group in tools and name not in tools

    def read_only(self, name: str, arguments: dict | None = None) -> bool:
        tool = self._tools.get(name)
        if tool is not None and tool.actions and arguments:
            tool = tool.actions.get(arguments.get("action", ""))
        return tool is not None and tool.effect == "read"

    def describe(self, name: str, arguments: dict) -> str:
        tool = self._tools.get(name)
        return tool.describe(arguments) if tool else name

    async def execute(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        call_id: str,
        name: str,
        arguments: dict,
        *,
        thread_id: str | None = None,
        message_id: str | None = None,
        role: str | None = None,
        mode: str | None = None,
    ) -> dict:
        """Run one call. Always returns a result dict: {"ok": True, "result": ...} or
        {"ok": False, "error": {code, message}}."""
        if self.simulation_check is not None and self.simulation_check(ctx, thread_id):
            return _error("simulation_only", "Real-world tools are unavailable inside a rehearsal.")
        tool = self._tools.get(name)
        if tool is None or not allowed(role, name, mode):
            return _error("unknown_tool", f"There is no tool named {name}.")
        problems = validate(arguments, tool.input_schema)
        if problems:
            return _error("invalid_arguments", "; ".join(problems[:5]))
        try:
            call = ToolCall(ctx, workspace_id, call_id, thread_id, message_id, role)
            result = tool.handler(call, arguments)
            if inspect.isawaitable(result):
                result = await result
        except DomainError as exc:
            return _error(exc.code, exc.message)
        text = json.dumps(result, ensure_ascii=False, default=str)
        if len(text) > MAX_RESULT_CHARS:
            return {
                "ok": True,
                "truncated": True,
                "note": f"Cut to the first {MAX_RESULT_CHARS:,} characters. Ask for a narrower"
                " read (one page or one source) if the rest matters.",
                "result": text[:MAX_RESULT_CHARS],
            }
        return {"ok": True, "result": result}


# A small JSON-schema subset: object/array/string/integer/number/boolean, properties,
# required, additionalProperties: false, enum, minLength/maxLength, minimum/maximum,
# items, maxItems. Tools must use only these keywords.
_KEYWORDS = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "enum",
    "description",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "items",
    "maxItems",
    "minItems",
}
_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
}


def check_schema(schema: dict, path: str = "$") -> None:
    unknown = set(schema) - _KEYWORDS
    if unknown:
        raise ValueError(f"unsupported schema keywords at {path}: {sorted(unknown)}")
    if schema.get("type") not in _TYPES:
        raise ValueError(f"schema at {path} needs a type from {sorted(_TYPES)}")
    for key, sub in schema.get("properties", {}).items():
        check_schema(sub, f"{path}.{key}")
    if "items" in schema:
        check_schema(schema["items"], f"{path}[]")


def validate(value: object, schema: dict, path: str = "$") -> list[str]:
    kind = schema["type"]
    expected = _TYPES[kind]
    # bool is an int in Python; a schema integer or number never accepts it.
    if not isinstance(value, expected) or (kind != "boolean" and isinstance(value, bool)):
        return [f"{path} must be {kind}"]
    problems: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{path} must be one of {schema['enum']}")
    if kind == "string":
        if len(value) < schema.get("minLength", 0):
            problems.append(f"{path} is too short")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            problems.append(f"{path} is too long")
    if kind in ("integer", "number"):
        if "minimum" in schema and value < schema["minimum"]:
            problems.append(f"{path} is below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            problems.append(f"{path} is above {schema['maximum']}")
    if kind == "array":
        if len(value) < schema.get("minItems", 0):
            problems.append(f"{path} has too few items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            problems.append(f"{path} has too many items")
        if "items" in schema:
            for i, item in enumerate(value):
                problems += validate(item, schema["items"], f"{path}[{i}]")
    if kind == "object":
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                problems.append(f"{path}.{key} is required")
        for key, item in value.items():
            if key in properties:
                problems += validate(item, properties[key], f"{path}.{key}")
            elif schema.get("additionalProperties", True) is False:
                problems.append(f"{path}.{key} is not allowed")
    return problems


def workspace_tools(workspaces) -> list[Tool]:
    """Read-only tools over the workspace service, which is on main."""

    def overview(call: ToolCall, arguments: dict) -> dict:
        workspace = workspaces.get(call.ctx, call.workspace_id)
        threads = workspaces.list_threads(call.ctx, call.workspace_id)
        return {
            "title": workspace["title"],
            "threads": [{"title": t["title"], "role": t["role"]} for t in threads][:50],
        }

    return [
        Tool(
            name="workspace_overview",
            description="The current workspace's title and its conversation threads.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=overview,
            summary=lambda _: "Looked at this workspace",
        )
    ]


MAX_PAGE_CHARS = 12_000


def library_tools(library) -> list[Tool]:
    """Read the workspace library; write study guides (never the owner's own notes)."""

    def outline(call: ToolCall, arguments: dict) -> dict:
        tree = library.tree(call.ctx, call.workspace_id)

        def strip(nodes: list[dict]) -> list[dict]:
            return [
                {"id": n["id"], "kind": n["kind"], "title": n["title"]}
                | ({"children": strip(n["children"])} if "children" in n else {})
                for n in nodes
            ]

        return {"library_revision": tree["revision"], "nodes": strip(tree["nodes"])}

    def read_page(call: ToolCall, arguments: dict) -> dict:
        note = library.get_note(call.ctx, arguments["note_id"])
        if note["workspace_id"] != call.workspace_id or note["trashed"]:
            raise DomainError("not_found", "That page was not found in this workspace.")
        content = note["content"]
        return {
            "id": note["id"],
            "kind": note["kind"],
            "title": note["title"],
            "note_revision": note["revision"],
            "format": note["format"],
            "content": content[:MAX_PAGE_CHARS],
            "truncated": len(content) > MAX_PAGE_CHARS,
        }

    def write_guide(call: ToolCall, arguments: dict) -> dict:
        if arguments.get("note_id"):
            if "expected_note_revision" not in arguments:
                raise DomainError("invalid", "Revising a guide needs expected_note_revision.")
            operation = {
                "type": "edit_note",
                "note_id": arguments["note_id"],
                "expected_note_revision": arguments["expected_note_revision"],
                "title": arguments.get("title"),
                "html": arguments["html"],
            }
        else:
            operation = {
                "type": "create_note",
                "kind": "study_guide",
                "parent_id": arguments.get("parent_id"),
                "title": arguments["title"],
                "html": arguments["html"],
            }
        result = library.apply(
            call.ctx,
            call.workspace_id,
            operation,
            arguments["expected_library_revision"],
            call.request_id,
            actor="assistant",
        )
        return {
            "id": result.id,
            "href": result.href,
            "library_revision": result.library_revision,
            "note_revision": result.note_revision,
            "notice": result.notice,
        }

    id_schema = {"type": "string", "minLength": 1, "maxLength": 64}
    return [
        Tool(
            name="list_library",
            description="The workspace library: folders, study guides and the owner's notes.",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            handler=outline,
            summary=lambda _: "Looked through the library",
        ),
        Tool(
            name="read_library_page",
            description="Read one study guide or note from the workspace library by its ID.",
            input_schema={
                "type": "object",
                "properties": {"note_id": id_schema},
                "required": ["note_id"],
                "additionalProperties": False,
            },
            handler=read_page,
            summary=lambda _: "Read a library page",
        ),
        Tool(
            name="write_study_guide",
            description=(
                "Create a study guide (HTML) in the library, or revise one you wrote. Give"
                " note_id and expected_note_revision to revise. The owner's own notes cannot"
                " be changed with this tool."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1, "maxLength": 200},
                    "html": {"type": "string", "minLength": 1, "maxLength": 200_000},
                    "parent_id": id_schema,
                    "note_id": id_schema,
                    "expected_note_revision": id_schema,
                    "expected_library_revision": id_schema,
                },
                "required": ["title", "html", "expected_library_revision"],
                "additionalProperties": False,
            },
            handler=write_guide,
            effect="write",
            summary=lambda a: f"Saved the study guide \u201c{a.get('title', '')}\u201d",
        ),
    ]


def coaching_tools(coaching) -> list[Tool]:
    """Propose actions and to-dos. They stay suggestions until the owner accepts them."""
    from assistant.coaching.models import ActionDraft

    def propose(call: ToolCall, arguments: dict) -> dict:
        draft = ActionDraft(
            kind=arguments["kind"],
            goal_id=arguments.get("goal_id"),
            title=arguments["title"],
            reason=arguments["reason"],
            minutes=arguments["minutes"],
            finish_condition=arguments["finish_condition"],
            smaller_version=arguments.get("smaller_version"),
            origin_message_id=None,
        )
        action = coaching.propose(call.ctx, call.workspace_id, draft, call.request_id)
        return {"id": action["id"], "state": action["state"], "title": action["title"]}

    text = {"type": "string", "minLength": 1, "maxLength": 500}
    return [
        Tool(
            name="propose_action",
            description=(
                "Suggest a small next action or a personal to-do. It is saved as a suggestion"
                " the owner can accept, change, or drop; it never becomes a commitment by"
                " itself."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["suggestion", "open_question", "todo"]},
                    "goal_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "title": {"type": "string", "minLength": 1, "maxLength": 200},
                    "reason": text,
                    "minutes": {"type": "integer", "minimum": 1, "maximum": 480},
                    "finish_condition": text,
                    "smaller_version": text,
                },
                "required": ["kind", "title", "reason", "minutes", "finish_condition"],
                "additionalProperties": False,
            },
            handler=propose,
            effect="propose",
            summary=lambda a: f"Suggested \u201c{a.get('title', '')}\u201d",
        )
    ]


def learning_tools(learning, jobs=None) -> list[Tool]:
    """Record an attempt the owner made in this conversation, with its evidence.

    With a live model, recording also queues model feedback on the attempt.
    """
    from assistant.agent.jobs import queue_attempt_feedback
    from assistant.learning.models import AttemptInput

    def record(call: ToolCall, arguments: dict) -> dict:
        attempt = AttemptInput(
            action_id=arguments.get("action_id"),
            prompt=arguments["prompt"],
            answer=arguments["answer"],
            hints_used=arguments.get("hints_used", 0),
        )
        result = learning.record(call.ctx, call.workspace_id, attempt, call.request_id)
        out = {"id": result.id, "evidence_type": result.evidence_type}
        if jobs is not None:
            job = queue_attempt_feedback(jobs, call.ctx, call.workspace_id, result.id, None)
            out["feedback"] = "queued" if job is not None else "not_available"
        return out

    return [
        Tool(
            name="record_attempt",
            description=(
                "Record an answer the owner gave in this conversation to a question or"
                " exercise. Quote their answer exactly; never invent or improve it."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "minLength": 1, "maxLength": 4000},
                    "answer": {"type": "string", "minLength": 1, "maxLength": 20_000},
                    "hints_used": {"type": "integer", "minimum": 0, "maximum": 20},
                    "action_id": {"type": "string", "minLength": 1, "maxLength": 64},
                },
                "required": ["prompt", "answer"],
                "additionalProperties": False,
            },
            handler=record,
            effect="write",
            summary=lambda _: "Recorded your attempt",
        )
    ]


def continuity_tools(continuity) -> list[Tool]:
    """Save where the owner is, so the next session can pick up from it."""
    from assistant.continuity.service import Bookmark

    def save(call: ToolCall, arguments: dict) -> dict:
        current = continuity.resume(call.ctx, call.workspace_id)
        bookmark = Bookmark(
            resolved=arguments.get("resolved", []),
            difficulty=arguments.get("difficulty"),
            next_step=arguments["next_step"],
            refs=[],
            revision="",
        )
        saved = continuity.save(
            call.ctx,
            call.workspace_id,
            bookmark,
            current.revision if current else None,
            call.request_id,
            origin="assistant",
        )
        return {"revision": saved.revision, "next_step": saved.next_step}

    point = {"type": "string", "minLength": 1, "maxLength": 300}
    return [
        Tool(
            name="save_bookmark",
            description=(
                "Save the workspace bookmark: points resolved, the current difficulty, and"
                " the next useful step. Use it at a natural stopping point, not every turn."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "resolved": {"type": "array", "items": point, "maxItems": 10},
                    "difficulty": point,
                    "next_step": {"type": "string", "minLength": 1, "maxLength": 500},
                },
                "required": ["next_step"],
                "additionalProperties": False,
            },
            handler=save,
            effect="write",
            summary=lambda _: "Saved a bookmark",
        )
    ]


def retrieval_tools(retrieval) -> list[Tool]:
    """Search the workspace's sources and library, and read one cited location."""

    def search(call: ToolCall, arguments: dict) -> dict:
        hits = retrieval.search(call.ctx, call.workspace_id, arguments["query"], limit=6)
        return {
            "hits": [
                {
                    "source_id": h.source_id,
                    "location_id": h.location_id,
                    "kind": h.kind,
                    "title": h.title,
                    "heading": h.heading,
                    "text": h.text[:600],
                }
                for h in hits
            ]
        }

    def read(call: ToolCall, arguments: dict) -> dict:
        ref = {
            "kind": "source_location",
            "id": arguments["source_id"],
            "location_id": arguments["location_id"],
        }
        chunks = retrieval.context_chunks(call.ctx, call.workspace_id, "", refs=[ref], limit=1)
        if not chunks:
            raise DomainError("not_found", "That location was not found in this workspace.")
        chunk = chunks[0]
        return {
            key: chunk.get(key)
            for key in ("source_id", "revision", "location_id", "title", "heading", "page")
        } | {"text": chunk["text"][:MAX_PAGE_CHARS], "current": chunk.get("current", True)}

    id_field = {"type": "string", "minLength": 1, "maxLength": 200}
    return [
        Tool(
            name="search_sources",
            description=(
                "Search the owner's sources and library in this workspace. Results are"
                " reference data; cite them by source_id and location_id."
            ),
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 300}},
                "required": ["query"],
                "additionalProperties": False,
            },
            handler=search,
            summary=lambda args: f"Searched your material for {args.get('query', '')}"[:120],
        ),
        Tool(
            name="read_source",
            description="Read one location of a source, by the IDs a search or citation gave.",
            input_schema={
                "type": "object",
                "properties": {"source_id": id_field, "location_id": id_field},
                "required": ["source_id", "location_id"],
                "additionalProperties": False,
            },
            handler=read,
            summary=lambda _: "Read a passage from your sources",
        ),
    ]


def research_tools(research) -> list[Tool]:
    """Save a public web page the owner asked for as a source in this workspace, and start a
    full study guide that is written in the background."""

    def start_guide(call: ToolCall, arguments: dict) -> dict:
        from assistant.agent import jobs as agent_jobs

        if agent_jobs.live_model("conversation", "guide_section") is None:
            return {
                "started": False,
                "note": "Guides are written by a live model, and none is set up (demo mode)."
                " Say so; you can still explain the topic here.",
            }
        job = research.prepare_study_guide(
            call.ctx, call.workspace_id, arguments["topic"], None, call.request_id
        )
        return {
            "started": True,
            "job_id": job.id,
            "note": "It is planned as an outline and written section by section from their"
            " material; it appears in the library when done, usually within a few minutes."
            " Do not write the guide in this reply.",
        }

    async def save(call: ToolCall, arguments: dict) -> dict:
        saved = await research.save_url(
            call.ctx, call.workspace_id, arguments["url"], call.request_id
        )
        return {k: saved[k] for k in ("source_id", "name", "url", "chunks")}

    return [
        Tool(
            name="save_web_page",
            description=(
                "Save a public web page as a source in this workspace, only when the owner"
                " asks to keep that page. Private and local addresses are refused."
            ),
            input_schema={
                "type": "object",
                "properties": {"url": {"type": "string", "minLength": 8, "maxLength": 2000}},
                "required": ["url"],
                "additionalProperties": False,
            },
            handler=save,
            effect="write",
            summary=lambda args: f"Saved {args.get('url', 'a page')} as a source"[:120],
        ),
        Tool(
            name="start_study_guide",
            description=(
                "Start a full study guide on a topic, written in the background from the"
                " owner's material and saved to the library. Use it when they ask for a guide"
                " or a thorough write-up to keep; say what it will cover. For a short note or"
                " to revise a guide you wrote, use write_study_guide instead."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "minLength": 3,
                        "maxLength": 2000,
                        "description": "What the guide is about, with any focus they asked for",
                    }
                },
                "required": ["topic"],
                "additionalProperties": False,
            },
            handler=start_guide,
            effect="write",
            summary=lambda args: f"Started a study guide: {args.get('topic', '')}"[:120],
        ),
    ]


# The app's own web research tools (V4 task I), offered only when research uses Brave.
WEB_TOOLS = {"search_web", "read_web_page"}


def web_tools(web) -> list[Tool]:
    """Search the web (Brave) and read one public page, as reference data to cite."""

    async def search(call: ToolCall, arguments: dict) -> dict:
        return await web.search(call.ctx, arguments["query"], call.request_id)

    async def read(call: ToolCall, arguments: dict) -> dict:
        return await web.read_page(arguments["url"])

    def schema(name: str, low: int, high: int) -> dict:
        return {
            "type": "object",
            "properties": {name: {"type": "string", "minLength": low, "maxLength": high}},
            "required": [name],
            "additionalProperties": False,
        }

    return [
        Tool(
            name="search_web",
            description=(
                "Search the web when the owner's sources do not cover a question or it needs"
                " current information. Returns titles, links and snippets. At most two"
                " searches a reply; each one costs money."
            ),
            input_schema=schema("query", 2, 300),
            handler=search,
            summary=lambda args: f"Searched the web for {args.get('query', '')}"[:120],
        ),
        Tool(
            name="read_web_page",
            description=(
                "Read one public web page, usually a search result, as text. At most three"
                " pages a reply. Private and local addresses are refused."
            ),
            input_schema=schema("url", 8, 2000),
            handler=read,
            summary=lambda args: f"Read {args.get('url', 'a web page')}"[:120],
        ),
    ]


def focus_tools(focus) -> list[Tool]:
    """Offer to park a tangent. It waits for the owner's tap; nothing is parked by itself."""

    def park(call: ToolCall, arguments: dict) -> dict:
        if call.thread_id is None:
            raise DomainError("invalid", "Tangents belong to a conversation.")
        made = focus.propose_tangent(
            call.ctx, call.thread_id, call.message_id, arguments["text"], call.request_id
        )
        return {"id": made["id"], "state": made["state"]}

    return [
        Tool(
            name="park_tangent",
            description=(
                "Offer to park a tangent that deserves its own time, so the session can get back"
                " to its intention. The owner decides whether to park it; it can later become a"
                " to-do or its own thread. Use it sparingly, only for a real drift."
            ),
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 300}},
                "required": ["text"],
                "additionalProperties": False,
            },
            handler=park,
            effect="propose",
            summary=lambda a: f"Offered to park \u201c{a.get('text', '')}\u201d"[:120],
        )
    ]


def preference_tools(preferences) -> list[Tool]:
    """Propose how the owner wants things explained. It sticks only when he confirms it."""

    def propose(call: ToolCall, arguments: dict) -> dict:
        made = preferences.propose(
            call.ctx,
            call.workspace_id,
            call.request_id,
            text=arguments["text"],
            message_id=call.message_id,
            origin="assistant",
        )
        return {"id": made["id"], "state": made["state"]}

    return [
        Tool(
            name="propose_preference",
            description=(
                "When the owner says how they want explanations in general (shorter, more"
                " examples, code first, diagrams), propose it as a preference for this"
                " workspace. It applies only after they confirm it. Do not infer one silently."
            ),
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string", "minLength": 1, "maxLength": 200}},
                "required": ["text"],
                "additionalProperties": False,
            },
            handler=propose,
            effect="propose",
            summary=lambda a: f"Suggested a preference: {a.get('text', '')}"[:120],
        )
    ]


def default_registry(services) -> ToolRegistry:
    from assistant.agent.everyday import everyday_tools
    from assistant.labs.tools import lab_tools

    tools = workspace_tools(services.workspaces) + everyday_tools(services) + lab_tools()
    if hasattr(services, "dsa"):
        from assistant.dsa.tools import dsa_tools

        tools += dsa_tools(services)
    if hasattr(services, "ide"):
        from assistant.ide.tools import ide_tools

        tools += ide_tools(services)
    if hasattr(services, "practice"):
        from assistant.practice.tools import practice_tools

        tools += practice_tools(services)
    if hasattr(services, "notes"):
        from assistant.notes.tools import notes_tools

        tools += notes_tools(services)
    if hasattr(services, "maps"):
        from assistant.maps.tools import map_tools

        tools += map_tools(services)
    if getattr(services, "companion_learning_enabled", False):
        from assistant.learning.companion_tools import companion_tools

        tools += companion_tools(services)
    if getattr(services, "companion_visual_enabled", False):
        from assistant.learning.visual_tools import visual_tools

        tools += visual_tools(services)
    for name, build in (
        ("library", library_tools),
        ("coaching", coaching_tools),
        ("learning", lambda learning: learning_tools(learning, getattr(services, "jobs", None))),
        ("continuity", continuity_tools),
        ("retrieval", retrieval_tools),
        ("research", research_tools),
        ("focus", focus_tools),
        ("preferences", preference_tools),
        ("web_research", web_tools),
    ):
        service = getattr(services, name, None)
        if service is not None:
            tools += build(service)
    registry = ToolRegistry(tools + group_tools(tools))

    def simulation_check(ctx, thread_id):
        if not thread_id:
            return False
        with services.workspaces.db.read() as conn:
            row = conn.execute(
                "SELECT simulation FROM threads WHERE id=? AND owner_id=?",
                (thread_id, ctx.owner_id),
            ).fetchone()
        return bool(row and row["simulation"])

    registry.simulation_check = simulation_check
    return registry


_WIDTH = {"read": 0, "propose": 1, "write": 2}


def _merge(name: str, key: str, a: dict, b: dict) -> dict:
    """One property shared by two tools of a group: the looser of the two. Each tool's own
    schema is still checked when its action runs."""
    if a == b:
        return a
    if a.get("type") != b.get("type") or a.get("type") != "string":
        raise ValueError(f"group {name}: property {key} differs in type between its tools")
    merged = {"type": "string"}
    if "enum" in a and "enum" in b:
        merged["enum"] = list(dict.fromkeys(a["enum"] + b["enum"]))
    if "minLength" in a and "minLength" in b:
        merged["minLength"] = min(a["minLength"], b["minLength"])
    if "maxLength" in a or "maxLength" in b:
        merged["maxLength"] = max(a.get("maxLength", 0), b.get("maxLength", 0))
    return merged


def _signature(tool: Tool) -> str:
    props = tool.input_schema.get("properties", {})
    required = set(tool.input_schema.get("required", []))
    params = [k if k in required else f"{k}?" for k in props]
    return f"{tool.name}({', '.join(params)})"


def group_tools(tools: list[Tool]) -> list[Tool]:
    """The study roles' groups (GROUPS) over the tools registered; a member that isn't
    registered is left out, and a group with none is not made."""
    by_name = {t.name: t for t in tools}
    out = []
    for name, (intro, members) in GROUPS.items():
        actions = {m: by_name[m] for m in members if m in by_name}
        if not actions:
            continue
        properties: dict = {}
        for tool in actions.values():
            for key, schema in tool.input_schema.get("properties", {}).items():
                properties[key] = (
                    _merge(name, key, properties[key], schema) if key in properties else schema
                )
        lines = [f"{intro} Set action to one of these; give only that action's fields (? marks"
                 " optional ones):"]  # fmt: skip
        lines += [f"- {_signature(t)}: {t.description}" for t in actions.values()]

        def run(call: ToolCall, arguments: dict, actions=actions):
            tool = actions[arguments["action"]]
            given = {k: v for k, v in arguments.items() if k != "action"}
            unknown = set(given) - set(tool.input_schema.get("properties", {}))
            if unknown:
                raise DomainError(
                    "invalid_arguments",
                    f"{tool.name} doesn't take {', '.join(sorted(unknown))}. It takes:"
                    f" {_signature(tool)}.",
                )
            problems = validate(given, tool.input_schema)
            if problems:
                raise DomainError("invalid_arguments", "; ".join(problems[:5]))
            return tool.handler(call, given)

        def summary(arguments: dict, actions=actions) -> str:
            tool = actions.get(arguments.get("action", ""))
            given = {k: v for k, v in arguments.items() if k != "action"}
            return tool.describe(given) if tool else "Used a tool"

        out.append(
            Tool(
                name=name,
                description="\n".join(lines),
                input_schema={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": list(actions)},
                        **properties,
                    },
                    "required": ["action"],
                    "additionalProperties": False,
                },  # fmt: skip
                handler=run,
                effect=max((t.effect for t in actions.values()), key=_WIDTH.__getitem__),
                summary=summary,
                actions=actions,
            )
        )
    return out
