"""Which models the owner can use, and the primary chat model they picked (backend for the
model picker in Settings). Other tiers are set in .env and only shown here."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.agent.catalog import Catalog
from assistant.agent.providers import ModelChoices, check_choice
from assistant.identity.routes import Owner

router = APIRouter()


class PutModelChoice(BaseModel):
    # A catalog id or a provider:model spec; null goes back to the .env default.
    primary: str | None = Field(default=None, max_length=200)


def _catalog(request: Request) -> Catalog:
    return request.app.state.services.model_catalog


def _choices(request: Request) -> ModelChoices:
    return request.app.state.services.model_choices


def _named(catalog: Catalog, name: str | None) -> dict | None:
    """A model name as the API shows it: the catalog entry when it resolves."""
    if not name:
        return None
    try:
        return catalog.describe(catalog.resolve(name))
    except ValueError:
        return {
            "id": name,
            "label": name,
            "available": False,
            "unavailable_reason": "Unknown model.",
        }


def _state(ctx, request: Request) -> dict:
    settings = request.app.state.settings
    catalog = _catalog(request)
    chosen = _choices(request).current(ctx)
    default = settings.primary_model
    in_force = chosen or default
    if not in_force:
        first = catalog.first_available(free_only=True)
        in_force = first.id if first else None
    live = settings.provider_mode == "live"
    used = request.app.state.services.conversations.models.get("conversation")
    return {
        "mode": settings.provider_mode,
        "primary": {
            "chosen": chosen,
            "default": default,
            "model": _named(catalog, in_force),
            # What the next chat call will really use, after any fallback (live mode only).
            "serving": used.pinned().model if live and hasattr(used, "pinned") else None,
            "fallback": _named(catalog, settings.fallback_model),
        },
        # Set in .env; shown so the UI can explain them.
        "stages": {
            "background": _named(catalog, settings.background_model or default),
            "light": _named(catalog, settings.light_model or settings.background_model or default),
            "grading": _named(
                catalog, settings.grading_model or settings.background_model or default
            ),
            "policies": {
                name: _named(catalog, model) for name, model in settings.policy_models.items()
            },
        },
    }


@router.get("/models")
def list_models(ctx: Owner, request: Request) -> dict:
    """Every model in the catalog, free first, with whether it can be used right now."""
    catalog = _catalog(request)
    entries = sorted(catalog.entries, key=lambda e: (e.tier != "free", not e.local))
    return {
        "mode": request.app.state.settings.provider_mode,
        "models": [catalog.describe(e) for e in entries],
    }


@router.get("/settings/model")
def get_model_choice(ctx: Owner, request: Request) -> dict:
    return _state(ctx, request)


@router.put("/settings/model")
def put_model_choice(body: PutModelChoice, ctx: Owner, request: Request) -> dict:
    """Pick the primary chat model; it must be usable now. A model without tools (shown as
    "tools": false) still chats, but without notes, reminders or other tools."""
    if body.primary is None:
        _choices(request).set(ctx, None)
        return _state(ctx, request)
    entry = check_choice(_catalog(request), body.primary)
    _choices(request).set(ctx, entry.id)
    return _state(ctx, request)
