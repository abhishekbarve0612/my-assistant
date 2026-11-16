from fastapi import APIRouter, Request, Response

from assistant.identity.routes import Owner
from assistant.notebooks.conversion import preview_conversion
from assistant.notebooks.models import (
    Assist,
    Checkpoint,
    Commit,
    Convert,
    Decide,
    Preview,
    RegisterNotebook,
    Restore,
    StudyFromPage,
)
from assistant.notebooks.presentation import present
from assistant.notes.forms import pdf

"""Authenticated notebook endpoints. Reads never dispatch assistance."""


router = APIRouter()


def service(request):
    return request.app.state.services.notebooks


@router.get("/workspaces/{workspace_id}/notebooks")
def index(workspace_id: str, ctx: Owner, request: Request):
    return service(request).index(ctx, workspace_id)


@router.post("/workspaces/{workspace_id}/notebooks", status_code=201)
def register(workspace_id: str, body: RegisterNotebook, ctx: Owner, request: Request):
    return service(request).register(ctx, workspace_id, body.model_dump())


@router.get("/workspaces/{workspace_id}/notebooks/drafts")
def drafts(workspace_id: str, ctx: Owner, request: Request):
    return {"items": service(request).index(ctx, workspace_id)["drafts"]}


@router.get("/workspaces/{workspace_id}/notebooks/pages/{page_id}/draft")
def draft(workspace_id: str, page_id: str, ctx: Owner, request: Request):
    return service(request).draft(ctx, workspace_id, page_id)


@router.put("/workspaces/{workspace_id}/notebooks/pages/{page_id}/draft")
def checkpoint(workspace_id: str, page_id: str, body: Checkpoint, ctx: Owner, request: Request):
    return service(request).checkpoint(ctx, workspace_id, page_id, body.model_dump())


@router.post("/workspaces/{workspace_id}/notebooks/pages/{page_id}/commit")
def commit(workspace_id: str, page_id: str, body: Commit, ctx: Owner, request: Request):
    return service(request).commit(ctx, workspace_id, page_id, body.model_dump())


@router.get("/notebooks/pages/{page_id}")
def get_page(page_id: str, ctx: Owner, request: Request, revision: str | None = None):
    return service(request).get(ctx, page_id, revision)


@router.post("/notebooks/pages/{page_id}/assistance", status_code=202)
def assist(page_id: str, body: Assist, ctx: Owner, request: Request):
    return request.app.state.services.notebook_assistance.request(
        ctx, page_id, body.model_dump()
    ).to_json()


@router.get("/notebooks/pages/{page_id}/assistance")
def list_assist(page_id: str, ctx: Owner, request: Request):
    return {"items": request.app.state.services.notebook_assistance.list(ctx, page_id)}


@router.get("/notebooks/assistance/{assistance_id}")
def get_assist(assistance_id: str, ctx: Owner, request: Request):
    return request.app.state.services.notebook_assistance.get(ctx, assistance_id)


@router.post("/notebooks/assistance/{assistance_id}/decisions")
def decide(assistance_id: str, body: Decide, ctx: Owner, request: Request):
    return request.app.state.services.notebook_assistance.decide(
        ctx, assistance_id, body.model_dump()
    )


@router.get("/notebooks/pages/{page_id}/presentation")
def presentation(
    page_id: str, ctx: Owner, request: Request, revision: str | None = None, style: str = "clean"
):
    page = service(request).get(ctx, page_id, revision)
    return Response(
        present(page["document"], style),
        media_type="text/html",
        headers={
            "Content-Security-Policy": (
                "default-src 'none';style-src 'unsafe-inline';img-src data:;font-src "
                "data:;sandbox;frame-ancestors 'self'"
            ),
            "Cache-Control": "private,no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/notebooks/pages/{page_id}/export")
def export_page(
    page_id: str, ctx: Owner, request: Request, revision: str | None = None, style: str = "clean"
):
    page = service(request).get(ctx, page_id, revision)
    return Response(
        present(page["document"], style, standalone=True),
        media_type="text/html",
        headers={
            "Content-Disposition": 'attachment; filename="study-note.html"',
            "Cache-Control": "private,no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/notebooks/pages/{page_id}/pdf")
def export_pdf(page_id: str, ctx: Owner, request: Request, revision: str, style: str = "clean"):
    page = service(request).get(ctx, page_id, revision)
    return Response(
        pdf(present(page["document"], style, standalone=True)),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="study-note.pdf"'},
    )


@router.post("/notebooks/conversion-preview")
def conversion_preview(body: Preview, ctx: Owner, request: Request):
    return preview_conversion(service(request).library, ctx, body.note_id, body.revision)


@router.post("/workspaces/{workspace_id}/notebooks/convert")
def convert(workspace_id: str, body: Convert, ctx: Owner, request: Request):
    svc = service(request)
    preview = preview_conversion(svc.library, ctx, body.note_id, body.revision)
    if preview["workspace_id"] != workspace_id:
        raise __import__("assistant.core.contracts", fromlist=["DomainError"]).DomainError(
            "not_found", "Choose a note in this workspace."
        )
    ck = svc.checkpoint(
        ctx,
        workspace_id,
        body.page_id,
        dict(
            document=preview["document"],
            base_draft_revision=0,
            expected_note_revision=None,
            parent_id=body.parent_id,
            device_id="conversion",
            request_id=body.request_id + ":draft",
        ),
    )
    return svc.commit(
        ctx,
        workspace_id,
        body.page_id,
        dict(
            checkpoint_id=ck["checkpoint_id"],
            expected_note_revision=None,
            expected_tree_revision=body.expected_tree_revision,
            request_id=body.request_id + ":commit",
        ),
    )


@router.post("/notebooks/pages/{page_id}/restore")
def restore_revision(page_id: str, body: Restore, ctx: Owner, request: Request):
    svc = service(request)
    old = svc.get(ctx, page_id, body.revision)
    current = svc.get(ctx, page_id)
    ck = svc.checkpoint(
        ctx,
        current["workspace_id"],
        page_id,
        dict(
            document=old["document"],
            base_draft_revision=body.base_draft_revision,
            expected_note_revision=body.expected_note_revision,
            parent_id=current["parent_id"],
            device_id="restore",
            request_id=body.request_id + ":draft",
        ),
    )
    return svc.commit(
        ctx,
        current["workspace_id"],
        page_id,
        dict(
            checkpoint_id=ck["checkpoint_id"],
            expected_note_revision=body.expected_note_revision,
            request_id=body.request_id + ":commit",
        ),
    )


@router.get("/notebooks/pages/{page_id}/document")
def raw_document(page_id: str, ctx: Owner, request: Request, revision: str | None = None):
    page = service(request).get(ctx, page_id, revision)
    import json

    return Response(
        json.dumps(page["document"], ensure_ascii=False),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="notebook-document.json"',
            "Cache-Control": "private,no-store",
        },
    )


@router.post("/notebooks/pages/{page_id}/assist-estimate")
def assist_estimate(page_id: str, body: Assist, ctx: Owner, request: Request):
    return request.app.state.services.notebook_assistance.estimate(ctx, page_id, body.model_dump())


def study(request):
    return request.app.state.services.notebook_study


@router.post("/notebooks/pages/{page_id}/study-guide/estimate")
def study_guide_estimate(page_id: str, body: StudyFromPage, ctx: Owner, request: Request):
    """Snapshots the page as a source (no model call) and prices the guide before asking."""
    return study(request).guide_estimate(ctx, page_id, body.model_dump())


@router.post("/notebooks/pages/{page_id}/study-guide", status_code=202)
def study_guide(page_id: str, body: StudyFromPage, ctx: Owner, request: Request):
    return study(request).guide(ctx, page_id, body.model_dump())


@router.get("/notebooks/pages/{page_id}/study-guides")
def study_guides(page_id: str, ctx: Owner, request: Request):
    return {"items": study(request).guides(ctx, page_id)}


@router.post("/notebooks/pages/{page_id}/recall-questions", status_code=202)
def recall_questions(page_id: str, body: StudyFromPage, ctx: Owner, request: Request):
    return study(request).recall_questions(ctx, page_id, body.model_dump())
