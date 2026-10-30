"""Activity generation and review use the existing worker and budgeted policy calls."""

import json
from datetime import datetime

from assistant.agent.jobs import call_policy, material
from assistant.agent.policies import squash
from assistant.core.clock import FrozenClock, stamp
from assistant.core.contracts import DomainError
from assistant.jobs.handlers import Handler, register
from assistant.learning.activity_schema import decode
from assistant.learning.evidence import validate_refs
from assistant.learning.service import insert_feedback
from assistant.retrieval.service import RetrievalService

GENERATE, GRADE = "learning.activity", "learning.activity_grade"


def queue_generation(service, ctx, run, kind, topic):
    job = service.jobs.enqueue(
        ctx,
        run["workspace_id"],
        GENERATE,
        {"run_id": run["id"], "kind": kind, "topic": topic},
        f"activity:{run['id']}:generate",
        input_revision=str(run["revision"]),
    )
    if job.state in {"queued", "running"}:
        with service.db.write() as conn:
            conn.execute(
                "UPDATE learning_activity_runs SET state = 'preparing'"
                " WHERE id = ? AND state = 'ready'",
                (run["id"],),
            )
    return {**service.get(ctx, run["id"]), "job_id": job.id}


def queue_grade(service, ctx, run):
    job = service.jobs.enqueue(
        ctx,
        run["workspace_id"],
        GRADE,
        {"run_id": run["id"]},
        f"activity:{run['id']}:grade",
        input_revision=str(run["revision"]),
    )
    if job.state in {"queued", "running"}:
        with service.db.write() as conn:
            conn.execute(
                "UPDATE learning_activity_runs SET review_state = 'pending'"
                " WHERE id = ? AND feedback_id IS NULL AND state = 'submitted'",
                (run["id"],),
            )
    return {**service.get(ctx, run["id"]), "job_id": job.id}


def row_for(conn, job):
    return conn.execute(
        "SELECT * FROM learning_activity_runs WHERE id = ? AND owner_id = ?",
        (job.payload["run_id"], job.owner_id),
    ).fetchone()


def revision(job):
    def current(conn):
        row = row_for(conn, job)
        return str(row["revision"]) if row else None

    return current


async def generate(job, runtime):
    db, clock = runtime.service.db, runtime.service.clock
    with db.read() as conn:
        row = row_for(conn, job)
        if row is None or row["state"] != "preparing":
            return {"gone": True}
    chunks = RetrievalService(db, clock).context_chunks(
        job.ctx, row["workspace_id"], job.payload["topic"], limit=4
    )
    try:
        result = await call_policy(
            job,
            runtime,
            "activity",
            f"Topic: {job.payload['topic']}\nRequested format: {job.payload['kind']}",
            inputs={
                "kind": job.payload["kind"],
                "citable": [(c["source_id"], c["location_id"]) for c in chunks],
            },
            volatile=material(chunks),
        )
        if result is None:
            return {"state": "unavailable", "problem": "No model is configured."}
        spec = decode(result.data)
        spec.update(topic_id=row["topic_id"], thread_id=row["thread_id"])
        cited = next(
            (
                c
                for c in chunks
                if (c["source_id"], c["location_id"])
                == (result.data["source_id"], result.data["location_id"])
            ),
            None,
        )
        if cited:
            spec["source_refs"] = [
                {"kind": "source", "id": cited["source_id"], "revision": cited.get("revision")}
            ]
        return {"state": "ready", "spec": spec}
    except DomainError as exc:
        return {"state": "unavailable", "problem": exc.message}


def publish_generation(job, result):
    def publish(conn):
        row = row_for(conn, job)
        if result.get("gone") or row is None or row["state"] != "preparing":
            return
        if result["state"] == "ready":
            spec = result["spec"]
            validate_refs(conn, job.ctx, row["workspace_id"], spec.get("source_refs", []))
            conn.execute(
                "UPDATE learning_activity_runs SET spec_json = ?, state = 'ready',"
                " problem = NULL WHERE id = ?",
                (json.dumps(spec), row["id"]),
            )
        else:
            conn.execute(
                "UPDATE learning_activity_runs SET state = 'ready', problem = ? WHERE id = ?",
                (result["problem"], row["id"]),
            )

    return publish


async def grade(job, runtime):
    db = runtime.service.db
    with db.read() as conn:
        row = row_for(conn, job)
        if row is None or row["state"] != "submitted" or row["feedback_id"]:
            return {"gone": True}
        attempt = conn.execute(
            "SELECT answer FROM attempts WHERE id = ?", (row["attempt_id"],)
        ).fetchone()
        spec = json.loads(row["spec_json"])
        validate_refs(conn, job.ctx, row["workspace_id"], spec.get("source_refs", []))
    try:
        result = await call_policy(
            job,
            runtime,
            "activity_grade",
            f"Question: {spec['prompt']}\nReference answer: {spec['solution']}\n"
            f"Rubric: {spec['rubric']}\nRecorded hints: {row['hints']}\n"
            f"Learner answer: {attempt['answer']}",
            inputs={"answer": squash(attempt["answer"])},
        )
        return {"grade": result.data if result else None, "at": stamp(runtime.service.clock.now())}
    except DomainError as exc:
        return {"grade": None, "problem": exc.message, "at": stamp(runtime.service.clock.now())}


def publish_grade(job, result):
    def publish(conn):
        row = row_for(conn, job)
        if result.get("gone") or row is None or row["feedback_id"]:
            return
        review = result.get("grade")
        if review is None:
            conn.execute(
                "UPDATE learning_activity_runs SET review_state = 'self_review', problem = ?"
                " WHERE id = ?",
                (result.get("problem", "No model review available."), row["id"]),
            )
            return
        spec = json.loads(row["spec_json"])
        validate_refs(conn, job.ctx, row["workspace_id"], spec.get("source_refs", []))
        clock = FrozenClock(datetime.fromisoformat(result["at"]))
        text = (
            review["summary"]
            + "\n"
            + "\n".join(f"“{m['quote']}”: {m['message']}" for m in review["marks"])
        )
        feedback_id = insert_feedback(
            conn, job.ctx, clock, row["attempt_id"], text, spec["rubric"], "model"
        )
        outcome = {"correct": "right", "partly": "partly", "wrong": "wrong"}[review["result"]]
        conn.execute(
            "UPDATE learning_activity_runs SET feedback_id = ?, outcome = ?,"
            " review_state = 'ready' WHERE id = ?",
            (feedback_id, outcome, row["id"]),
        )
        conn.execute(
            "UPDATE attempt_contexts SET feedback_id = ?, outcome = ?,"
            " assessment = 'model_rubric' WHERE attempt_id = ?",
            (feedback_id, outcome, row["attempt_id"]),
        )
        conn.execute(
            "UPDATE attempts SET evidence_type = 'rubric_reviewed' WHERE id = ?",
            (row["attempt_id"],),
        )

    return publish


register(GENERATE, Handler(run=generate, publish=publish_generation, revision_of=revision))
register(GRADE, Handler(run=grade, publish=publish_grade, revision_of=revision))
