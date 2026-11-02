"""A distractor library for the harder retrieval set (memory research R13).

About 2,000 short sections on nearby topics, made deterministically (same seed, same text),
that reuse the test library's vocabulary: caches, indexes, threads, locks, keys, retries. A
search that only counts shared words gets lost among them; one that finds meaning shouldn't.
Nothing here answers a test question: the sections mix terms on purpose but never explain the
mechanisms the 30 real sections explain.
"""

from __future__ import annotations

import random
from pathlib import Path

SEED = 29_10_2026
FILES = 40
SECTIONS = 50  # per file: 2,000 sections in all

_TOPICS = [
    "browser storage", "mobile app builds", "log shipping", "image resizing", "email delivery",
    "search ranking", "feature flags", "invoice exports", "CI pipelines", "DNS records",
    "dashboard charts", "audio streaming", "translation files", "backup rotation",
    "printer queues", "calendar sync", "game physics", "PDF rendering", "map tiles",
    "chat moderation", "sensor readings", "video thumbnails", "spreadsheet formulas",
    "notification badges", "release notes", "API documentation", "font loading",
    "payroll reports", "warehouse scanners", "ticket triage", "survey forms", "SEO audits",
    "code formatting", "keyboard shortcuts", "dark mode themes", "time zone display",
    "license checks", "file uploads", "address autocomplete", "accessibility reviews",
]
_NOUNS = [
    "cache", "index", "thread", "lock", "key", "queue", "pool", "request", "server", "client",
    "token", "bucket", "shard", "row", "table", "stack", "heap", "graph", "node", "edge",
    "profile", "bean", "proxy", "endpoint", "health", "retry", "timeout", "batch", "window",
    "snapshot", "replica", "partition", "session", "header", "version", "field", "counter",
]
_VERBS = [
    "updates", "skips", "refreshes", "loads", "drops", "rebuilds", "checks", "copies",
    "renames", "groups", "logs", "formats", "counts", "sorts", "waits for", "marks",
]
_ADJECTIVES = [
    "nightly", "manual", "older", "shared", "temporary", "default", "regional", "optional",
    "large", "small", "legacy", "hidden", "public", "draft", "weekly", "cached",
]
_SENTENCES = [
    "In {topic}, the team {verb} the {adj} {noun} before each release.",
    "A {adj} {noun} in {topic} is easier to read when it {verb} the {noun2} list.",
    "Our {topic} setup {verb} the {noun} and keeps the {adj} {noun2} for a week.",
    "For {topic}, ask support before changing the {noun} or the {noun2}.",
    "The {adj} {noun} screen in {topic} shows which {noun2} was used last.",
    "When the {noun} is missing, {topic} falls back to the {adj} {noun2}.",
    "Reviewers of {topic} check that every {noun} has a {adj} {noun2} label.",
    "Most questions about {topic} come from the {adj} {noun} page and its {noun2}.",
]


def sections(seed: int = SEED) -> dict[str, str]:
    """{file name: markdown} for the whole distractor library."""
    rng = random.Random(seed)
    out: dict[str, str] = {}
    for f in range(FILES):
        topic = _TOPICS[f % len(_TOPICS)]
        lines = [f"# Notes on {topic} ({f + 1})", ""]
        for s in range(SECTIONS):
            noun, noun2 = rng.sample(_NOUNS, 2)
            lines.append(f"## {rng.choice(_ADJECTIVES).title()} {noun} {s + 1}")
            lines.append("")
            body = [
                rng.choice(_SENTENCES).format(
                    topic=topic, verb=rng.choice(_VERBS), adj=rng.choice(_ADJECTIVES),
                    noun=rng.choice([noun, *rng.sample(_NOUNS, 2)]), noun2=noun2,
                )  # fmt: skip
                for _ in range(3)
            ]
            lines += [" ".join(body), ""]
        out[f"distractor_{f + 1:02d}.md"] = "\n".join(lines)
    return out


def write(folder: Path, seed: int = SEED) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, text in sections(seed).items():
        path = folder / name
        path.write_text(text, "utf-8")
        paths.append(path)
    return paths
