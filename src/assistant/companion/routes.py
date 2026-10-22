"""Phone companion routes: push subscriptions for this device. Bodies carry the request ID."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from assistant.companion.push import PushService
from assistant.identity.routes import Owner

RequestId = Field(min_length=1, max_length=128)


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=256)
    auth: str = Field(max_length=64)


class Subscribe(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: SubscriptionKeys
    request_id: str = RequestId


class Unsubscribe(BaseModel):
    endpoint: str = Field(max_length=2048)
    request_id: str = RequestId


class RequestOnly(BaseModel):
    request_id: str = RequestId


TEST_MESSAGE = {
    "title": "Assistant",
    "body": "Notifications work on this device.",
    "url": "/settings",
    "tag": "push-test",
}


def push(request: Request) -> PushService:
    return request.app.state.services.push


router = APIRouter(prefix="/companion")


@router.get("/push")
def push_status(ctx: Owner, request: Request) -> dict:
    return push(request).status(ctx)


@router.post("/push-subscriptions")
def subscribe(body: Subscribe, ctx: Owner, request: Request) -> dict:
    return push(request).subscribe(
        ctx, body.endpoint, body.keys.p256dh, body.keys.auth, body.request_id
    )


@router.delete("/push-subscriptions")
def unsubscribe(body: Unsubscribe, ctx: Owner, request: Request) -> dict:
    return push(request).unsubscribe(ctx, body.endpoint, body.request_id)


@router.post("/push-test")
def push_test(body: RequestOnly, ctx: Owner, request: Request) -> dict:
    """Send a test notification to every device that has notifications on."""
    return push(request).send(ctx.owner_id, TEST_MESSAGE)
