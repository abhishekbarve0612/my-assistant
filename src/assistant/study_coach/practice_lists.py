"""Read owner-supplied practice lists and keep problem links tied to their source."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import ipaddress
import re
from pathlib import PurePath
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

import html5lib
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from assistant.core.contracts import DomainError
from assistant.dsa.leetcode import HOST, slugify
from assistant.research.fetch import PublicFetcher, check_url, is_public
from assistant.sources.models import MAX_DOCUMENT_BYTES, MAX_PDF_PAGES
from assistant.sources.pdf import extract_pdf
from assistant.study_coach.dsa import catalog_details

MAX_PROBLEMS = 500
MAX_LISTS = 20
MAX_TEXT_CHARS = 200_000
FILE_KINDS = {
    ".csv": "csv", ".tsv": "tsv", ".txt": "text", ".md": "text", ".pdf": "pdf",
}
_TABULAR_TYPES = {"text/csv": "csv", "text/tab-separated-values": "tsv"}
_LINK = re.compile(r"https?://[^\s<>()\[\]\"']+", re.I)
_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", re.I)
_PREFIX = re.compile(r"^(?:[-*•☐]\s+|\d{1,5}[.)]\s+|\[[ xX]\]\s+)+")
_DIFFICULTIES = {"easy": "Easy", "medium": "Medium", "hard": "Hard"}
_COLUMNS = {
    "title": {"name", "title", "problem", "problem title", "problem name", "question", "exercise"},
    "url": {"link", "url", "problem link", "problem url", "leetcode", "leetcode link"},
    "difficulty": {"level", "difficulty"},
    "topics": {"topic", "topics", "tag", "tags", "pattern", "category"},
}
_IGNORED = {"problem list", "practice list", "problem", "problems", "question", "questions"}


def file_kind(filename: str) -> str:
    kind = FILE_KINDS.get(PurePath(filename).suffix.lower())
    if not kind:
        raise DomainError("invalid", "Choose a CSV, TSV, PDF, Markdown or text file.")
    return kind


def problem_url(value: str) -> str | None:
    url = value.strip().rstrip(".,;")
    try:
        _, host, _ = check_url(url)
        if any(char.isspace() for char in url) or "\\" in url:
            return None
        if host.rstrip(".").lower().endswith((".local", ".localhost")) or host == "localhost":
            return None
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            literal = None
        if literal is not None and not is_public(host):
            return None
        parts = urlsplit(url)
    except (DomainError, ValueError):
        return None
    if host.lower() in {HOST, f"www.{HOST}"}:
        if match := re.match(r"^/problems/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/|$)", parts.path, re.I):
            return f"https://{HOST}/problems/{match[1].lower()}/"
    return urlunsplit(parts._replace(fragment=""))


def _problem(title="", url="", difficulty="", topics="") -> dict | None:
    title = " ".join(_PREFIX.sub("", title.strip()).split()).strip(" -–—|#")
    url = problem_url(url) if url else None
    slug = None
    if url and url.startswith(f"https://{HOST}/problems/"):
        slug = urlsplit(url).path.split("/")[2]
    if not title and url:
        name = slug or urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
        title = name.replace("-", " ").title()
    if not title or title.casefold() in _IGNORED or not any(char.isalpha() for char in title):
        return None
    details = catalog_details(slug or slugify(title))
    if details and not url:
        slug = slugify(title)
        url = f"https://{HOST}/problems/{slug}/"
    key = slug or hashlib.sha256((url or title.casefold()).encode()).hexdigest()[:24]
    return {
        "id": key, "title": title[:200], "url": url,
        "difficulty": _DIFFICULTIES.get(
            difficulty.strip().casefold(), details[1] if details else None,
        ),
        "topics": " ".join(topics.split())[:160] or (details[2] if details else ""),
    }


def _columns(row: list[str]) -> dict[str, int]:
    columns = {}
    for index, cell in enumerate(row):
        label = " ".join(cell.strip().casefold().replace("_", " ").split())
        for key, aliases in _COLUMNS.items():
            if label in aliases and key not in columns:
                columns[key] = index
    return columns


def _line(line: str) -> dict | None:
    if match := _MARKDOWN_LINK.search(line):
        return _problem(match[1], match[2])
    if match := _LINK.search(line):
        title = line[:match.start()].strip().rstrip("(｜|: -")
        return _problem(title, match[0])
    if not line or line.startswith("#") or re.fullmatch(r"[-|:\s]+", line):
        return None
    return _problem(line)


def _rows(rows: list[list[str]]) -> list[dict]:
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return []
    headings = _columns(rows[0])
    records = []
    for row in rows[1:] if "title" in headings or "url" in headings else rows:
        if "title" in headings or "url" in headings:
            problem = _problem(**{key: row[i] for key, i in headings.items() if i < len(row)})
        else:
            url = next((cell.strip() for cell in row if _LINK.fullmatch(cell.strip())), "")
            content = [
                cell for cell in row if cell.strip() != url and not cell.strip().isdigit()
                and cell.strip().casefold() not in _DIFFICULTIES
            ]
            difficulty = next((c for c in row if c.strip().casefold() in _DIFFICULTIES), "")
            problem = _problem(
                content[0] if content else "", url, difficulty, ", ".join(content[1:]),
            )
        if problem:
            records.append(problem)
    return records


def _text_problems(text: str, kind: str) -> list[dict]:
    if len(text) > MAX_TEXT_CHARS:
        raise DomainError("too_large", "Practice lists can contain up to 200,000 characters.")
    first = next((line for line in text.splitlines() if line.strip()), "")
    if kind in {"csv", "tsv"} or any(
        _columns(next(csv.reader([first], delimiter=delimiter))) and delimiter in first
        for delimiter in (",", "\t")
    ):
        delimiter = "\t" if kind == "tsv" or (kind != "csv" and "\t" in first) else ","
        return _rows(list(csv.reader(io.StringIO(text), delimiter=delimiter)))
    if "|" in first and _columns(first.strip("|").split("|")):
        rows = [line.strip().strip("|").split("|") for line in text.splitlines() if "|" in line]
        return _rows([row for row in rows if not all(re.fullmatch(r"[-:\s]*", c) for c in row)])
    return [problem for line in text.splitlines() if (problem := _line(line.strip()))]


def _html_problems(data: bytes, base: str) -> list[dict]:
    root = html5lib.parse(data, namespaceHTMLElements=False)
    records = []
    for table in root.iter("table"):
        headings = {}
        for row in table.iter("tr"):
            cells = [cell for cell in row if cell.tag in {"td", "th"}]
            labels = [" ".join("".join(cell.itertext()).split()) for cell in cells]
            if not headings:
                if {"title", "url"} & (columns := _columns(labels)).keys():
                    headings = columns
                continue
            values = {key: labels[index] for key, index in headings.items() if index < len(labels)}
            for key in ("url", "title"):
                if key not in headings or headings[key] >= len(cells):
                    continue
                url = next(
                    (_resolve_link(base, anchor.get("href"))
                     for anchor in cells[headings[key]].iter("a") if anchor.get("href")),
                    None,
                )
                if url:
                    values["url"] = url
                    break
            if problem := _problem(**values):
                records.append(problem)
    for link in root.iter("a"):
        if not link.get("href"):
            continue
        url = _resolve_link(base, link.get("href"))
        if not url or not re.search(
            r"/(?:problems?|challenges?|problemset/problem)/", urlsplit(url).path,
        ):
            continue
        if problem := _problem("".join(link.itertext()), url):
            records.append(problem)
    return records


def _resolve_link(base: str, href: str) -> str | None:
    try:
        return problem_url(urljoin(base, href))
    except ValueError:
        return None


def _pdf_problems(data: bytes) -> list[dict]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DomainError("invalid", "Save an unlocked copy of this PDF and try again.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DomainError(
                "too_large", f"A practice-list PDF can have up to {MAX_PDF_PAGES} pages.",
            )
        lines, linked = [], []
        for page in reader.pages:
            lines.append(page.extract_text(extraction_mode="layout") or "")
            for annotation in page.get("/Annots") or []:
                action = annotation.get_object().get("/A")
                if action and (url := action.get_object().get("/URI")) and isinstance(url, str):
                    if problem := _problem(url=url):
                        linked.append(problem)
    except (
        PdfReadError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError,
    ) as exc:
        raise DomainError("invalid", "This PDF could not be read.") from exc
    text = "\n".join(lines)
    if not text.strip() and not linked:
        text = "\n".join(section.text for section in extract_pdf(data))
    return [*_text_problems(text, "text"), *linked]


def parse_practice_list(kind: str, data: bytes, *, base: str = "") -> list[dict]:
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DomainError("too_large", "Practice-list files can be up to 2 MiB.")
    if kind == "pdf":
        records = _pdf_problems(data)
    elif kind == "html":
        records = _html_problems(data, base)
    else:
        try:
            records = _text_problems(data.decode("utf-8-sig"), kind)
        except (UnicodeError, csv.Error) as exc:
            raise DomainError("invalid", "Save the list as UTF-8 text and try again.") from exc
    problems = {}
    title_keys = {}
    for problem in records:
        key = problem["id"]
        title = problem["title"].casefold()
        same_title = title_keys.get(title)
        if same_title and key != same_title and (
            not problems[same_title]["url"] or not problem["url"]
        ):
            previous = problems.pop(same_title)
            if previous["url"]:
                key = same_title
            problem = {**problem, **{k: v for k, v in previous.items() if v and k != "id"}}
            problem["id"] = key
        title_keys[title] = key
        if key in problems:
            problems[key] = {**problem, **{k: v for k, v in problems[key].items() if v}}
        else:
            problems[key] = problem
        if len(problems) > MAX_PROBLEMS:
            raise DomainError(
                "too_large", f"A practice list can contain up to {MAX_PROBLEMS} problems.",
            )
    if not problems:
        raise DomainError(
            "invalid",
            "No problems found. Try a table with a Problem column or one name or link per line.",
        )
    return list(problems.values())


async def practices_from_link(url: str) -> tuple[str, str, list[dict]]:
    check_url(url)
    url = url.strip()
    parts = urlsplit(url)
    if parts.hostname in {HOST, f"www.{HOST}"} and parts.path.startswith("/problems/"):
        if problem := _problem(url=url):
            return problem["title"], url, [problem]
    target = url
    if parts.hostname == "docs.google.com":
        match = re.fullmatch(r"/spreadsheets/d/([\w-]+)(?:/(?:edit|view))?/?", parts.path)
        if match:
            gid = (parse_qs(parts.fragment or parts.query).get("gid") or ["0"])[0]
            target = f"https://docs.google.com/spreadsheets/d/{match[1]}/export?" + urlencode(
                {"format": "csv", "gid": gid if gid.isdigit() else "0"}
            )
    page = await PublicFetcher(extra_types=_TABULAR_TYPES).fetch(target)
    if page.kind not in {"csv", "tsv", "text", "markdown", "pdf", "html"}:
        raise DomainError("invalid", "Use a public problem sheet, web page, CSV or PDF link.")
    problems = await asyncio.to_thread(
        parse_practice_list, page.kind, page.data, base=page.origin["final_url"],
    )
    return page.name, url, problems


def practice_lists_for(document: dict, track_id: str | None) -> list[dict]:
    return [
        item for item in document.get("practice_lists", [])
        if item["track_id"] == track_id
        and (track_id is not None or item["discussion_id"] == document.get("discussion_id"))
    ]


def ordered_problems(document: dict, lists: list[dict], day: str) -> list[dict]:
    if not lists:
        return []
    problems = {item["id"]: item for source in lists for item in source["problems"]}
    track_id = lists[0]["track_id"]
    last_offered = {}
    for step in document["milestones"]:
        date = step.get("generated_for")
        if step["track_id"] == track_id and date and date < day:
            for problem in step.get("problems", []):
                key = problem.get("url") or problem["title"].casefold()
                last_offered[key] = max(date, last_offered.get(key, ""))
    return sorted(
        problems.values(),
        key=lambda item: (
            last_offered.get(item["url"] or item["title"].casefold(), ""),
            hashlib.sha256(f"{day}:{item['id']}".encode()).digest(),
        ),
    )
