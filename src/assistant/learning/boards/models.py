from typing import Literal

from pydantic import Field, model_validator

from assistant.learning.activity_models import Strict


class Node(Strict):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    label: str = Field(min_length=1, max_length=120)
    x: float = Field(ge=0, le=1000, allow_inf_nan=False)
    y: float = Field(ge=0, le=700, allow_inf_nan=False)


class Edge(Strict):
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    from_id: str
    to_id: str
    label: str = Field(default="", max_length=120)


class Step(Strict):
    caption: str = Field(min_length=1, max_length=500)
    visible: list[str] = Field(min_length=1, max_length=28)


class SceneSpec(Strict):
    version: Literal[1] = 1
    title: str = Field(min_length=1, max_length=120)
    topic_id: str | None = None
    activity_run_id: str | None = None
    source_refs: list[dict] = Field(default_factory=list, max_length=12)
    nodes: list[Node] = Field(min_length=1, max_length=12)
    edges: list[Edge] = Field(default_factory=list, max_length=16)
    steps: list[Step] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def references(self):
        nodes = {n.id for n in self.nodes}
        ids = [n.id for n in self.nodes] + [e.id for e in self.edges]
        if len(set(ids)) != len(ids):
            raise ValueError("Each node and connection needs a unique ID.")
        for edge in self.edges:
            if edge.from_id not in nodes or edge.to_id not in nodes:
                raise ValueError("Connections must use existing nodes.")
        for step in self.steps:
            if not set(step.visible) <= set(ids):
                raise ValueError("Steps must use existing elements.")
            for edge in self.edges:
                if edge.id in step.visible and not {edge.from_id, edge.to_id} <= set(step.visible):
                    raise ValueError("A visible connection needs its two nodes.")
        return self


class BoardAction(Strict):
    type: Literal["next", "previous", "restart", "clear_marks", "label", "connect"]
    node_id: str | None = None
    text: str | None = Field(default=None, max_length=120)
    from_id: str | None = None
    to_id: str | None = None

    @model_validator(mode="after")
    def fields(self):
        supplied = {k for k, v in self.model_dump(exclude={"type"}).items() if v is not None}
        needed = {"label": {"node_id", "text"}, "connect": {"from_id", "to_id"}}.get(
            self.type, set()
        )
        if supplied != needed:
            raise ValueError("Use only the fields needed for this board action.")
        return self
