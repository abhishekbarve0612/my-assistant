"""Saving public pages as sources, and preparing study guides in the background.

A saved URL is fetched by PublicFetcher (public addresses only) and ingested like any other
source, with its URL kept as the origin. A study guide is prepared by a job. A new guide is
planned as an outline (guide_outline) and written one section at a time (guide_section),
each section from the material that matches it, so a guide can be long and still grounded.
A revision, a research brief, or a no-rush guide is one study_guide call instead. Either way
the guide is written from the owner's material (and, for a research brief, the provider's web
search and fetch), and only citations that resolve to the owner's sources are listed as
sources. Revising an existing guide carries the note revision it was asked against; if the
owner changed the guide meanwhile, or cancelled the job, the guide is left as it is.
"""

from __future__ import annotations

import dataclasses
import html
import re
from urllib.parse import urlsplit

from assistant.agent import jobs as agent_jobs
from assistant.core.clock import stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.jobs.handlers import Handler, JobRuntime, register
from assistant.jobs.service import Job, JobService, queue_in
from assistant.library.blobs import BlobStore
from assistant.library.service import LibraryService
from assistant.research.fetch import PublicFetcher
from assistant.retrieval.service import RetrievalService
from assistant.sources.service import SourceService, extract
from assistant.sources.web import page_metadata

PREPARE_STUDY_GUIDE = "prepare_study_guide"
STAGED = "_staged"  # run hands the staged guide to publish; never stored
MAX_PROMPT = 2_000
# The outline sees the best few chunks; each section retrieves its own.
OUTLINE_CHUNKS = 6
# A page whose HTML is large but whose readable text is tiny is a script shell (a Google Doc,
# a sign-in wall, an app that draws itself): saving it would keep nothing worth reading.
SHELL_TEXT_CHARS = 400
SHELL_PAGE_BYTES = 20_000
_GOOGLE_DOC = re.compile(r"^https://docs\.google\.com/document/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,})")


def _refuse_script_shells(page) -> None:
    if page.kind != "html" or len(page.data) < SHELL_PAGE_BYTES:
        return
    try:
        readable = sum(len(chunk.text) for chunk in extract(page.kind, page.data, web=True))
    except DomainError:
        return  # ingest gives the proper refusal
    if readable < SHELL_TEXT_CHARS:
        raise DomainError(
            "fetch_no_text",
            "That page has almost no readable text: it probably needs a sign-in or draws"
            " itself with scripts. Capture it with the browser extension, or save it as a PDF"
            " or web page and upload the file.",
        )


class ResearchService:
    def __init__(
        self,
        sources: SourceService,
        jobs: JobService,
        fetcher: PublicFetcher | None = None,
    ) -> None:
        self.sources = sources
        self.jobs = jobs
        self.fetcher = fetcher or PublicFetcher()

    async def save_url(
        self, ctx: OwnerContext, workspace_id: str, url: str, request_id: str
    ) -> dict:
        doc = _GOOGLE_DOC.match(url.strip()) if isinstance(url, str) else None
        if doc is None:
            page = await self.fetcher.fetch(url)
        else:
            # The editor page is a script shell; the export link returns the document itself.
            export = f"https://docs.google.com/document/d/{doc.group(1)}/export?format=html"
            page = await self.fetcher.fetch(export)
            if urlsplit(page.origin["final_url"]).hostname == "accounts.google.com":
                raise DomainError(
                    "fetch_private",
                    "That Google Doc isn't shared publicly. In Google Docs choose Share, then"
                    " Anyone with the link, or download it as a web page and upload the file.",
                )
            page = dataclasses.replace(page, origin={**page.origin, "url": url})
        _refuse_script_shells(page)
        if page.kind == "html":
            # Author, date, site and canonical link, where the page says; the URL stays ours.
            found = {k: v for k, v in page_metadata(page.data).items() if k != "title"}
            page = dataclasses.replace(page, origin={**page.origin, **found})
        result = self.sources.ingest(ctx, workspace_id, page, request_id)
        return {
            "source_id": result.source_id,
            "revision": result.revision,
            "changed": result.changed,
            "chunks": result.chunks,
            "similar_to": result.similar_to,
            "name": page.name,
            "url": page.origin["final_url"],
        }

    def prepare_study_guide(
        self,
        ctx: OwnerContext,
        workspace_id: str,
        prompt: str,
        input_revision: str | None,
        request_id: str,
        *,
        note_id: str | None = None,
        research: bool = False,
        no_rush: bool = False,
    ) -> Job:
        """Queue a study guide (or, with `research`, a web research brief).

        With `note_id`, the job revises that guide and `input_revision` is the note revision
        the owner asked against; otherwise it creates a new guide. With `no_rush`, the model
        call goes through the batch API: cheaper, and usually ready within hours.
        """
        prompt = " ".join((prompt or "").split())
        if not prompt or len(prompt) > MAX_PROMPT:
            raise DomainError("invalid", f"Say what the guide is about in {MAX_PROMPT} characters.")
        if note_id is not None and input_revision is None:
            raise DomainError("invalid", "Revising a guide needs the revision you saw.")
        return self.jobs.enqueue(
            ctx,
            workspace_id,
            PREPARE_STUDY_GUIDE,
            {
                "prompt": prompt,
                "note_id": note_id,
                "research": bool(research),
                **({"no_rush": True} if no_rush else {}),
            },
            request_id,
            input_revision=input_revision,
        )


def render(data: dict, chunks: list[dict], research: bool) -> str:
    """The guide's HTML with its verified sources listed after it."""
    by_key = {(c["source_id"], c["location_id"]): c for c in chunks}
    items, seen = [], set()
    for citation in data["citations"]:
        key = (citation["source_id"], citation["location_id"])
        chunk = by_key.get(key)
        if chunk is None or key in seen:
            continue
        seen.add(key)
        label = (
            " · ".join(part for part in (chunk.get("title"), chunk.get("heading")) if part)
            or "Source"
        )
        href = chunk.get("href")
        text = html.escape(label)
        items.append(
            f'<li><a href="{html.escape(href)}">{text}</a></li>' if href else f"<li>{text}</li>"
        )
    note = "general knowledge and web research" if research else "general knowledge"
    footer = [
        f"<p><em>Parts of this guide come from {note}; only the sources listed below"
        " were checked against your material.</em></p>"
    ]
    if items:
        footer.append("<h2>Sources</h2><ul>" + "".join(items) + "</ul>")
    return data["html"] + "\n" + "\n".join(footer)


async def _run_prepare(job: Job, runtime: JobRuntime) -> dict:
    db, clock = runtime.service.db, runtime.service.clock
    data_dir = agent_jobs.data_dir()
    if agent_jobs.live_model("conversation") is None or data_dir is None:
        return agent_jobs.SKIPPED
    ctx, workspace_id, payload = job.ctx, job.workspace_id, job.payload
    library = LibraryService(db, clock, BlobStore(data_dir / "blobs"))
    current = None
    if payload["note_id"]:
        current = library.get_note(ctx, payload["note_id"])
        if current["kind"] != "study_guide":
            raise DomainError("invalid", "Only study guides are revised by the assistant.")
        if current["current_revision"] != job.input_revision:
            raise DomainError("stale_revision", "The guide changed since this was asked.")
    try:
        chunks = RetrievalService(db, clock).context_chunks(ctx, workspace_id, payload["prompt"])
    except DomainError:
        chunks = []
    if current is None and not payload["research"] and not payload.get("no_rush"):
        written = await _write_in_sections(job, runtime, chunks)
        if written is None:
            return agent_jobs.SKIPPED
        if written == "cancelled":
            return {"skipped": "cancelled"}
        data, chunks = written
        return _stage(job, runtime, library, None, data, chunks)
    message = f"Write a study guide about: {payload['prompt']}"
    if current is not None:
        message += (
            "\n\nRevise this existing guide rather than starting over:\n"
            + current["content"][:20_000]
        )
    result = await agent_jobs.call_policy(
        job,
        runtime,
        "study_guide",
        message,
        inputs={"citable": [(c["source_id"], c["location_id"]) for c in chunks]},
        volatile=agent_jobs.material(chunks),
        research=payload["research"],
    )
    if result is None:
        return agent_jobs.SKIPPED
    return _stage(job, runtime, library, current, result.data, chunks)


def _stage(job: Job, runtime: JobRuntime, library, current, data: dict, chunks) -> dict:
    payload = job.payload
    page = render(data, chunks, payload["research"])
    # A cancel that arrived while the model was writing wins: nothing is saved.
    if runtime.service.get(job.ctx, job.id).state == "cancelled":
        return {"skipped": "cancelled"}
    if current is not None:
        operation = {
            "type": "edit_note",
            "note_id": payload["note_id"],
            "expected_note_revision": job.input_revision,
            "title": data["title"],
            "html": page,
        }
    else:
        operation = {
            "type": "create_note",
            "kind": "study_guide",
            "parent_id": None,
            "title": data["title"],
            "html": page,
        }
    # The guide is saved in the job's publish step, so a cancel or a newer edit that lands
    # before the job finishes keeps it out of the library.
    return {
        "citations": len(data["citations"]),
        **({"sections": data["sections"]} if "sections" in data else {}),
        STAGED: (library.prepare(operation), library, stamp(runtime.service.clock.now())),
    }


async def _write_in_sections(job: Job, runtime: JobRuntime, chunks: list[dict]):
    """A new guide planned as an outline, then written one section at a time, each from the
    material that matches that section. Returns (guide data, every chunk shown), None in
    demo mode, or "cancelled" when the owner cancelled between sections."""
    ctx, workspace_id, topic = job.ctx, job.workspace_id, job.payload["prompt"]
    outline = await agent_jobs.call_policy(
        job,
        runtime,
        "guide_outline",
        f"Plan a study guide about: {topic}",
        volatile=agent_jobs.material(chunks[:OUTLINE_CHUNKS]),
    )
    if outline is None:
        return None
    title, sections = outline.data["title"], outline.data["sections"]
    plan = "\n".join(f"{i}. {s['heading']}: {s['covers']}" for i, s in enumerate(sections, start=1))
    shown = {(c["source_id"], c["location_id"]): c for c in chunks}
    parts, citations = [], []
    for i, section in enumerate(sections, start=1):
        if runtime.service.get(ctx, job.id).state == "cancelled":
            return "cancelled"
        query = f"{topic} {section['heading']} {section['covers']}"
        try:
            found = RetrievalService(runtime.service.db, runtime.service.clock).context_chunks(
                ctx, workspace_id, query
            )
        except DomainError:
            found = []
        written = await agent_jobs.call_policy(
            job,
            runtime,
            "guide_section",
            f"Guide: {title} (about: {topic})\n\nOutline:\n{plan}\n\n"
            f"Write section {i}: {section['heading']}.",
            inputs={"citable": [(c["source_id"], c["location_id"]) for c in found]},
            volatile=agent_jobs.material(found),
            name_suffix=str(i),
        )
        if written is None:
            return None
        for c in found:
            shown.setdefault((c["source_id"], c["location_id"]), c)
        citations += written.data["citations"]
        parts.append(f"<h2>{html.escape(section['heading'])}</h2>\n{written.data['html']}")
    data = {
        "title": title,
        "html": "\n".join(parts),
        "citations": citations,
        "sections": len(sections),
    }
    return data, list(shown.values())


def _publish_prepare(job: Job, result: dict):
    staged, library, now = result.pop(STAGED, (None, None, None))

    def publish(conn) -> None:
        if staged is None:
            return  # skipped: nothing to save
        saved = library.apply_in(
            conn, job.ctx, job.workspace_id, staged, f"job:{job.id}:guide", None, actor="assistant"
        )
        result.update(note_id=saved.id, note_revision=saved.note_revision, href=saved.href)
        if job.payload["note_id"] is None:
            # A new guide comes with recall questions from it, proposed for the owner's OK.
            note = {"kind": "study_guide", "id": saved.id, "revision": saved.note_revision}
            result["recall_job_id"] = queue_in(
                conn,
                job.ctx,
                now,
                job.workspace_id,
                agent_jobs.RECALL_PROPOSALS,
                {"note": note},
                f"job:{job.id}:recall",
                study_session_id=job.study_session_id,
            )

    return publish


def _revision_of_prepare(job: Job):
    note_id = job.payload["note_id"]
    if note_id is None:
        return None
    return LibraryService.note_revision_reader(note_id)


register(
    PREPARE_STUDY_GUIDE,
    Handler(run=_run_prepare, publish=_publish_prepare, revision_of=_revision_of_prepare),
)
