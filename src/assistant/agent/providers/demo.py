"""The demo model: no credentials, no network, no charge.

By default it answers with a short canned reply that names what it was asked. Tests and
the agent loop can give it a script: one list of events per call, in order, so it can
emit tool calls and usage exactly as a live model would.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterable

from assistant.agent.contracts import Capabilities, ModelEvent, ModelRequest

DEMO_MODEL = "demo"


def demo_reply(request: ModelRequest) -> str:
    last = request.messages[-1].plain_text().strip() if request.messages else ""
    excerpt = last if len(last) <= 80 else last[:77] + "..."
    return (
        f'Demo mode is on, so no model was called. You said: "{excerpt}". '
        "Connect a model in settings to get real answers."
    )


class DemoModel:
    model = DEMO_MODEL
    capabilities = Capabilities(native_tools=True, usage=True, conservative_quote=True)

    def __init__(
        self, script: Iterable[list[ModelEvent]] | None = None, delay: float = 0.0
    ) -> None:
        self._script = list(script) if script is not None else None
        self._delay = delay
        self.requests: list[ModelRequest] = []

    @property
    def dispatches(self) -> int:
        return len(self.requests)

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        if self._script is not None:
            if not self._script:
                yield ModelEvent(
                    "failed",
                    {
                        "code": "script_exhausted",
                        "message": "No scripted reply.",
                        "retryable": False,
                    },
                )
                return
            events = self._script.pop(0)
        else:
            words = demo_reply(request).split(" ")
            events = [
                ModelEvent("text_delta", {"text": w if i == 0 else " " + w})
                for i, w in enumerate(words)
            ]
            events += [ModelEvent("usage", _free_usage()), ModelEvent("completed", {})]
        for event in events:
            if self._delay:
                await asyncio.sleep(self._delay)
            yield event


def _free_usage() -> dict:
    return {"parts": [{"model": DEMO_MODEL, "free": True}], "web_searches": 0, "final": True}
