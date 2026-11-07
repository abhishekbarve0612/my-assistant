"""Auth routes, the owner dependency, and the mutation guard.

Every mutation must carry `X-Assistant-Request: 1` (a simple cross-site form cannot set
it), and if the browser sends an Origin, it must name an allowed host. This holds on
loopback too: a page on another site must not be able to change the owner's data.
"""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware

from assistant.core.contracts import DomainError, OwnerContext
from assistant.identity.service import ABSOLUTE_LIMIT, IdentityService

SESSION_COOKIE = "assistant_session"
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class MutationGuard(BaseHTTPMiddleware):
    def __init__(self, app, allowed_hosts: list[str]) -> None:
        super().__init__(app)
        self.allowed_hosts = {h.lower() for h in allowed_hosts}

    async def dispatch(self, request: Request, call_next):
        if request.method in MUTATING_METHODS:
            if request.headers.get("x-assistant-request") != "1":
                return _forbidden("This change must come from the assistant app.")
            origin = request.headers.get("origin")
            if (
                origin is not None
                and "*" not in self.allowed_hosts
                and (urlsplit(origin).hostname or "") not in self.allowed_hosts
                and not _bearer_capture(request)
            ):
                return _forbidden("This change came from another site.")
        return await call_next(request)


def _bearer_capture(request: Request) -> bool:
    """A save from the browser extension: its Origin is the extension's own, and it proves
    itself with a capture token rather than a cookie, so another site cannot forge it. The
    capture route reads only that token (V4 task K)."""
    return (
        request.method == "POST"
        and request.url.path == "/api/v1/capture"
        and (request.headers.get("authorization") or "").startswith("Bearer ")
    )


def _forbidden(message: str) -> JSONResponse:
    return JSONResponse(DomainError("forbidden", message).to_json(), status_code=403)


def identity(request: Request) -> IdentityService:
    return request.app.state.services.identity


FORWARDED_HEADERS = ("x-forwarded-for", "forwarded")


def is_local(request: Request) -> bool:
    """A request straight from this Mac to a loopback bind. Anything a proxy forwarded (such
    as `tailscale serve` for the phone), or sent for the phone's host name, is remote and
    needs a signed-in session."""
    settings = request.app.state.settings
    if not settings.is_loopback:
        return False
    if any(name in request.headers for name in FORWARDED_HEADERS):
        return False
    host = (request.url.hostname or "").lower()
    return not (settings.phone_host and host == settings.phone_host)


def require_owner(request: Request) -> OwnerContext:
    service = identity(request)
    if is_local(request):
        return service.local_context()
    return service.authenticate(request.cookies.get(SESSION_COOKIE, ""))


Owner = Annotated[OwnerContext, Depends(require_owner)]


class LoginBody(BaseModel):
    passphrase: str


router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/session")
def session(request: Request) -> dict:
    if is_local(request):
        return {"mode": "loopback", "authenticated": True}
    try:
        require_owner(request)
    except DomainError:
        return {"mode": "login", "authenticated": False}
    return {"mode": "login", "authenticated": True}


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response) -> dict:
    token = identity(request).login(body.passphrase)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(ABSOLUTE_LIMIT.total_seconds()),
        httponly=True,
        # Secure everywhere except this Mac's own plain-http loopback.
        secure=not is_local(request),
        samesite="lax",
        path="/",
    )
    return {"ok": True}


@router.post("/logout")
def logout(ctx: Owner, request: Request, response: Response) -> dict:
    identity(request).logout(ctx)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
