"""Read-only chat tools over a linked editor folder.

They are offered only on a turn whose thread has a linked folder it may see (agent/loop.py
hides them otherwise), and each call checks the link again, so a folder paused mid-turn stops
being read. They read what the app was sent; nothing reaches the disk or the editor.
"""

from __future__ import annotations

from assistant.core.contracts import DomainError
from assistant.ide import files as F

IDE_TOOLS = frozenset({"ide_files", "ide_read_file", "ide_diff"})
MAX_READ_LINES = 400
MAX_DIFF_CHARS = 12_000


def ide_tools(services) -> list:
    from assistant.agent.tools import Tool, ToolCall

    ide = services.ide

    def linked(call: ToolCall):
        row = ide.for_thread(call.ctx, call.thread_id)
        if row is None or not row["revealed"]:
            raise DomainError("not_found", "This chat has no editor folder it can read now.")
        return row

    def ide_files(call: ToolCall, arguments: dict) -> dict:
        import json

        row = linked(call)
        with ide.db.read() as conn:
            listing = ide.tree(conn, row["id"])
        return {
            "folder": row["label"],
            "files": [{"path": f["path"], "bytes": f["size"]} for f in listing[:300]],
            "more": max(len(listing) - 300, 0),
            "open_file": row["active_path"],
            "cursor_line": row["active_line"],
            "problems": json.loads(row["problems_json"])[:20],
        }

    def ide_read_file(call: ToolCall, arguments: dict) -> dict:
        row = linked(call)
        with ide.db.read() as conn:
            found = ide.text(conn, row["id"], arguments["path"])
        if found is None:
            return {"found": False, "note": "That file isn't in the linked folder (or is unsaved)."}
        text, _ = found
        total = len(text.splitlines())
        start = max(1, arguments.get("start_line", 1))
        end = min(total, arguments.get("end_line", start + MAX_READ_LINES - 1))
        end = min(end, start + MAX_READ_LINES - 1)
        return {
            "found": True,
            "path": F.clean_path(arguments["path"]),
            "lines": f"{start}-{end} of {total}",
            "text": F.numbered(text, start, end),
        }

    def ide_diff(call: ToolCall, arguments: dict) -> dict:
        row = linked(call)
        with ide.db.read() as conn:
            diff = ide.diff(
                conn, row["id"], arguments.get("since", "last_check"), arguments.get("path")
            )
        cut = len(diff) > MAX_DIFF_CHARS
        return {"diff": diff[:MAX_DIFF_CHARS] or "(no changes)", "cut": cut}

    def schema(properties: dict, required: list[str]) -> dict:
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    path = {"type": "string", "minLength": 1, "maxLength": F.MAX_PATH}
    return [
        Tool(
            name="ide_files",
            description=(
                "The linked editor folder: its files, the file he has open and his cursor"
                " line, and the editor's current errors and warnings. Read only."
            ),
            input_schema=schema({}, []),
            handler=ide_files,
            summary=lambda a: "Looked at your editor folder",
        ),
        Tool(
            name="ide_read_file",
            description=(
                "Read a file from the linked editor folder, with line numbers (up to 400"
                " lines; give start_line and end_line for a part). Read only: point him to"
                " lines, never rewrite his code for him."
            ),
            input_schema=schema(
                {
                    "path": path,
                    "start_line": {"type": "integer", "minimum": 1},
                    "end_line": {"type": "integer", "minimum": 1},
                },
                ["path"],
            ),
            handler=ide_read_file,
            summary=lambda a: f"Read {a.get('path', 'a file')} in your editor",
        ),
        Tool(
            name="ide_diff",
            description=(
                "What changed in the linked folder (or one file) since his last check, or"
                " since he linked it, as a unified diff."
            ),
            input_schema=schema(
                {"since": {"type": "string", "enum": ["last_check", "link"]}, "path": path},
                [],
            ),
            handler=ide_diff,
            summary=lambda a: "Looked at what changed in your editor",
        ),
    ]
