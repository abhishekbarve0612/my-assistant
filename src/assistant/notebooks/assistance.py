"""Explicit assistance snapshots and owner decisions, isolated from assessment."""

import json
import uuid

from assistant.continuity.service import ContinuityService
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.jobs.service import queue_in
from assistant.notebooks.context import writing_context
from assistant.notebooks.document import canonical_bytes, document_hash
from assistant.notebooks.patches import apply_patch_set
from assistant.notebooks.service import NotebookService, derived_request_id
from assistant.notes.workspace import validate_sources


class NotebookAssistance:
    def __init__(self, db, clock, library, jobs):
        self.db, self.clock, self.library, self.jobs = db, clock, library, jobs
        self.notebooks = NotebookService(db, clock, library)

    def estimate(self, ctx, page_id, command):
        from assistant.agent import jobs as agent_jobs
        from assistant.agent.contracts import ModelMessage
        from assistant.agent.policies import policy
        from assistant.agent.structured import upper_bound_microusd

        state = self.notebooks.get(ctx, page_id)
        context = writing_context(state["document"], command)
        pol = policy("notebook_assist")
        model = agent_jobs.live_model(pol.tier, pol.name)
        bound = None
        if model is not None and model.capabilities.paid:
            # Reserve a conservative context envelope including six bounded source excerpts.
            request = pol.request([ModelMessage.text("user", json.dumps(context) + "x" * 26000)])
            try:
                bound = upper_bound_microusd(model.model, request) / 1000000
            except DomainError:
                pass
        return {
            "upper_bound_usd": bound,
            "live": model is not None,
            "model": model.model if model else None,
            "characters": sum(len(b["text"]) for b in context["blocks"]),
            "source_excerpt_limit": 6,
            "source_char_limit": 4000,
        }

    def request(self, ctx, page_id, command):
        with self.db.read() as conn:
            prior = conn.execute(
                "SELECT id FROM jobs WHERE owner_id=? AND request_id=?",
                (ctx.owner_id, command["request_id"]),
            ).fetchone()
        if prior:
            job = self.jobs.get(ctx, prior[0])
            if job.payload.get("command") != command or job.payload.get("page_id") != page_id:
                raise DomainError("request_id_conflict", "This request belongs to another action.")
            return job
        state = self.notebooks.get(ctx, page_id)
        if (
            state["read_only"]
            or state["note_revision"] != command["note_revision"]
            or state["document_hash"] != command["document_hash"]
        ):
            raise DomainError("stale_revision", "Save this version before requesting help.")
        if command["action"] not in {"clean", "organize", "check", "expand"}:
            raise DomainError("invalid", "Choose a supported writing action.")
        if command["scope"] not in {"selection", "page"} or (
            command["scope"] == "selection" and not command.get("selection")
        ):
            raise DomainError("invalid", "Select a passage or choose the whole page explicitly.")
        writing_context(state["document"], command)
        sources = {
            s["source_id"]: s["revision"]
            for s in state["document"]["sources"]
            if s.get("source_id")
        }
        if len(sources) > 6:
            raise DomainError(
                "too_large", "Choose no more than six source excerpts for assistance."
            )
        if command["action"] == "check" and not sources:
            raise DomainError(
                "invalid",
                (
                    "Attach readable source material before checking. A reference link "
                    "alone has not been read."
                ),
            )
        session = ContinuityService(self.db, self.clock, jobs=self.jobs).note_use(
            ctx, state["workspace_id"]
        )
        digest = self.library.blobs.put(canonical_bytes(state["document"]))
        with self.db.write() as conn:
            validate_sources(conn, ctx, state["workspace_id"], sources)
            latest = self.notebooks.get_in(conn, ctx, page_id)
            if latest["note_revision"] != state["note_revision"]:
                raise DomainError("stale_revision", "The page changed before this request.")
            payload = {
                "page_id": page_id,
                "command": command,
                "snapshot_digest": digest,
                "sources": sources,
            }
            jid = queue_in(
                conn,
                ctx,
                self.clock.now().isoformat(),
                state["workspace_id"],
                "notebook_assist",
                payload,
                command["request_id"],
                study_session_id=session,
            )
            conn.execute(
                (
                    "INSERT INTO notebook_assistance "
                    "(id,owner_id,workspace_id,page_id,note_revision,action,snapshot_blob_digest,target_json,source_manifest_json,state,residual_hash,created_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,'queued',?,?)"
                ),
                (
                    jid,
                    ctx.owner_id,
                    state["workspace_id"],
                    page_id,
                    state["note_revision"],
                    command["action"],
                    digest,
                    json.dumps(command.get("selection")),
                    json.dumps(sources),
                    state["document_hash"],
                    self.clock.now().isoformat(),
                ),
            )
        return self.jobs.get(ctx, jid)

    def get(self, ctx, aid):
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM notebook_assistance WHERE id=? AND owner_id=?", (aid, ctx.owner_id)
            ).fetchone()
            if not row:
                raise DomainError("not_found", "That suggestion was not found.")
            current = self.notebooks.get_in(conn, ctx, row["page_id"])
            available = True
            try:
                validate_sources(
                    conn, ctx, row["workspace_id"], json.loads(row["source_manifest_json"])
                )
            except DomainError:
                available = False
            result = (
                json.loads(self.library.blobs.read(row["result_blob_digest"]))
                if row["result_blob_digest"] and available
                else None
            )
            return {
                "id": aid,
                "page_id": row["page_id"],
                "action": row["action"],
                "state": row["state"] if available else "unavailable",
                "revision": row["revision"],
                "accepted_ids": json.loads(row["accepted_json"]),
                "dismissed_ids": json.loads(row["dismissed_json"]),
                "stale": current["document_hash"] != row["residual_hash"] or current["read_only"],
                "result": result,
                "job": {
                    k: v
                    for k, v in self.jobs.get(ctx, aid).to_json().items()
                    if k not in {"result", "error"}
                }
                if self._job_exists(conn, aid)
                else None,
            }

    def _job_exists(self, conn, aid):
        return conn.execute("SELECT 1 FROM jobs WHERE id=?", (aid,)).fetchone() is not None

    def list(self, ctx, pid):
        self.notebooks.get(ctx, pid)
        with self.db.read() as conn:
            ids = [
                r[0]
                for r in conn.execute(
                    (
                        "SELECT id FROM notebook_assistance WHERE owner_id=? AND page_id=? "
                        "ORDER BY created_at DESC"
                    ),
                    (ctx.owner_id, pid),
                )
            ]
        return [self.get(ctx, x) for x in ids]

    def decide(self, ctx, aid, command):
        from assistant.core.receipts import payload_hash

        with self.db.read() as conn:
            receipt = conn.execute(
                (
                    "SELECT payload_hash,result_json FROM operation_receipts WHERE "
                    "owner_id=? AND request_id=?"
                ),
                (ctx.owner_id, command["request_id"]),
            ).fetchone()
            if receipt:
                if receipt["payload_hash"] != payload_hash(
                    "notebook.decide", {"assistance_id": aid, **command}
                ):
                    raise DomainError(
                        "request_id_conflict", "This request belongs to another decision."
                    )
                result = json.loads(receipt["result_json"])
                if result == {"deleted": True}:
                    raise DomainError("not_found", "The page was removed.")
                return result
        info = self.get(ctx, aid)
        if not info["result"]:
            raise DomainError("conflict", "These suggestions are not available.")
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM notebook_assistance WHERE id=? AND owner_id=?", (aid, ctx.owner_id)
            ).fetchone()
        base = json.loads(self.library.blobs.read(row["snapshot_blob_digest"]))
        accepted = json.loads(row["accepted_json"])
        dismissed = json.loads(row["dismissed_json"])
        ids = command["patch_ids"]
        if not ids or len(set(ids)) != len(ids) or any(x in accepted + dismissed for x in ids):
            raise DomainError("conflict", "This suggestion already has a decision.")
        selected = accepted + ids if command["action"] == "accept" else accepted
        document = apply_patch_set(base, info["result"]["patches"], selected)
        if command["action"] == "accept":
            known = {o.get("patch_id") for o in document["origins"]}
            for p in info["result"]["patches"]:
                if p["id"] in selected and p["id"] not in known:
                    document["origins"].append(
                        {
                            "kind": "assistant",
                            "block_ids": [p["block_id"]],
                            "assistance_id": aid,
                            "patch_id": p["id"],
                        }
                    )
        staged = (
            self.library.prepare_notebook(
                {
                    "type": "edit_note",
                    "note_id": row["page_id"],
                    "expected_note_revision": command["expected_note_revision"],
                    "title": document["title"],
                },
                document,
            )
            if command["action"] == "accept"
            else None
        )
        new_digest = self.library.blobs.put(canonical_bytes(document)) if staged else None
        with self.db.write() as conn:

            def change(conn):
                fresh = conn.execute(
                    "SELECT * FROM notebook_assistance WHERE id=? AND owner_id=?",
                    (aid, ctx.owner_id),
                ).fetchone()
                current = self.notebooks.get_in(conn, ctx, row["page_id"])
                draft = conn.execute(
                    "SELECT * FROM notebook_drafts WHERE page_id=?", (row["page_id"],)
                ).fetchone()
                if fresh["revision"] != command["expected_result_revision"]:
                    raise DomainError("stale_revision", "These suggestions changed.")
                if (
                    current["document_hash"] != fresh["residual_hash"]
                    or current["note_revision"] != command["expected_note_revision"]
                    or command["document_hash"] != fresh["residual_hash"]
                ):
                    raise DomainError(
                        "stale_revision", "Your writing changed; request a fresh suggestion."
                    )
                if draft and (
                    draft["revision"] != command["base_draft_revision"]
                    or conn.execute(
                        "SELECT document_hash FROM notebook_checkpoints WHERE id=?",
                        (draft["checkpoint_id"],),
                    ).fetchone()[0]
                    != current["document_hash"]
                ):
                    raise DomainError(
                        "stale_revision", "Your draft changed; save and request again."
                    )
                validate_sources(
                    conn, ctx, row["workspace_id"], json.loads(row["source_manifest_json"])
                )
                if staged:
                    self.library.apply_in(
                        conn,
                        ctx,
                        row["workspace_id"],
                        staged,
                        derived_request_id(command["request_id"], "note"),
                        None,
                        actor="owner",
                    )
                if staged and draft:
                    cid = uuid.uuid4().hex
                    next_revision = draft["revision"] + 1
                    note_revision = conn.execute(
                        "SELECT current_revision_id FROM library_nodes WHERE id=?",
                        (row["page_id"],),
                    ).fetchone()[0]
                    conn.execute(
                        (
                            "INSERT INTO notebook_checkpoints "
                            "(id,page_id,owner_id,workspace_id,revision,blob_digest,document_hash,base_note_revision,parent_id,device_id,created_at)"
                            " VALUES (?,?,?,?,?,?,?,?,?,?,?)"
                        ),
                        (
                            cid,
                            row["page_id"],
                            ctx.owner_id,
                            row["workspace_id"],
                            next_revision,
                            new_digest,
                            document_hash(document),
                            note_revision,
                            draft["parent_id"],
                            draft["device_id"],
                            self.clock.now().isoformat(),
                        ),
                    )
                    conn.execute(
                        (
                            "UPDATE notebook_drafts SET "
                            "checkpoint_id=?,revision=?,expected_note_revision=? WHERE page_id=?"
                        ),
                        (cid, next_revision, note_revision, row["page_id"]),
                    )
                after = self.notebooks.get_in(conn, ctx, row["page_id"])
                conn.execute(
                    (
                        "UPDATE notebook_assistance SET "
                        "accepted_json=?,dismissed_json=?,residual_hash=?,revision=revision+1 "
                        "WHERE id=?"
                    ),
                    (
                        json.dumps(selected),
                        json.dumps(
                            dismissed + ids if command["action"] == "dismiss" else dismissed
                        ),
                        after["document_hash"],
                        aid,
                    ),
                )
                conn.execute(
                    "INSERT INTO notebook_assistance_events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        uuid.uuid4().hex,
                        aid,
                        ctx.owner_id,
                        row["workspace_id"],
                        row["page_id"],
                        command["action"],
                        json.dumps(ids),
                        current["document_hash"],
                        after["document_hash"],
                        after["note_revision"],
                        self.clock.now().isoformat(),
                    ),
                )
                return {"page": after, "assistance_id": aid}

            return apply_once(
                conn,
                ctx,
                command["request_id"],
                "notebook.decide",
                {"assistance_id": aid, **command},
                change,
                self.clock,
            )
