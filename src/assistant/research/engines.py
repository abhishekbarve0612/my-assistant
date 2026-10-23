"""Free and cheap web search engines beside Brave: SearXNG and Tavily.

- SearXNG is an open-source metasearch server the owner runs on the Mac (no key, no cost).
  It asks Google, Bing, DuckDuckGo and others and merges their results; its JSON output
  must be switched on in its settings.yml (`search: formats: [html, json]`).
- Tavily is a hosted search API with a free monthly allowance (no card needed).

Each returns the same shape as BraveSearch: up to RESULTS {title, url, snippet}, or
DomainError("search_failed") so the caller can try the next engine.
"""

from __future__ import annotations

import httpx

from assistant.core.contracts import DomainError
from assistant.research.brave import RESULTS, SNIPPET_CHARS

TAVILY_ENDPOINT = "https://api.tavily.com/search"


def _results(found: list, snippet_key: str) -> list[dict]:
    return [
        {
            "title": str(r.get("title", ""))[:300],
            "url": str(r.get("url", "")),
            "snippet": str(r.get(snippet_key) or "")[:SNIPPET_CHARS],
        }
        for r in found
        if isinstance(r, dict) and str(r.get("url", "")).startswith(("http://", "https://"))
    ][:RESULTS]


class SearxngSearch:
    name = "searxng"

    def __init__(
        self,
        base_url: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout

    async def search(self, query: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=self.timeout) as client:
                response = await client.get(
                    f"{self.base_url}/search",
                    params={"q": query, "format": "json", "safesearch": 1},
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError:
            raise DomainError("search_failed", "SearXNG could not be reached.") from None
        if response.status_code == 403:
            raise DomainError(
                "search_failed", "SearXNG refused JSON: add json to search.formats in settings.yml."
            )
        if response.status_code != 200:
            raise DomainError("search_failed", f"SearXNG answered {response.status_code}.")
        try:
            found = response.json().get("results", [])
        except ValueError:
            raise DomainError("search_failed", "SearXNG sent an unreadable answer.") from None
        results = _results(found, "content")
        if not results:
            # Its engines may all be rate limited at once; let the next engine try.
            raise DomainError("search_failed", "SearXNG found nothing.")
        return results


class TavilySearch:
    name = "tavily"

    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.api_key = api_key
        self.transport = transport
        self.timeout = timeout

    async def search(self, query: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=self.timeout) as client:
                response = await client.post(
                    TAVILY_ENDPOINT,
                    json={"query": query, "max_results": RESULTS, "search_depth": "basic"},
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
        except httpx.HTTPError:
            raise DomainError("search_failed", "Tavily could not be reached.") from None
        if response.status_code in (401, 403):
            raise DomainError("search_failed", "The Tavily key was refused.")
        if response.status_code in (429, 432, 433):
            raise DomainError("search_failed", "Tavily's allowance is used up for now.")
        if response.status_code != 200:
            raise DomainError("search_failed", f"Tavily answered {response.status_code}.")
        try:
            found = response.json().get("results", [])
        except ValueError:
            raise DomainError("search_failed", "Tavily sent an unreadable answer.") from None
        return _results(found, "content")
