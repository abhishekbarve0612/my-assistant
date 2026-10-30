import json
import uuid

from pydantic import ValidationError

from assistant.core.clock import stamp
from assistant.core.contracts import DomainError
from assistant.core.receipts import apply_once
from assistant.learning.activities import ActivityService, checked_spec
from assistant.learning.boards.models import BoardAction, SceneSpec
from assistant.learning.evidence import validate_refs, validate_scope


class BoardService:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    @staticmethod
    def _row(conn, ctx, board_id):
        row = conn.execute(
            "SELECT * FROM teaching_boards WHERE id = ? AND owner_id = ?", (board_id, ctx.owner_id)
        ).fetchone()
        if row is None:
            raise DomainError("not_found", "That teaching board was not found.")
        return row

    def create(self, ctx, workspace_id, thread_id, scene, request_id):
        try:
            spec = SceneSpec.model_validate(scene)
        except ValidationError as exc:
            raise DomainError(
                "invalid", "Use a bounded scene with valid labels and connections."
            ) from exc

        def mutation(conn):
            validate_scope(conn, ctx, workspace_id, spec.topic_id, thread_id)
            thread = conn.execute("SELECT role FROM threads WHERE id = ?", (thread_id,)).fetchone()
            if thread is None or thread[0] not in {"study", "tutor", "coach"}:
                raise DomainError("invalid", "Use a study conversation for this board.")
            validate_refs(conn, ctx, workspace_id, spec.source_refs)
            checkpoint = None
            if spec.activity_run_id:
                activity = ActivityService._row(conn, ctx, spec.activity_run_id)
                if activity["workspace_id"] != workspace_id or activity["thread_id"] != thread_id:
                    raise DomainError("invalid", "This activity belongs to another conversation.")
                checkpoint = activity["checkpoint_id"]
                # A teaching example linked to an attempt is recorded before any scene is shown.
                ActivityService(self.db, self.clock)._expose(
                    conn, ctx, activity, checked_spec(json.loads(activity["spec_json"])), "hint"
                )
            new_id, now = uuid.uuid4().hex, stamp(self.clock.now())
            conn.execute(
                "INSERT INTO teaching_boards (id,owner_id,workspace_id,thread_id,topic_id,"
                "activity_run_id,checkpoint_id,scene_json,marks_json,created_at,updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    new_id,
                    ctx.owner_id,
                    workspace_id,
                    thread_id,
                    spec.topic_id,
                    spec.activity_run_id,
                    checkpoint,
                    spec.model_dump_json(),
                    json.dumps({"labels": {}, "connections": []}),
                    now,
                    now,
                ),
            )
            return self._view(self._row(conn, ctx, new_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "board.create",
                {"workspace_id": workspace_id, "thread_id": thread_id, "scene": spec.model_dump()},
                mutation,
                self.clock,
            )

    def get(self, ctx, board_id):
        with self.db.read() as conn:
            return self._view(self._row(conn, ctx, board_id))

    def for_thread(self, ctx, thread_id):
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM teaching_boards WHERE owner_id = ? AND thread_id = ?"
                " ORDER BY rowid DESC LIMIT 1",
                (ctx.owner_id, thread_id),
            ).fetchone()
            return self._view(row) if row else None

    def act(self, ctx, board_id, action, expected_revision, request_id):
        try:
            action = BoardAction.model_validate(action)
        except ValidationError as exc:
            raise DomainError("invalid", "Choose an available board action.") from exc

        def mutation(conn):
            row = self._row(conn, ctx, board_id)
            if row["unavailable"]:
                raise DomainError(
                    "not_found", "The supporting material for this board was removed."
                )
            if row["revision"] != expected_revision:
                raise DomainError(
                    "stale_revision", "This board changed. Reload before saving marks."
                )
            scene = SceneSpec.model_validate_json(row["scene_json"])
            validate_refs(conn, ctx, row["workspace_id"], scene.source_refs)
            marks = json.loads(row["marks_json"])
            step = row["step"]
            if action.type == "next":
                step = min(step + 1, len(scene.steps) - 1)
            elif action.type == "previous":
                step = max(0, step - 1)
            elif action.type == "restart":
                step = 0
            elif action.type == "clear_marks":
                marks = {"labels": {}, "connections": []}
            else:
                visible = {n["id"] for n in self._view(row)["nodes"]}
                if action.type == "label":
                    if action.node_id not in visible:
                        raise DomainError("invalid", "Label a visible node.")
                    marks["labels"][action.node_id] = action.text.strip()
                else:
                    if (
                        not {action.from_id, action.to_id} <= visible
                        or action.from_id == action.to_id
                    ):
                        raise DomainError("invalid", "Connect two different visible nodes.")
                    edge = {"from_id": action.from_id, "to_id": action.to_id}
                    if edge not in marks["connections"]:
                        if len(marks["connections"]) >= 16:
                            raise DomainError(
                                "invalid", "This board already has sixteen owner connections."
                            )
                        marks["connections"].append(edge)
            revision, now = row["revision"] + 1, stamp(self.clock.now())
            conn.execute(
                "UPDATE teaching_boards SET step = ?, exposed_through = MAX(exposed_through,?),"
                " marks_json = ?, revision = ?, updated_at = ? WHERE id = ?",
                (step, step, json.dumps(marks), revision, now, board_id),
            )
            conn.execute(
                "INSERT INTO teaching_board_events VALUES (?,?,?,?,?,?,?,?)",
                (
                    uuid.uuid4().hex,
                    ctx.owner_id,
                    row["workspace_id"],
                    board_id,
                    revision,
                    action.type,
                    action.model_dump_json(),
                    now,
                ),
            )
            return self._view(self._row(conn, ctx, board_id))

        with self.db.write() as conn:
            return apply_once(
                conn,
                ctx,
                request_id,
                "board.act",
                {"id": board_id, "action": action.model_dump(), "revision": expected_revision},
                mutation,
                self.clock,
            )

    @staticmethod
    def _view(row):
        if row["unavailable"]:
            return {
                "id": row["id"],
                "workspace_id": row["workspace_id"],
                "thread_id": row["thread_id"],
                "revision": row["revision"],
                "unavailable": True,
                "title": "Board unavailable",
                "nodes": [],
                "edges": [],
                "steps": [],
                "step": 0,
                "step_count": 0,
                "marks": {"labels": {}, "connections": []},
            }
        scene = SceneSpec.model_validate_json(row["scene_json"])
        visible = {v for s in scene.steps[: row["exposed_through"] + 1] for v in s.visible}
        return {
            "id": row["id"],
            "workspace_id": row["workspace_id"],
            "thread_id": row["thread_id"],
            "title": scene.title,
            "revision": row["revision"],
            "step": row["step"],
            "step_count": len(scene.steps),
            "unavailable": False,
            "steps": [s.model_dump() for s in scene.steps[: row["exposed_through"] + 1]],
            "nodes": [n.model_dump() for n in scene.nodes if n.id in visible],
            "edges": [e.model_dump() for e in scene.edges if e.id in visible],
            "marks": json.loads(row["marks_json"]),
        }


def invalidate(conn, ctx, erased_ids, clock):
    for row in conn.execute(
        "SELECT id,scene_json FROM teaching_boards WHERE owner_id = ?", (ctx.owner_id,)
    ).fetchall():
        spec = json.loads(row["scene_json"])
        if (
            any(r.get("id") in erased_ids for r in spec.get("source_refs", []))
            or spec.get("activity_run_id") in erased_ids
        ):
            conn.execute(
                "UPDATE teaching_boards SET unavailable = 1, scene_json = '{}',"
                " marks_json = '{}', revision = revision + 1, updated_at = ? WHERE id = ?",
                (stamp(clock.now()), row["id"]),
            )
            conn.execute("DELETE FROM teaching_board_events WHERE board_id = ?", (row["id"],))
            conn.execute(
                "UPDATE operation_receipts SET result_json = ? WHERE owner_id = ?"
                " AND operation IN ('board.create','board.act') AND"
                " json_extract(result_json,'$.id') = ?",
                (json.dumps({"deleted": True}), ctx.owner_id, row["id"]),
            )
