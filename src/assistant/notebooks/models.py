"""Validated public notebook mutation commands."""

from pydantic import BaseModel, Field


class Command(BaseModel):
    model_config = {"extra": "forbid"}
    request_id: str = Field(min_length=1, max_length=128)


class RegisterNotebook(Command):
    root_id: str | None = None
    title: str | None = Field(default=None, max_length=200)
    expected_tree_revision: str | None = None


class Checkpoint(Command):
    document: dict
    base_draft_revision: int = Field(ge=0)
    expected_note_revision: str | None = None
    parent_id: str | None = None
    device_id: str = Field(min_length=1, max_length=128)


class Commit(Command):
    checkpoint_id: str
    expected_note_revision: str | None = None
    expected_tree_revision: str | None = None


class Restore(Command):
    revision: str
    base_draft_revision: int = Field(ge=0)
    expected_note_revision: str


class Preview(BaseModel):
    model_config = {"extra": "forbid"}
    note_id: str
    revision: str


class Convert(Command):
    note_id: str
    revision: str
    page_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    parent_id: str | None = None
    expected_tree_revision: str | None = None


class Assist(Command):
    action: str
    note_revision: str
    document_hash: str
    scope: str
    selection: dict | None = None
    instruction: str = Field(default="", max_length=1000)


class Decide(Command):
    action: str = Field(pattern="^(accept|dismiss)$")
    patch_ids: list[str] = Field(min_length=1, max_length=20)
    expected_result_revision: int
    base_draft_revision: int
    expected_note_revision: str
    document_hash: str


class StudyFromPage(Command):
    """Study material from one committed page revision (a guide or recall questions)."""

    note_revision: str = Field(min_length=1, max_length=128)
    length: str = Field(default="standard", pattern="^(short|standard|deep)$")
    focus: str = Field(default="", max_length=300)
