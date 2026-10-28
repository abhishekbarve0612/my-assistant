"""Finding interview questions in the owner's files, and telling repeats from new ones.

The rule-based parser needs no model, so imports work in demo mode. It takes a line as a
question when it carries a question marker ("Q:", "Q3.", "Question 2:"), ends in "?", or is
a list item that starts like a task ("Design a parking lot", "Reverse a linked list").
Lines marked as answers are skipped.

Matching compares content words (stopwords dropped) by overlap, so reordering, numbering,
punctuation and filler words don't make a new question. A question asked in completely
different words still counts as new: there is no semantic search yet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from assistant.sources.html import own_heading
from assistant.sources.models import ExtractedSection

KINDS = ("dsa", "java_spring", "lld", "hld", "hr", "screening", "unsorted")
LEVELS = ("basic", "intermediate", "advanced")
DUPLICATE = 0.85
VERSION = 0.6
MIN_CHARS = 12
MAX_CHARS = 600

_QUESTION_MARK = re.compile(r"^\s*(?:Q(?:uestion)?\s*\d*\s*[.:)\-]|Q\d+\b)\s*", re.IGNORECASE)
_ANSWER_MARK = re.compile(r"^\s*(?:A(?:ns(?:wer)?)?\s*\d*\s*[.:)\-])\s*", re.IGNORECASE)
_LIST_MARK = re.compile(r"^\s*(?:[-*+•]|\d{1,3}[.)]|[a-z][.)])\s+", re.IGNORECASE)
_TASK_START = re.compile(
    r"^(?:design|implement|explain|write|find|describe|compare|given|reverse|count|check|build|"
    r"what|how|why|when|which|difference|differentiate|tell me|walk me|detect|merge|sort|"
    r"return|print|convert|validate|model|create|list)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset(
    "a an the of in on at to for from by with and or is are was were be been being do does did "
    "you your i me my we our it its this that these those there their them they can could would "
    "what whats should will shall may might must as if then than so such into over about "
    "between using use "
    "please briefly also any some all each every one two".split()
)

# Kind rules, checked against the file name and heading first, then the question itself.
_KIND_RULES: list[tuple[str, re.Pattern]] = [
    (
        "hr",
        re.compile(
            r"\b(hr|behaviou?ral|tell me about (yourself|a time)|strengths?|weakness|"
            r"conflict|why do you want|where do you see|salary|notice period)\b",
            re.I,
        ),
    ),
    ("screening", re.compile(r"\b(screening|phone screen|recruiter)\b", re.I)),
    (
        "hld",
        re.compile(
            r"\b(hld|high[- ]level|system design|scal(e|able|ability|ing)|"
            r"distributed|load balanc\w*|sharding|url shortener|rate limiter|cdn|"
            r"microservices?|kafka)\b",
            re.I,
        ),
    ),
    (
        "lld",
        re.compile(
            r"\b(lld|low[- ]level|class diagram|object[- ]oriented|oop|solid|"
            r"design patterns?|singleton|factory|observer|strategy pattern|"
            r"parking lot|vending machine|elevator)\b",
            re.I,
        ),
    ),
    (
        "java_spring",
        re.compile(
            r"\b(java|jvm|jdk|spring|boot|hibernate|jpa|hashmap|"
            r"concurrenthashmap|garbage collect\w*|streams? api|lambda|"
            r"interface|abstract class|exceptions?|threads?|synchronized|"
            r"beans?|dependency injection|annotations?|maven|gradle)\b",
            re.I,
        ),
    ),
    (
        "dsa",
        re.compile(
            r"\b(dsa|arrays?|linked list|trees?|bst|graphs?|dp|dynamic programming|"
            r"sort\w*|binary search|stack|queue|heap|hash ?(table|set)|strings?|"
            r"subarray|substring|recursion|backtracking|two pointers?|"
            r"sliding window|complexity|leetcode|matrix|palindrome|anagram)\b",
            re.I,
        ),
    ),
]


@dataclass(frozen=True)
class Candidate:
    text: str
    heading: str
    location_id: str


def extract_questions(sections: list[ExtractedSection]) -> list[Candidate]:
    found: list[Candidate] = []
    seen: set[str] = set()

    def add(text: str, section: ExtractedSection) -> None:
        text = re.sub(r"\s+", " ", text).strip().strip("*_`").strip()
        key = normalize(text)
        if MIN_CHARS <= len(text) <= MAX_CHARS and len(key.split()) >= 2 and key not in seen:
            seen.add(key)
            found.append(Candidate(text, section.heading, section.location_id))

    for section in sections:
        if own_heading(section.heading).strip().endswith("?"):
            add(_LIST_MARK.sub("", own_heading(section.heading)), section)
        for raw in section.text.split("\n"):
            line = raw.strip()
            if not line or _ANSWER_MARK.match(line):
                continue
            listed = _LIST_MARK.match(line)
            body = line[listed.end() :] if listed else line
            if _ANSWER_MARK.match(body):
                continue
            if marked := _QUESTION_MARK.match(body):
                add(body[marked.end() :], section)
                continue
            if body.endswith("?") or (listed and _TASK_START.match(body)):
                add(body, section)
    return found


def normalize(text: str) -> str:
    text = _QUESTION_MARK.sub("", _LIST_MARK.sub("", text.strip()))
    text = re.sub(r"[^\w\s]", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def content_words(normalized: str) -> frozenset[str]:
    words = normalized.split()
    kept = frozenset(w for w in words if w not in _STOPWORDS)
    return kept or frozenset(words)


def similarity(a: str, b: str) -> float:
    """Overlap of content words between two normalised texts, from 0 to 1."""
    if a == b:
        return 1.0
    wa, wb = content_words(a), content_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def classify(text: str, *context: str) -> str:
    for hint in (*context, text):
        for kind, rule in _KIND_RULES:
            if hint and rule.search(hint):
                return kind
    return "unsorted"


def topic_for(heading: str, source_name: str) -> str:
    topic = own_heading(heading).strip().rstrip("?:").strip() or re.sub(
        r"\.[^.]+$", "", source_name
    )
    return re.sub(r"\s+", " ", topic)[:120]
