"""Strict authored mission data and authority-free public actions."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from assistant.learning.activity_models import Strict, parse_spec

Identifier = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[a-z0-9-]+$")]


class MissionChoice(Strict):
    id: Identifier
    text: str = Field(min_length=1, max_length=600)
    consequence: str = Field(min_length=1, max_length=2000)
    next_id: Identifier | None = None


class Checkpoint(Strict):
    id: Identifier
    kind: Literal["choice", "activity"]
    title: str = Field(min_length=1, max_length=120)
    situation: str = Field(min_length=1, max_length=4000)
    choices: list[MissionChoice] = Field(default_factory=list, max_length=6)
    activity: dict | None = None
    next_id: Identifier | None = None
    consequence: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def shape(self):
        if self.kind == "choice":
            ids = [c.id for c in self.choices]
            if len(ids) < 2 or len(set(ids)) != len(ids) or self.activity is not None:
                raise ValueError("Choice checkpoints need distinct choices and no activity.")
            if self.next_id or self.consequence:
                raise ValueError("Choice transitions belong to individual choices.")
        else:
            if self.choices or self.activity is None or not self.consequence:
                raise ValueError("Activity checkpoints need an activity and feedback.")
            spec = parse_spec(self.activity)
            if not spec.reviewed or spec.topic_id or spec.thread_id:
                raise ValueError("Authored activities need reviewed identity and server scope.")
            if not spec.task_family or not spec.variant_id:
                raise ValueError("Mission activities retain canonical exposure identity.")
        return self


class ReviewSource(Strict):
    url: str = Field(min_length=1, max_length=500, pattern=r"^https://")
    claim: str = Field(min_length=1, max_length=1000)


class MissionSpec(Strict):
    catalog_id: Identifier
    version: Literal[1]
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=600)
    topic_tags: list[str] = Field(min_length=1, max_length=8)
    flawed_answer_exercise: bool = False
    assumptions: list[str] = Field(min_length=1, max_length=8)
    review_sources: list[ReviewSource] = Field(min_length=1, max_length=8)
    source_refs: list[dict] = Field(default_factory=list, max_length=12)
    checkpoints: list[Checkpoint] = Field(min_length=3, max_length=5)
    debrief: str = Field(min_length=1, max_length=2000)
    limitations: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def graph(self):
        nodes = {c.id: c for c in self.checkpoints}
        if len(nodes) != len(self.checkpoints):
            raise ValueError("Checkpoint identities must be unique.")
        if not any(c.kind == "activity" for c in self.checkpoints):
            raise ValueError("A mission needs an unhinted assessment opportunity.")
        visited = set()

        def visit(key, path):
            if key is None:
                return
            if key not in nodes or key in path:
                raise ValueError("Mission transitions must name a later valid checkpoint.")
            visited.add(key)
            node = nodes[key]
            for target in (
                [c.next_id for c in node.choices] if node.kind == "choice" else [node.next_id]
            ):
                visit(target, path | {key})

        visit(self.checkpoints[0].id, set())
        if visited != set(nodes):
            raise ValueError("Every authored checkpoint must be reachable.")
        return self


class Choose(Strict):
    type: Literal["choose"]
    choice_id: Identifier


class SubmitActivity(Strict):
    type: Literal["submit_activity"]
    checkpoint_id: Identifier
    activity_run_id: str = Field(min_length=1, max_length=120)


class Control(Strict):
    type: Literal["pause", "resume", "end"]


MissionAction = Annotated[Choose | SubmitActivity | Control, Field(discriminator="type")]
ACTION = TypeAdapter(MissionAction)
