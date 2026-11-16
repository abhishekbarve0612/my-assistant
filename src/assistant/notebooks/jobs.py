"""Notebook model work proposes patches and never writes the owner's page."""

import json

from assistant.agent import jobs as agent_jobs
from assistant.agent.contracts import ModelMessage
from assistant.agent.policies import policy
from assistant.agent.structured import run_policy
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, register
from assistant.library.blobs import BlobStore
from assistant.notebooks.context import writing_context
from assistant.notebooks.patches import apply_patch_set
from assistant.notes.workspace import validate_sources
from assistant.usage.service import BudgetService
from assistant.workspaces.service import SettingsService


async def run(job, runtime):
    db, clock = runtime.service.db, runtime.service.clock
    blobs = BlobStore(db.path.parent / "blobs")
    document = json.loads(blobs.read(job.payload["snapshot_digest"]))
    with db.read() as conn:
        validate_sources(conn, job.ctx, job.workspace_id, job.payload["sources"])
        excerpts = []
        for sid, rev in job.payload["sources"].items():
            rows = conn.execute(
                (
                    "SELECT text,location_id FROM source_chunks WHERE source_id=? AND "
                    "revision_id=? ORDER BY ordinal"
                ),
                (sid, rev),
            ).fetchall()
            excerpts.append(
                {
                    "source_id": sid,
                    "revision": rev,
                    "excerpt": "\n".join(r["text"] for r in rows)[:4000],
                }
            )
    pol = policy("notebook_assist", SettingsService(db, clock).get(job.ctx))
    model = agent_jobs.live_model(pol.tier, pol.name)
    if model is None:
        return {
            "summary": "No live model is configured. Your writing has not been reviewed.",
            "coverage": "Demo mode; no factual review.",
            "patches": [],
        }
    result = await run_policy(
        job.ctx,
        pol,
        pol.request(
            [
                ModelMessage.text(
                    "user",
                    json.dumps(
                        {
                            "action": job.payload["command"]["action"],
                            "scope": job.payload["command"]["scope"],
                            "selection": job.payload["command"].get("selection"),
                            "instruction": job.payload["command"].get("instruction", ""),
                            "document": writing_context(document, job.payload["command"]),
                            "sources": excerpts,
                        },
                        ensure_ascii=False,
                    ),
                )
            ],
            attribution={"job_id": job.id, "workspace_id": job.workspace_id},
        ),
        model,
        budgets=BudgetService(db, clock),
        study_session_id=job.study_session_id,
        request_id=f"{job.id}:assist",
        on_dispatch=runtime.mark_dispatch,
    )
    data = result.data
    if len({p["id"] for p in data["patches"]}) != len(data["patches"]):
        raise DomainError("invalid", "Suggestion identities must be unique.")
    for patch in data["patches"]:
        if any(sid not in job.payload["sources"] for sid in patch.get("source_ids", [])):
            raise DomainError("invalid", "A suggestion cited a source it was not given.")
        apply_patch_set(document, [patch], [patch["id"]])
        selection = job.payload["command"].get("selection")
        if selection and (
            patch["block_id"] not in selection["block_ids"]
            or patch["start"] < selection["start"]
            or patch["end"] > selection["end"]
        ):
            raise DomainError("invalid", "The suggestion exceeded your selected passage.")
    return data


def publish(job, result):
    def change(conn):
        validate_sources(conn, job.ctx, job.workspace_id, job.payload["sources"])
        node = conn.execute(
            "SELECT trashed_at FROM library_nodes WHERE id=? AND owner_id=?",
            (job.payload["page_id"], job.owner_id),
        ).fetchone()
        if not node or node["trashed_at"]:
            raise DomainError("not_found", "The page was removed.")
        blobs = BlobStore(
            __import__("pathlib").Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent
            / "blobs"
        )
        digest = blobs.put(json.dumps(result, ensure_ascii=False).encode())
        conn.execute(
            (
                "UPDATE notebook_assistance SET "
                "result_blob_digest=?,state='ready',coverage_json=? WHERE id=?"
            ),
            (digest, json.dumps({"text": result["coverage"]}), job.id),
        )

    return change


register("notebook_assist", Handler(run=run, publish=publish))
