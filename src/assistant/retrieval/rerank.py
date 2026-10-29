"""An optional local reranker (memory research R18, D6).

A cross-encoder reads the question and each candidate passage together and scores how well
the passage answers it, which orders the top few better than either word or meaning search
alone. It is off unless ASSISTANT_RERANKER_URL points at a local server that speaks the common
`/rerank` API (Hugging Face text-embeddings-inference, Infinity, or llama.cpp's
`--reranking` server running a small model such as bge-reranker-v2-m3 or Qwen3-Reranker-0.6B):

    POST {url}/rerank  {"query": "...", "texts": ["...", ...]}
    -> [{"index": 0, "score": 0.93}, ...]   or   {"results": [{"index": 0, "relevance_score": ...}]}

It gets TIMEOUT_SECONDS per call and stays quiet for a minute after a failure, so a stopped
server never slows search: the order is then exactly what it was. Keep it on only if
`python -m evals.retrieval --compare` shows it helps on his library.
"""

from __future__ import annotations

import logging
import time

import httpx2

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 0.3
COOLDOWN_SECONDS = 60.0
MAX_TEXT = 2_000
TOP = 12  # only the best few candidates are worth a second look


class HttpReranker:
    def __init__(self, url: str, client=None) -> None:
        self.url = url.rstrip("/")
        self._client = client
        self._quiet_until = 0.0

    def order(self, query: str, texts: list[str]) -> list[int] | None:
        """Indexes of `texts`, best first, or None when the reranker can't answer now."""
        if len(texts) < 2 or time.monotonic() < self._quiet_until:
            return None
        body = {"query": query, "texts": [t[:MAX_TEXT] for t in texts], "documents": None}
        body["documents"] = body["texts"]
        client = self._client or httpx2.Client(timeout=httpx2.Timeout(TIMEOUT_SECONDS))
        try:
            response = client.post(f"{self.url}/rerank", json=body)
            response.raise_for_status()
            data = response.json()
            items = data.get("results", []) if isinstance(data, dict) else data
            scored = {int(i["index"]): float(i.get("score", i.get("relevance_score")))
                      for i in items}  # fmt: skip
            if set(scored) != set(range(len(texts))):
                raise ValueError("the reranker did not score every text")
            return sorted(scored, key=lambda i: -scored[i])
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.info("reranker unavailable for %ss: %s", COOLDOWN_SECONDS, exc)
            self._quiet_until = time.monotonic() + COOLDOWN_SECONDS
            return None
        finally:
            if self._client is None:
                client.close()


_reranker: HttpReranker | None = None


def configure(reranker: HttpReranker | None) -> None:
    global _reranker
    _reranker = reranker


def current() -> HttpReranker | None:
    return _reranker


def build(url: str | None) -> HttpReranker | None:
    return HttpReranker(url) if url and url != "off" else None


def apply(query: str, hits: list, text) -> list:
    """`hits` reordered by the reranker when one is on; the rest keep their order. Exact
    title or ID matches (score 4 and up) stay first."""
    reranker = current()
    if reranker is None or len(hits) < 2:
        return hits
    exact = [h for h in hits if getattr(h, "score", 0) >= 4]
    rest = [h for h in hits if getattr(h, "score", 0) < 4]
    head, tail = rest[:TOP], rest[TOP:]
    order = reranker.order(query, [text(h) for h in head])
    if order is None:
        return hits
    return exact + [head[i] for i in order] + tail
