"""Brave Search, for research on models without provider search (V4 task I1).

One call to the official Brave Search API per search, with the key from the environment
(ASSISTANT_BRAVE_API_KEY or BRAVE_API_KEY). Results are titles, links and short snippets;
the app's own page reader (research/web.py) reads a page when the model asks for one.
"""

from __future__ import annotations

import httpx

from assistant.core.contracts import DomainError

ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
RESULTS = 5
SNIPPET_CHARS = 400


class BraveSearch:
    name = "brave"

    def __init__(
        self,
        api_key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.api_key = api_key
        self.transport = transport
        self.timeout = timeout

    async def search(self, query: str) -> list[dict]:
        """Up to RESULTS web results: {title, url, snippet}. DomainError("search_failed")
        when Brave cannot answer."""
        try:
            async with httpx.AsyncClient(transport=self.transport, timeout=self.timeout) as client:
                response = await client.get(
                    ENDPOINT,
                    params={"q": query, "count": RESULTS, "safesearch": "moderate"},
                    headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"},
                )
        except httpx.HTTPError:
            raise DomainError("search_failed", "The web search could not be reached.") from None
        if response.status_code == 401 or response.status_code == 403:
            raise DomainError("search_failed", "The Brave Search key was refused.")
        if response.status_code == 429:
            raise DomainError("search_failed", "Brave Search is rate limiting; try later.")
        if response.status_code != 200:
            raise DomainError("search_failed", f"Brave Search answered {response.status_code}.")
        try:
            found = response.json().get("web", {}).get("results", [])
        except ValueError:
            raise DomainError("search_failed", "Brave Search sent an unreadable answer.") from None
        return [
            {
                "title": str(r.get("title", ""))[:300],
                "url": str(r.get("url", "")),
                "snippet": _plain(str(r.get("description", "")))[:SNIPPET_CHARS],
            }
            for r in found[:RESULTS]
            if r.get("url")
        ]


def _plain(text: str) -> str:
    # Brave marks matches with <strong>; the model gets plain text.
    return text.replace("<strong>", "").replace("</strong>", "")
