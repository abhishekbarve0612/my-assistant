"""Library records and the operations that change them.

Operations target node IDs, never paths. A request names what to change; the service
decides whether the actor may change it and checks revisions.
"""

from dataclasses import asdict, dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter, model_validator

NodeKind = Literal["folder", "study_guide", "my_note"]
NoteKind = Literal["study_guide", "my_note"]
Actor = Literal["owner", "assistant"]
MAX_TITLE = 200
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024  # one HTML/text document (spec §7)


class _Op(BaseModel):
    model_config = {"extra": "forbid"}


class _Content(_Op):
    html: str | None = None
    # My notes may be written as Markdown text instead of HTML.
    markdown: str | None = None

    @model_validator(mode="after")
    def _one_body(self):
        if (self.html is None) == (self.markdown is None):
            raise ValueError("give exactly one of html or markdown")
        return self


class CreateFolder(_Op):
    type: Literal["create_folder"]
    parent_id: str | None = None
    title: str


class CreateNote(_Content):
    note_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    type: Literal["create_note"]
    parent_id: str | None = None
    kind: NoteKind
    title: str
    against: list[dict] = Field(default_factory=list, max_length=12)


class EditNote(_Content):
    type: Literal["edit_note"]
    note_id: str
    expected_note_revision: str
    title: str | None = None
    # Set when the owner accepts a review's polished version (Task 14).
    review_id: str | None = None


class Rename(_Op):
    type: Literal["rename"]
    node_id: str
    title: str


class Move(_Op):
    type: Literal["move"]
    node_id: str
    parent_id: str | None = None
    # Index among the new siblings; the end when omitted.
    position: int | None = Field(default=None, ge=0)


class Reorder(_Op):
    type: Literal["reorder"]
    node_id: str
    position: int = Field(ge=0)


class Trash(_Op):
    type: Literal["trash"]
    node_id: str


class Restore(_Op):
    type: Literal["restore"]
    node_id: str


Operation = CreateFolder | CreateNote | EditNote | Rename | Move | Reorder | Trash | Restore
LibraryOperation = Annotated[Operation, Field(discriminator="type")]
_OPERATION: TypeAdapter[Operation] = TypeAdapter(LibraryOperation)


def parse_operation(data: dict) -> Operation:
    return _OPERATION.validate_python(data)


@dataclass(frozen=True)
class LibraryResult:
    id: str
    library_revision: str
    note_revision: str | None
    href: str
    notice: str

    def to_json(self) -> dict:
        return asdict(self)


def note_href(node_id: str) -> str:
    return f"/library/notes/{node_id}"


def folder_href(node_id: str) -> str:
    return f"/library/folders/{node_id}"
