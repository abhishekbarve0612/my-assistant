"""The FastAPI application factory. Domain services hang off app.state.services."""

from types import SimpleNamespace

from fastapi import APIRouter, FastAPI

from assistant.config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Assistant", docs_url=None, redoc_url=None)
    app.state.settings = settings
    # Tests replace entries here to inject fakes; later tasks register their services.
    app.state.services = SimpleNamespace()

    api = APIRouter(prefix="/api/v1")

    @api.get("/health")
    def health() -> dict:
        return {"ok": True, "provider_mode": settings.provider_mode}

    app.include_router(api)
    return app
