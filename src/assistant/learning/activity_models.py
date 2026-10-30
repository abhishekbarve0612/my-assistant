"""Checked activity descriptions; private keys never travel in public run payloads."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BaseActivity(Strict):
    version: Literal[1] = 1
    topic_id: str | None = None
    thread_id: str | None = None
    prompt: str = Field(min_length=1, max_length=4000)
    solution: str | list[str] | dict[str, str] | float | bool
    rubric: str = Field(min_length=1, max_length=2000)
    hints: list[str] = Field(default_factory=list, max_length=3)
    source_refs: list[dict] = Field(default_factory=list, max_length=12)
    task_family: str = Field(default="", max_length=120)
    variant_id: str = Field(default="", max_length=120)
    reviewed: bool = False

    @model_validator(mode="after")
    def metadata(self):
        if self.reviewed and not (self.task_family and self.variant_id):
            raise ValueError("Reviewed tasks need a family and variant identity.")
        if any(not hint.strip() or len(hint) > 600 for hint in self.hints):
            raise ValueError("Each hint must contain 1–600 characters.")
        return self


class Choice(Strict):
    id: str = Field(min_length=1, max_length=60)
    text: str = Field(min_length=1, max_length=600)


class ChooseActivity(BaseActivity):
    kind: Literal["choose"]
    choices: list[Choice] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def answer(self):
        ids = [c.id for c in self.choices]
        if len(set(ids)) != len(ids) or self.solution not in ids:
            raise ValueError("Choices must be unique and the answer must name one.")
        if len({c.text.strip().casefold() for c in self.choices}) != len(ids):
            raise ValueError("Choices must have distinct wording.")
        return self


class OrderActivity(BaseActivity):
    kind: Literal["order"]
    items: list[Choice] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def answer(self):
        ids = [c.id for c in self.items]
        if (
            not isinstance(self.solution, list)
            or len(set(ids)) != len(ids)
            or len(self.solution) != len(ids)
            or set(self.solution) != set(ids)
        ):
            raise ValueError("The answer must order each item exactly once.")
        return self


class PredictActivity(BaseActivity):
    kind: Literal["predict"]
    unit: str = Field(default="", max_length=60)

    @model_validator(mode="after")
    def answer(self):
        import math

        if not isinstance(self.solution, int | float | bool) or not math.isfinite(self.solution):
            raise ValueError("A checked prediction needs a finite numeric or boolean answer.")
        return self


class TextActivity(BaseActivity):
    kind: Literal["spot_mistake", "explain", "compare", "teach_back"]


class DiagramActivity(BaseActivity):
    kind: Literal["complete_diagram"]
    nodes: list[Choice] = Field(min_length=1, max_length=12)
    edges: list[dict[str, str]] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def graph(self):
        ids = [n.id for n in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("Diagram node IDs must be unique.")
        for edge in self.edges:
            if set(edge) != {"from", "to"} or not set(edge.values()) <= set(ids):
                raise ValueError("An edge must connect existing nodes.")
        if not isinstance(self.solution, dict) or not set(self.solution) <= set(ids):
            raise ValueError("Diagram answers must name existing nodes.")
        return self


ActivitySpec = Annotated[
    ChooseActivity | OrderActivity | PredictActivity | TextActivity | DiagramActivity,
    Field(discriminator="kind"),
]
SPEC = TypeAdapter(ActivitySpec)


class ActivityAction(Strict):
    type: Literal["hint", "reveal", "submit", "pause", "resume"]
    value: str | list[str] | dict[str, str] | float | bool | None = None


def parse_spec(value: dict | BaseActivity) -> BaseActivity:
    return SPEC.validate_python(value)
