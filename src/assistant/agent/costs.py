"""Pricing a model call before dispatch and charging it afterwards.

The quote is a conservative upper bound: every UTF-8 byte of the prompt counts as a
token (a byte-level tokenizer never produces more tokens than bytes), plus a fixed
allowance for message framing, at the dearest input rate, with every allowed output token
and every allowed search.
"""

from __future__ import annotations

import json

from assistant.agent.contracts import ModelRequest, allowed_uses
from assistant.usage.pricing import charge_for, quote
from chatty.pricing import UsagePart

# Framing tokens the provider adds around the request and each message.
REQUEST_OVERHEAD_TOKENS = 512
MESSAGE_OVERHEAD_TOKENS = 16
# What one server tool use can add to the input: a page of search results, or one fetched
# page (the adapter caps fetches at FETCH_CONTENT_TOKENS).
SEARCH_RESULT_TOKENS = 12_000
FETCH_CONTENT_TOKENS = 20_000


def input_token_bound(request: ModelRequest) -> int:
    size = sum(len(block.text.encode()) for block in request.system)
    for message in request.messages:
        size += MESSAGE_OVERHEAD_TOKENS
        size += len(json.dumps(message.content, ensure_ascii=False).encode())
    for tool in request.tools:
        size += len(
            json.dumps(
                [tool.name, tool.description, tool.input_schema], ensure_ascii=False
            ).encode()
        )
    size += 256 * len(request.server_tools) + REQUEST_OVERHEAD_TOKENS
    searches, fetches = allowed_uses(request, "web_search"), allowed_uses(request, "web_fetch")
    if not searches + fetches:
        return size
    # The provider samples again after each server tool use, re-reading everything so far,
    # so each use can bill the whole prompt plus every result once more.
    results = searches * SEARCH_RESULT_TOKENS + fetches * FETCH_CONTENT_TOKENS
    return (size + results) * (searches + fetches + 1)


def upper_bound_microusd(model: str, request: ModelRequest, web_searches: int | None = None) -> int:
    """Raises DomainError("unpriced") for a model with no known rate. Search fees default
    to every search the request allows."""
    if web_searches is None:
        web_searches = allowed_uses(request, "web_search")
    return quote(
        model, input_token_bound(request), request.max_output_tokens, web_searches=web_searches
    ).bound()


def usage_parts(usage: dict | None) -> tuple[UsagePart, ...]:
    if not usage:
        return ()
    return tuple(UsagePart(**part) for part in usage.get("parts", []))


def charge_from_usage(usage: dict | None) -> int | None:
    """What a finished call's reported usage costs, or None when it is not fully known."""
    if not usage or not usage.get("final"):
        return None
    parts = usage_parts(usage)
    if not parts:
        return None
    return charge_for(parts, web_searches=int(usage.get("web_searches") or 0))
