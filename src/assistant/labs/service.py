"""Running labs, keeping each run, and counting a prediction made before a run as practice.

A run stores its settings and results so the owner can look back at what they tried. A
prediction (one output, guessed before running) is recorded as an attempt in the workspace,
with rule feedback comparing the guess with the computed value: the check is arithmetic, so
the feedback names no rubric and no model.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import asdict

from assistant.continuity.scope import not_found, require_workspace
from assistant.core.clock import Clock, stamp
from assistant.core.contracts import DomainError, OwnerContext
from assistant.core.db import Database
from assistant.core.receipts import apply_once
from assistant.labs.catalog import LABS, Lab, Output, Result, lab, resolve, show, table
from assistant.learning.models import AttemptInput
from assistant.learning.service import LearningService

# A numeric guess within this share of the computed value counts as right, and within
# CLOSE as close. A guess within half a unit is always right (small counts, percentages).
RIGHT = 0.10
CLOSE = 0.25


def compute(found: Lab, params: dict | None) -> tuple[dict, Result]:
    values = resolve(found, params)
    return values, found.compute(values)


def judge(actual, guess) -> str:
    """right, close or off: booleans must match; numbers are compared by relative distance."""
    if isinstance(actual, bool) or isinstance(guess, bool):
        return "right" if actual is guess else "off"
    if actual is None:
        return "off"  # the value grows without limit, so no number is right
    gap = abs(guess - actual)
    if gap <= max(abs(actual) * RIGHT, 0.5):
        return "right"
    return "close" if gap <= abs(actual) * CLOSE else "off"


class LabService:
    def __init__(self, db: Database, clock: Clock, learning: LearningService) -> None:
        self.db = db
        self.clock = clock
        self.learning = learning

    def catalog(self) -> list[dict]:
        return [found.describe() for found in LABS.values()]

    def get(self, lab_id: str) -> dict:
        return lab(lab_id).describe()

    def run(
        self,
        ctx: OwnerContext,
        lab_id: str,
        params: dict | None,
        request_id: str,
        *,
        workspace_id: str | None = None,
        prediction: dict | None = None,
    ) -> dict:
        found = lab(lab_id)
        values, result = compute(found, params)
        if workspace_id is not None:
            with self.db.read() as conn:
                require_workspace(conn, ctx, workspace_id)
        guess = self._prediction(ctx, found, values, result, prediction, workspace_id, request_id)
        run_id = uuid.uuid4().hex
        payload = {
            "lab_id": found.id,
            "params": values,
            "workspace_id": workspace_id,
            "prediction": prediction,
        }

        def mutation(conn: sqlite3.Connection) -> dict:
            conn.execute(
                "INSERT INTO lab_runs (id, owner_id, lab_id, workspace_id, params_json,"
                " outputs_json, verdicts_json, prediction_json, attempt_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    ctx.owner_id,
                    found.id,
                    workspace_id,
                    json.dumps(values),
                    json.dumps([asdict(o) for o in result.outputs]),
                    json.dumps(result.verdicts),
                    json.dumps(guess) if guess else None,
                    guess["attempt_id"] if guess else None,
                    stamp(self.clock.now()),
                ),
            )
            return {"id": run_id}

        with self.db.write() as conn:
            made = apply_once(conn, ctx, request_id, "lab.run", payload, mutation, self.clock)
        return self.get_run(ctx, made["id"])

    def _prediction(
        self,
        ctx: OwnerContext,
        found: Lab,
        values: dict,
        result: Result,
        prediction: dict | None,
        workspace_id: str | None,
        request_id: str,
    ) -> dict | None:
        if not prediction:
            return None
        key, guess = prediction.get("output"), prediction.get("value")
        if key not in {o.key for o in result.outputs}:
            raise DomainError("invalid", f"{found.title} has no result called {key}.")
        if not isinstance(guess, int | float):
            raise DomainError("invalid", "A prediction is a number, or true or false.")
        out = next(o for o in result.outputs if o.key == key)
        if isinstance(out.value, bool) != isinstance(guess, bool):
            kind = "true or false" if isinstance(out.value, bool) else "a number"
            raise DomainError("invalid", f"{out.label} is {kind}.")
        verdict = judge(out.value, guess)
        shown = _plain(out.value, out.unit, out.note)
        made = {
            "output": key,
            "label": out.label,
            "value": guess,
            "actual": out.value,
            "verdict": verdict,
            "attempt_id": None,
        }
        if workspace_id is None:
            return made
        settings = ", ".join(f"{p.label} {_plain(values[p.key], p.unit)}" for p in found.params)
        attempt = self.learning.record(
            ctx,
            workspace_id,
            AttemptInput(
                None,
                f"Lab: {found.title}. With {settings}, predict: {out.label}.",
                _plain(guess, out.unit),
            ),
            f"{request_id}:attempt",
        )
        words = {
            "right": "Right",
            "close": "Close, but not within 10%",
            "off": "Off",
        }[verdict]
        self.learning.add_feedback(
            ctx,
            attempt.id,
            f"{words}: you predicted {_plain(guess, out.unit)}; the lab computed {shown}."
            + (f" {result.verdicts[0]}" if result.verdicts else ""),
            rubric=None,
            origin="rule",
            request_id=f"{request_id}:feedback",
        )
        made["attempt_id"] = attempt.id
        return made

    def get_run(self, ctx: OwnerContext, run_id: str) -> dict:
        with self.db.read() as conn:
            row = conn.execute(
                "SELECT * FROM lab_runs WHERE id = ? AND owner_id = ?", (run_id, ctx.owner_id)
            ).fetchone()
        if row is None:
            raise not_found("lab run")
        return _run(row)

    def runs(self, ctx: OwnerContext, lab_id: str | None = None, limit: int = 50) -> list[dict]:
        sql = "SELECT * FROM lab_runs WHERE owner_id = ?"
        args: list = [ctx.owner_id]
        if lab_id:
            sql += " AND lab_id = ?"
            args.append(lab_id)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        with self.db.read() as conn:
            rows = conn.execute(sql, (*args, max(1, min(limit, 200)))).fetchall()
        return [_run(row) for row in rows]


def _run(row: sqlite3.Row) -> dict:
    found = LABS.get(row["lab_id"])
    params = json.loads(row["params_json"])
    outputs = json.loads(row["outputs_json"])
    verdicts = json.loads(row["verdicts_json"])
    text = None
    if found is not None:
        text = table(found, params, Result([Output(**o) for o in outputs], verdicts))
    return {
        "id": row["id"],
        "lab_id": row["lab_id"],
        "title": found.title if found else row["lab_id"],
        "workspace_id": row["workspace_id"],
        "params": params,
        "outputs": outputs,
        "verdicts": verdicts,
        "prediction": json.loads(row["prediction_json"]) if row["prediction_json"] else None,
        "table": text,
        "created_at": row["created_at"],
    }


def _plain(value, unit: str, note: str = "") -> str:
    shown = show(value, unit)
    return f"{shown} ({note})" if note and value is None else shown
