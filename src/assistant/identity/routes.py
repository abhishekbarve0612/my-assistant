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
            if origin is not None and (urlsplit(origin).hostname or "") not in self.allowed_hosts:
                return _forbidden("This change came from another site.")
        return await call_next(request)


def _forbidden(message: str) -> JSONResponse:
    return JSONResponse(DomainError("forbidden", message).to_json(), status_code=403)


def identity(request: Request) -> IdentityService:
    return request.app.state.services.identity


def require_owner(request: Request) -> OwnerContext:
    service = identity(request)
    if request.app.state.settings.is_loopback:
        return service.local_context()
    return service.authenticate(request.cookies.get(SESSION_COOKIE, ""))


Owner = Annotated[OwnerContext, Depends(require_owner)]


class LoginBody(BaseModel):
    passphrase: str


router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/session")
def session(request: Request) -> dict:
    if request.app.state.settings.is_loopback:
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
        # Secure everywhere except loopback development over plain http.
        secure=not request.app.state.settings.is_loopback,
        samesite="lax",
        path="/",
    )
    return {"ok": True}


@router.post("/logout")
def logout(ctx: Owner, request: Request, response: Response) -> dict:
    identity(request).logout(ctx)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
