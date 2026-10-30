from fastapi import APIRouter, Request
from pydantic import Field

from assistant.core.contracts import DomainError
from assistant.identity.routes import Owner
from assistant.learning.activity_models import Strict
from assistant.learning.boards.catalog import fixture
from assistant.learning.boards.models import BoardAction, SceneSpec
from assistant.learning.companion_routes import enabled

router = APIRouter()


class Create(Strict):
    workspace_id: str
    thread_id: str
    fixture_id: str | None = None
    scene: SceneSpec | None = None
    request_id: str = Field(min_length=1, max_length=128)


class Act(Strict):
    action: BoardAction
    expected_revision: int = Field(ge=1)
    request_id: str = Field(min_length=1, max_length=128)


@router.post("/learning/boards", status_code=201)
def create(body: Create, ctx: Owner, request: Request):
    services = enabled(request, "visual")
    if bool(body.fixture_id) == bool(body.scene):
        raise DomainError("invalid", "Choose one authored scene or one structured scene.")
    scene = fixture(body.fixture_id) if body.fixture_id else body.scene
    if scene is None:
        raise DomainError("not_found", "That authored scene was not found.")
    return services.boards.create(ctx, body.workspace_id, body.thread_id, scene, body.request_id)


@router.get("/learning/boards/{board_id}")
def get(board_id: str, ctx: Owner, request: Request):
    return enabled(request, "visual").boards.get(ctx, board_id)


@router.post("/learning/boards/{board_id}/actions")
def act(board_id: str, body: Act, ctx: Owner, request: Request):
    return enabled(request, "visual").boards.act(
        ctx, board_id, body.action, body.expected_revision, body.request_id
    )
