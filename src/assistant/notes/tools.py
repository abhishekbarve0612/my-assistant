"""make_notes: the assistant makes a teacher's note from the owner's sources or from links."""

from __future__ import annotations

from assistant.core.contracts import DomainError

MAX_LINKS = 5


def notes_tools(services) -> list:
    from assistant.agent import jobs as agent_jobs
    from assistant.agent.tools import Tool, ToolCall

    async def make(call: ToolCall, arguments: dict) -> dict:
        source_ids = list(arguments.get("source_ids") or [])
        saved, failed = [], []
        research = getattr(services, "research", None)
        for n, url in enumerate((arguments.get("urls") or [])[:MAX_LINKS]):
            if research is None:
                failed.append({"url": url, "reason": "saving pages is not available"})
                continue
            try:
                page = await research.save_url(
                    call.ctx, call.workspace_id, url, f"{call.request_id}:url:{n}"
                )
            except DomainError as exc:
                failed.append({"url": url, "reason": exc.message})
                continue
            saved.append({"url": url, "source_id": page["source_id"], "name": page["name"]})
            source_ids.append(page["source_id"])
        if not source_ids:
            return {"started": False, "failed": failed, "note": "No source could be read."}
        job = services.notes.make(
            call.ctx,
            call.workspace_id,
            source_ids,
            call.request_id,
            focus=arguments.get("focus") or "",
            length=arguments.get("length") or "standard",
        )
        live = agent_jobs.live_model("conversation", "notes_section") is not None
        return {
            "started": True,
            "job_id": job.id,
            "saved": saved,
            "failed": failed,
            "note": (
                "The note is read point by point and written in the background, with your"
                " highlights, stickies, sketches and checks; it lands in the library."
                if live
                else "No live model is set up (demo mode), so the note is made from the"
                " sources' own sentences. Say so."
            ),
        }

    return [
        Tool(
            name="make_notes",
            description=(
                "Make a study note from sources, as a teacher who read them in full: key"
                " points marked, traps flagged, sketches, worked examples, checks and"
                " flashcards, every point quoted from the source. Use it when the owner asks"
                " for notes on an article, document or several links. Give source_ids from"
                " search_sources, or public urls to save first (up to five)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "source_ids": {
                        "type": "array",
                        "items": {"type": "string", "minLength": 1, "maxLength": 100},
                        "maxItems": 8,
                    },
                    "urls": {
                        "type": "array",
                        "items": {"type": "string", "minLength": 8, "maxLength": 2000},
                        "maxItems": MAX_LINKS,
                    },
                    "focus": {
                        "type": "string",
                        "maxLength": 500,
                        "description": "What the owner wants from it, e.g. for interviews",
                    },
                    "length": {"type": "string", "enum": ["short", "standard", "deep"]},
                },
                "additionalProperties": False,
            },
            handler=make,
            effect="write",
            summary=lambda a: (
                "Started notes from "
                + (f"{len(a.get('urls') or [])} link(s)" if a.get("urls") else "your sources")
            ),
        )
    ]
