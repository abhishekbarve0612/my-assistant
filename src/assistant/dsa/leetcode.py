"""Reading LeetCode problems: the problem list, one problem, and the owner's way of naming one.

LeetCode has no official public API. Its own site loads the problem list from
`/api/problems/all/` and a problem from `/graphql`, and both answer without a login for free
problems. We call them only when the owner opens a problem, one request at a time, with no
cookies and no login, through the same pinned public-address backend as page saving
(research/fetch.py), and only to leetcode.com. Redirects are refused rather than followed.

Every failure comes back as a `LeetCodeError` with a reason the UI can act on: unreachable,
not_found, premium, blocked, changed (the answer no longer has the shape we read), or
too_large. Nothing half-read is ever returned.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field

import httpx
from bs4 import BeautifulSoup, NavigableString, Tag

from assistant.core.contracts import DomainError
from assistant.research.fetch import (
    BlockedAddress,
    PinnedBackend,
    Resolver,
    _transport,
    system_resolver,
)

HOST = "leetcode.com"
INDEX_URL = f"https://{HOST}/api/problems/all/"
GRAPHQL_URL = f"https://{HOST}/graphql"
TIMEOUT_SECONDS = 15.0
MAX_INDEX_BYTES = 8 * 1024 * 1024
MAX_PROBLEM_BYTES = 1024 * 1024
USER_AGENT = "PersonalAssistant/1 (one problem the owner asked for)"
DIFFICULTY = {1: "Easy", 2: "Medium", 3: "Hard"}

QUESTION_QUERY = """
query question($titleSlug: String!) {
  question(titleSlug: $titleSlug) {
    questionFrontendId title titleSlug difficulty isPaidOnly content
    topicTags { name slug }
    hints
    similarQuestions
    exampleTestcaseList
    codeSnippets { langSlug code }
  }
}
""".strip()


class LeetCodeError(Exception):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


@dataclass(frozen=True)
class IndexEntry:
    number: int
    slug: str
    title: str
    difficulty: str
    premium: bool


@dataclass
class Problem:
    """A problem as read, from LeetCode or from text the owner gave."""

    title: str
    statement: str
    examples: list[dict] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    number: int | None = None
    slug: str | None = None
    difficulty: str | None = None
    tags: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    similar: list[dict] = field(default_factory=list)
    starter: dict[str, str] = field(default_factory=dict)
    premium: bool = False


# How the owner names a problem


@dataclass(frozen=True)
class Ref:
    number: int | None = None
    slug: str | None = None
    name: str | None = None


_NUMBER = re.compile(
    r"^(?:leet\s*code|lc)?\s*(?:problem|question)?\s*(?:no\.?|number)?\s*#?\s*(\d{1,5})$"
)
_URL = re.compile(r"(?:https?://)?(?:www\.)?leetcode\.(com|cn)/problems/([a-z0-9-]+)", re.I)


def parse_ref(text: str) -> Ref:
    """ "485", "lc 485", "LeetCode #485", a problem link, or a name like "two sum"."""
    raw = " ".join(str(text).split())
    if not raw:
        raise LeetCodeError("not_found", "Tell me a problem number, link or name.")
    link = _URL.search(raw)
    if link:
        if link.group(1).lower() == "cn":
            raise LeetCodeError("not_found", "leetcode.cn links aren't supported yet.")
        return Ref(slug=link.group(2).lower())
    number = _NUMBER.match(raw.lower())
    if number:
        return Ref(number=int(number.group(1)))
    name = re.sub(r"^(?:leet\s*code|lc)\s+", "", raw, flags=re.I)
    name = re.sub(r"^\d{1,5}[.)]?\s+", "", name)  # "485. Max Consecutive Ones"
    return Ref(name=name)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# The client


class LeetCodeClient:
    def __init__(
        self,
        resolver: Resolver = system_resolver,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self.resolver = resolver
        # Tests pass an httpx.MockTransport; the app uses the pinned public-address backend.
        self.transport = transport
        self.timeout = timeout

    def _client(self) -> httpx.AsyncClient:
        transport = self.transport or _transport(PinnedBackend(self.resolver))
        return httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )

    async def _json(self, method: str, url: str, limit: int, **kwargs) -> object:
        try:
            async with asyncio.timeout(self.timeout):
                async with self._client() as client:
                    async with client.stream(method, url, **kwargs) as response:
                        status = response.status_code
                        if status in (403, 429):
                            raise LeetCodeError(
                                "blocked", "LeetCode is blocking requests right now."
                            )
                        if 300 <= status < 400:
                            raise LeetCodeError(
                                "blocked", "LeetCode sent me somewhere else instead of answering."
                            )
                        if status >= 500:
                            raise LeetCodeError(
                                "unreachable", f"LeetCode answered with an error ({status})."
                            )
                        if status != 200:
                            raise LeetCodeError(
                                "changed", f"LeetCode answered with status {status}."
                            )
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            data += chunk
                            if len(data) > limit:
                                raise LeetCodeError(
                                    "too_large", "LeetCode's answer was larger than expected."
                                )
                        kind = response.headers.get("content-type", "").split(";")[0].strip()
        except TimeoutError:
            raise LeetCodeError("unreachable", "LeetCode took too long to answer.") from None
        except (httpx.HTTPError, DomainError, BlockedAddress, OSError):
            # No network, DNS failing, or an answer that isn't a public address.
            raise LeetCodeError("unreachable", "Couldn't reach LeetCode.") from None
        # Judge by the body, not the label: LeetCode's list answers with JSON under other
        # content types, while a bot check answers with a web page.
        try:
            return json.loads(bytes(data))
        except ValueError:
            pass
        if bytes(data[:512]).lstrip().startswith(b"<"):
            raise LeetCodeError(
                "blocked", f"LeetCode answered with a page instead of data ({kind or 'no type'})."
            )
        raise LeetCodeError("changed", f"LeetCode's answer couldn't be read ({kind or 'no type'}).")

    async def index(self) -> list[IndexEntry]:
        data = await self._json("GET", INDEX_URL, MAX_INDEX_BYTES)
        return parse_index(data)

    async def problem(self, slug: str) -> Problem:
        if not re.fullmatch(r"[a-z0-9-]{1,120}", slug):
            raise LeetCodeError("not_found", "That isn't a LeetCode problem name.")
        data = await self._json(
            "POST",
            GRAPHQL_URL,
            MAX_PROBLEM_BYTES,
            json={"query": QUESTION_QUERY, "variables": {"titleSlug": slug}},
            headers={
                "Content-Type": "application/json",
                "Referer": f"https://{HOST}/problems/{slug}/",
            },
        )
        return parse_question(data)


# Reading LeetCode's answers


def parse_index(data: object) -> list[IndexEntry]:
    try:
        pairs = data["stat_status_pairs"]  # type: ignore[index]
        entries = []
        for pair in pairs:
            stat = pair["stat"]
            number = int(stat["frontend_question_id"])
            entries.append(
                IndexEntry(
                    number=number,
                    slug=str(stat["question__title_slug"]),
                    title=str(stat["question__title"]),
                    difficulty=DIFFICULTY.get(int(pair["difficulty"]["level"]), "Unknown"),
                    premium=bool(pair.get("paid_only")),
                )
            )
    except (KeyError, TypeError, ValueError):
        raise LeetCodeError("changed", "LeetCode's problem list has a new format.") from None
    if not entries:
        raise LeetCodeError("changed", "LeetCode's problem list came back empty.")
    return entries


def parse_question(data: object) -> Problem:
    try:
        question = data["data"]["question"]  # type: ignore[index]
    except (KeyError, TypeError):
        raise LeetCodeError("changed", "LeetCode's problem page has a new format.") from None
    if question is None:
        raise LeetCodeError("not_found", "LeetCode has no problem by that name.")
    try:
        title = str(question["title"])
        number = int(question["questionFrontendId"])
        premium = bool(question.get("isPaidOnly"))
        content = question.get("content")
    except (KeyError, TypeError, ValueError):
        raise LeetCodeError("changed", "LeetCode's problem page has a new format.") from None
    if not content:
        if premium:
            raise LeetCodeError(
                "premium",
                f"{number}. {title} is a premium problem, so I can't fetch it without your login.",
            )
        raise LeetCodeError("changed", "LeetCode sent the problem without its statement.")
    problem = from_text(html_to_text(content), title)
    problem.number = number
    problem.slug = str(question.get("titleSlug") or slugify(title))
    problem.difficulty = question.get("difficulty")
    problem.premium = premium
    problem.tags = [t["name"] for t in question.get("topicTags") or [] if t.get("name")]
    problem.hints = [html_to_text(h) for h in question.get("hints") or [] if h]
    try:
        similar = json.loads(question.get("similarQuestions") or "[]")
    except ValueError:
        similar = []
    problem.similar = [
        {"title": s.get("title"), "slug": s.get("titleSlug"), "difficulty": s.get("difficulty")}
        for s in similar
        if isinstance(s, dict) and s.get("titleSlug")
    ][:8]
    problem.starter = {
        s["langSlug"]: s["code"]
        for s in question.get("codeSnippets") or []
        if s.get("langSlug") in ("java", "typescript", "python3", "cpp", "javascript")
        and s.get("code")
    }
    return problem


# Statement text


def html_to_text(html: str) -> str:
    """LeetCode's statement HTML as plain text with light Markdown: superscripts become ^
    (10<sup>5</sup> is 10^5), code is `code`, list items start with "- "."""
    soup = BeautifulSoup(html, "html.parser")
    out: list[str] = []

    def walk(node) -> None:
        for child in node.children:
            if isinstance(child, NavigableString):
                out.append(str(child).replace("\xa0", " "))
            elif isinstance(child, Tag):
                name = child.name
                if name == "sup":
                    out.append("^" + child.get_text())
                elif name == "sub":
                    out.append("_" + child.get_text())
                elif name == "pre":
                    out.append("\n")
                    walk(child)
                    out.append("\n")
                elif name == "code":
                    out.append("`")
                    walk(child)
                    out.append("`")
                elif name == "li":
                    out.append("\n- ")
                    walk(child)
                elif name in ("p", "div", "ul", "ol"):
                    out.append("\n")
                    walk(child)
                    out.append("\n")
                elif name == "br":
                    out.append("\n")
                elif name == "img":
                    out.append("[image]")
                else:
                    walk(child)

    walk(soup)
    text = "".join(out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_EXAMPLE = re.compile(r"^\s*\**\s*Example\s*(\d+)\s*:?\s*\**\s*:?\s*$", re.I | re.M)
_CONSTRAINTS = re.compile(r"^\s*\**\s*Constraints\s*:?\s*\**\s*:?\s*$", re.I | re.M)
_FOLLOW_UP = re.compile(r"^\s*\**\s*Follow[- ]?up\b", re.I | re.M)
# Where a captured page's statement stops: LeetCode's own page furniture after the problem.
_PAGE_END = re.compile(
    r"^\s*(Seen this question in a real interview|Accepted\s*$|Submissions\s*$|Topics\s*$"
    r"|Companies\s*$|Hint \d+\s*$|Similar Questions\s*$|Discussion \(|Copyright)",
    re.I | re.M,
)


# A captured page starts with LeetCode's furniture before the statement.
_FURNITURE = re.compile(
    r"^\s*(Easy|Medium|Hard|Topics|Companies|Hint|Solved|Attempted|Premium|Description"
    r"|Editorial|Solutions|Submissions|Lock|\d+\.\s.{1,120})\s*$",
    re.I,
)


def from_text(text: str, title: str = "") -> Problem:
    """Statement, examples and constraint lines from a problem's text: LeetCode's own
    content, a pasted problem, or a captured page."""
    text = text.replace("\r\n", "\n").replace("≤", "<=").replace("≥", ">=")
    lines = text.split("\n")
    while lines and (not lines[0].strip() or _FURNITURE.match(lines[0]) or (
        title and lines[0].strip().endswith(title.strip())
    )):  # fmt: skip
        lines.pop(0)
    text = "\n".join(lines)
    first = _EXAMPLE.search(text) or _CONSTRAINTS.search(text)
    end = _PAGE_END.search(text, first.end() if first else 0)
    if end:
        text = text[: end.start()]
    constraints: list[str] = []
    found = _CONSTRAINTS.search(text)
    tail = ""
    if found:
        tail = text[found.end() :]
        text = text[: found.start()]
        follow = _FOLLOW_UP.search(tail)
        lines = tail[: follow.start()] if follow else tail
        for line in lines.splitlines():
            line = line.strip().lstrip("-•* ").replace("`", "").strip()
            if line:
                constraints.append(line)
            if len(constraints) >= 15:
                break
    examples: list[dict] = []
    marks = list(_EXAMPLE.finditer(text))
    statement = text[: marks[0].start()] if marks else text
    for i, mark in enumerate(marks):
        body = text[mark.end() : marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        examples.append(_example(body))
    statement = statement.strip()
    if title and statement.startswith(title):
        statement = statement[len(title) :].lstrip(" .\n")
    follow = _FOLLOW_UP.search(tail) if tail else None
    if follow:
        statement += "\n\n" + tail[follow.start() :].strip()
    return Problem(
        title=title.strip() or _first_line(statement),
        statement=statement,
        examples=[e for e in examples if e["input"] or e["output"]][:6],
        constraints=constraints,
    )


def _example(body: str) -> dict:
    parts = {"input": "", "output": "", "explanation": ""}
    current = None
    for line in body.strip().splitlines():
        label = re.match(
            r"^\s*\**\s*(Input|Output|Explanation)\s*:?\s*\**\s*:?\s*(.*)$", line, re.I
        )
        if label:
            current = label.group(1).lower()
            parts[current] = label.group(2).strip()
        elif current and line.strip():
            parts[current] = (parts[current] + "\n" + line.strip()).strip()
    return parts


def _first_line(text: str) -> str:
    line = text.strip().splitlines()[0] if text.strip() else "Problem"
    return line[:120]
