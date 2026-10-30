"""Deterministic fictional missions; assessment belongs to ActivityService."""

import json
import uuid

from pydantic import ValidationError

from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.learning.evidence import validate_refs, validate_scope
from assistant.learning.missions import catalog
from assistant.learning.missions.models import ACTION, MissionSpec


class MissionService:
    def __init__(self, db, clock, activities):
        self.db, self.clock, self.activities = db, clock, activities

    def catalog(self, ctx):
        return catalog.catalog()

    @staticmethod
    def _row(conn, ctx, run_id):
        row = conn.execute(
            "SELECT * FROM learning_mission_runs WHERE id = ? AND owner_id = ?",
            (run_id, ctx.owner_id),
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That mission was not found.")
        return row

    def start(self, ctx, workspace_id, catalog_id, request_id, *, thread_id=None):
        def mutation(conn):
            validate_scope(conn, ctx, workspace_id, thread_id=thread_id)
            spec = catalog.fixture(catalog_id)
            if spec is None:
                raise DomainError("not_found", "That authored mission was not found.")
            validate_refs(conn, ctx, workspace_id, spec.source_refs)
            for checkpoint in spec.checkpoints:
                if checkpoint.activity:
                    validate_refs(
                        conn, ctx, workspace_id, checkpoint.activity.get("source_refs", [])
                    )
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO learning_mission_runs (id,owner_id,workspace_id,thread_id,"
                "catalog_id,catalog_version,spec_json,checkpoint_id,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    new_id,
                    ctx.owner_id,
                    workspace_id,
                    thread_id,
                    spec.catalog_id,
                    spec.version,
                    spec.model_dump_json(),
                    spec.checkpoints[0].id,
                    now,
                    now,
                ),
            )
            row = self._row(conn, ctx, new_id)
            self._enter(conn, ctx, row, spec, spec.checkpoints[0].id)
            return self._view(conn, ctx, self._row(conn, ctx, new_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "mission.start",
                {
                    "workspace_id": workspace_id,
                    "catalog_id": catalog_id,
                    "thread_id": thread_id,
                },
                mutation,
                self.clock,
            )

    def get(self, ctx, run_id):
        with self.db.read() as conn:
            return self._view(conn, ctx, self._row(conn, ctx, run_id))

    def for_thread(self, ctx, thread_id):
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM learning_mission_runs WHERE owner_id = ? AND thread_id = ?"
                " ORDER BY rowid DESC LIMIT 1",
                (ctx.owner_id, thread_id),
            ).fetchone()
            return self._view(conn, ctx, row) if row else None

    def act(self, ctx, run_id, action, expected_revision, request_id):
        try:
            action = ACTION.validate_python(action)
        except (ValidationError, ValueError) as exc:
            raise DomainError("invalid", "Choose an available mission action.") from exc

        def mutation(conn):
            row = self._row(conn, ctx, run_id)
            if row["unavailable"]:
                raise DomainError("not_found", "This mission's supporting material was removed.")
            if row["revision"] != expected_revision:
                raise DomainError(
                    "stale_revision",
                    "This mission changed. Reload its saved state.",
                    details={"current_revision": row["revision"]},
                )
            if row["state"] in {"completed", "ended"}:
                raise DomainError("conflict", "This mission has already ended.")
            if row["state"] == "paused" and action.type not in {"resume", "end"}:
                raise DomainError("conflict", "Resume this mission before continuing.")
            if action.type == "resume" and row["state"] != "paused":
                raise DomainError("conflict", "This mission is not paused.")
            spec = MissionSpec.model_validate_json(row["spec_json"])
            validate_scope(conn, ctx, row["workspace_id"], thread_id=row["thread_id"])
            validate_refs(conn, ctx, row["workspace_id"], spec.source_refs)
            history = json.loads(row["history_json"])
            state = row["state"]
            if action.type in {"pause", "resume", "end"}:
                if action.type == "pause" and state == "paused":
                    raise DomainError("conflict", "This mission is already paused.")
                state = {"pause": "paused", "resume": "active", "end": "ended"}[action.type]
            else:
                checkpoint = next(c for c in spec.checkpoints if c.id == row["checkpoint_id"])
                event = {"checkpoint_id": checkpoint.id, "kind": checkpoint.kind}
                if action.type == "choose":
                    if checkpoint.kind != "choice":
                        raise DomainError("invalid", "Submit this checkpoint's activity first.")
                    choice = next((c for c in checkpoint.choices if c.id == action.choice_id), None)
                    if choice is None:
                        raise DomainError("invalid", "Choose one of this checkpoint's options.")
                    event.update(
                        choice_id=choice.id, choice_text=choice.text, consequence=choice.consequence
                    )
                    target = choice.next_id
                    if target is None:
                        conn.execute(
                            "UPDATE learning_mission_runs SET selected_next_step = ? WHERE id = ?",
                            (choice.id, run_id),
                        )
                else:
                    if checkpoint.kind != "activity" or action.checkpoint_id != checkpoint.id:
                        raise DomainError("invalid", "Use the current mission checkpoint.")
                    binding = conn.execute(
                        "SELECT * FROM learning_mission_activities WHERE run_id = ?"
                        " AND checkpoint_id = ? AND activity_run_id = ? AND owner_id = ?",
                        (run_id, checkpoint.id, action.activity_run_id, ctx.owner_id),
                    ).fetchone()
                    if binding is None or binding["attempt_id"]:
                        raise DomainError(
                            "invalid", "This activity belongs to another mission checkpoint."
                        )
                    activity = self.activities._row(conn, ctx, action.activity_run_id)
                    if (
                        activity["workspace_id"] != row["workspace_id"]
                        or activity["thread_id"] != row["thread_id"]
                        or activity["session_id"] is not None
                        or activity["state"] != "submitted"
                        or not activity["attempt_id"]
                    ):
                        raise DomainError(
                            "invalid", "Submit this checkpoint's saved activity first."
                        )
                    validate_refs(
                        conn,
                        ctx,
                        row["workspace_id"],
                        json.loads(activity["spec_json"]).get("source_refs", []),
                    )
                    conn.execute(
                        "UPDATE learning_mission_activities SET attempt_id = ? WHERE run_id = ?"
                        " AND checkpoint_id = ?",
                        (activity["attempt_id"], run_id, checkpoint.id),
                    )
                    event.update(
                        activity_run_id=activity["id"],
                        attempt_id=activity["attempt_id"],
                        outcome=activity["outcome"],
                        consequence=checkpoint.consequence,
                    )
                    target = checkpoint.next_id
                history.append(event)
                self._enter(conn, ctx, row, spec, target)
                if target is None:
                    state = "completed"
            revision, now = row["revision"] + 1, stamp(self.clock.now())
            conn.execute(
                "UPDATE learning_mission_runs SET state = ?, revision = ?, history_json = ?,"
                " updated_at = ? WHERE id = ?",
                (state, revision, json.dumps(history), now, run_id),
            )
            conn.execute(
                "INSERT INTO learning_mission_events VALUES (?,?,?,?,?,?,?,?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    row["workspace_id"],
                    run_id,
                    revision,
                    action.type,
                    action.model_dump_json(),
                    now,
                ),
            )
            return self._view(conn, ctx, self._row(conn, ctx, run_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "mission.act",
                {
                    "id": run_id,
                    "action": action.model_dump(),
                    "revision": expected_revision,
                },
                mutation,
                self.clock,
            )

    def _enter(self, conn, ctx, row, spec, target):
        activity_id = None
        if target is not None:
            checkpoint = next(c for c in spec.checkpoints if c.id == target)
            if checkpoint.kind == "activity":
                # Child creation and mission progression share the caller's receipt transaction.
                # This run cannot also become a Learn-session assessment.
                activity = self.activities.create_in_transaction(
                    conn,
                    ctx,
                    row["workspace_id"],
                    {
                        **checkpoint.activity,
                        "thread_id": row["thread_id"],
                        "source_refs": spec.source_refs
                        + checkpoint.activity.get("source_refs", []),
                    },
                    bind_learn=False,
                )
                activity_id = activity["id"]
                conn.execute(
                    "INSERT INTO learning_mission_activities"
                    " (owner_id,workspace_id,run_id,checkpoint_id,activity_run_id)"
                    " VALUES (?,?,?,?,?)",
                    (ctx.owner_id, row["workspace_id"], row["id"], target, activity_id),
                )
        conn.execute(
            "UPDATE learning_mission_runs SET checkpoint_id = ?, activity_run_id = ? WHERE id = ?",
            (target, activity_id, row["id"]),
        )

    def _view(self, conn, ctx, row):
        base = {
            key: row[key]
            for key in (
                "id",
                "workspace_id",
                "thread_id",
                "catalog_id",
                "catalog_version",
                "state",
                "revision",
            )
        }
        if row["unavailable"]:
            return {
                **base,
                "title": "Mission unavailable",
                "fictional": True,
                "unavailable": True,
                "checkpoint": None,
                "checkpoint_count": 0,
                "checkpoint_index": 0,
                "history": [],
            }
        spec = MissionSpec.model_validate_json(row["spec_json"])
        result = {
            **catalog.public(spec),
            **base,
            "unavailable": False,
            "checkpoint": None,
            "checkpoint_index": len(json.loads(row["history_json"])),
            "history": json.loads(row["history_json"]),
        }
        # Catalog uses version; a run names its immutable catalog_version instead.
        result.pop("version", None)
        if row["checkpoint_id"]:
            checkpoint = next(c for c in spec.checkpoints if c.id == row["checkpoint_id"])
            public = {key: getattr(checkpoint, key) for key in ("id", "kind", "title", "situation")}
            if checkpoint.kind == "choice":
                public["choices"] = [{"id": c.id, "text": c.text} for c in checkpoint.choices]
            else:
                public["activity"] = self.activities._view(
                    conn,
                    ctx,
                    self.activities._row(conn, ctx, row["activity_run_id"]),
                )
            result["checkpoint"] = public
        if row["state"] == "completed":
            result["debrief"] = {
                "text": spec.debrief,
                "limitations": spec.limitations,
                "selected_next_step": row["selected_next_step"],
                "supported_gap": (
                    "The saved answer did not match this checkpoint's reviewed distinction. "
                    "Review its saved activity feedback."
                    if any(event.get("outcome") == "wrong" for event in result["history"])
                    else None
                ),
                "attempt_ids": [
                    event["attempt_id"] for event in result["history"] if event.get("attempt_id")
                ],
            }
        return result


def invalidate(conn, ctx, erased_ids, clock):
    """Erase source-derived snapshots and cached receipts, including traversed outcomes."""
    for row in conn.execute(
        "SELECT * FROM learning_mission_runs WHERE owner_id = ? AND unavailable = 0",
        (ctx.owner_id,),
    ).fetchall():
        spec = json.loads(row["spec_json"])
        refs = spec.get("source_refs", []) + [
            ref
            for checkpoint in spec.get("checkpoints", [])
            for ref in (checkpoint.get("activity") or {}).get("source_refs", [])
        ]
        linked = {row["activity_run_id"]} | {
            event.get(key)
            for event in json.loads(row["history_json"])
            for key in ("attempt_id", "activity_run_id")
        }
        if any(ref.get("id") in erased_ids for ref in refs) or linked & erased_ids:
            conn.execute(
                "UPDATE learning_mission_runs SET unavailable = 1, spec_json = '{}',"
                " history_json = '[]', checkpoint_id = NULL, activity_run_id = NULL,"
                " selected_next_step = NULL, state = 'ended', revision = revision + 1,"
                " updated_at = ? WHERE id = ?",
                (stamp(clock.now()), row["id"]),
            )
            conn.execute("DELETE FROM learning_mission_events WHERE run_id = ?", (row["id"],))
            conn.execute("DELETE FROM learning_mission_activities WHERE run_id = ?", (row["id"],))
            conn.execute(
                "UPDATE operation_receipts SET result_json = ? WHERE owner_id = ?"
                " AND operation IN ('mission.start','mission.act')"
                " AND json_extract(result_json,'$.id') = ?",
                (json.dumps({"deleted": True}), ctx.owner_id, row["id"]),
            )
