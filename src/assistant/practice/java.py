"""Finding a Java method's body without a parser, so a task can blank it.

Comments, string and char literals and text blocks are masked first, so braces and names
inside them never count. A declaration is a name followed by "(", sitting directly in a class
body (not inside another method), whose parameter list is followed by an optional throws
clause and "{". Calls like `foo.pay(` or `new Pay(` never match: the token before the name
must be part of a type (a word, ">" or "]"), and not `new`, `return` or a dot.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_TYPE_DECL = re.compile(r"\b(class|interface|enum|record)\s+([A-Za-z_][A-Za-z0-9_]*)")
_NOT_TYPE_WORDS = {"new", "return", "throw", "else", "case", "yield", "assert"}
_CONTROL_WORDS = {"if", "for", "while", "switch", "catch", "synchronized", "try"}


@dataclass(frozen=True)
class Method:
    name: str
    owner: str  # the innermost class, record, enum or interface it belongs to
    decl_start: int  # first character of the line the declaration starts on
    open_brace: int
    close_brace: int
    returns_value: bool

    def body(self, source: str) -> str:
        return source[self.open_brace + 1 : self.close_brace]

    def text(self, source: str) -> str:
        return source[self.decl_start : self.close_brace + 1]


def mask(source: str) -> str:
    """The source with comments and literals blanked to spaces (newlines kept), same length."""
    out = list(source)
    i, n = 0, len(source)

    def blank(start: int, end: int) -> None:
        for k in range(start, min(end, n)):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        two = source[i : i + 2]
        if two == "//":
            end = source.find("\n", i)
            end = n if end < 0 else end
            blank(i, end)
            i = end
        elif two == "/*":
            end = source.find("*/", i + 2)
            end = n if end < 0 else end + 2
            blank(i, end)
            i = end
        elif source.startswith('"""', i):
            end = source.find('"""', i + 3)
            end = n if end < 0 else end + 3
            blank(i + 1, end - 1)
            i = end
        elif source[i] in "\"'":
            quote, j = source[i], i + 1
            while j < n and source[j] != quote and source[j] != "\n":
                j += 2 if source[j] == "\\" else 1
            blank(i + 1, j)
            i = j + 1
        else:
            i += 1
    return "".join(out)


def _matching(masked: str, open_at: int, opening: str, closing: str) -> int:
    depth = 0
    for k in range(open_at, len(masked)):
        if masked[k] == opening:
            depth += 1
        elif masked[k] == closing:
            depth -= 1
            if depth == 0:
                return k
    raise ValueError(f"unbalanced {opening}{closing} from offset {open_at}")


def _type_bodies(masked: str) -> list[tuple[str, int, int]]:
    """(name, open brace, close brace) for every class-like declaration."""
    bodies = []
    for found in _TYPE_DECL.finditer(masked):
        brace = masked.find("{", found.end())
        semi = masked.find(";", found.end())
        if brace < 0 or (0 <= semi < brace and found.group(1) != "record"):
            continue
        # A record's header has parentheses; skip to the "{" after them.
        bodies.append((found.group(2), brace, _matching(masked, brace, "{", "}")))
    return bodies


def methods(source: str) -> list[Method]:
    """Every method and constructor with a body, in source order."""
    masked = mask(source)
    bodies = _type_bodies(masked)
    found: list[Method] = []
    for match in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", masked):
        name = match.group(1)
        if name in _NOT_TYPE_WORDS or name in _CONTROL_WORDS:
            continue
        start = match.start(1)
        owner = _owner_at(bodies, start)
        if owner is None or _depth_in(masked, owner[1], start) != 1:
            continue
        before = masked[:start].rstrip()
        constructor = name == owner[0]
        if not constructor and not (before and (before[-1].isalnum() or before[-1] in "_>]")):
            continue
        prev_word = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", before)
        if prev_word and prev_word.group(1) in _NOT_TYPE_WORDS:
            continue
        paren = match.end() - 1
        close_paren = _matching(masked, paren, "(", ")")
        rest = masked[close_paren + 1 :]
        tail = re.match(r"\s*(throws\s+[\w.,\s<>]+?)?\s*([{;=])", rest)
        if not tail or tail.group(2) != "{":
            continue
        open_brace = close_paren + 1 + tail.end() - 1
        close_brace = _matching(masked, open_brace, "{", "}")
        line_start = masked.rfind("\n", 0, start) + 1
        head = masked[line_start:start]
        # Annotations or modifiers on earlier lines belong to the declaration too.
        decl_start = _declaration_start(masked, line_start)
        returns_value = not constructor and not re.search(r"\bvoid\b", head)
        found.append(Method(name, owner[0], decl_start, open_brace, close_brace, returns_value))
    return found


def _declaration_start(masked: str, line_start: int) -> int:
    """Back up over annotation lines (@Override, @Transactional...) above the signature."""
    start = line_start
    while start > 0:
        prev_start = masked.rfind("\n", 0, start - 1) + 1
        line = masked[prev_start : start - 1].strip()
        if line.startswith("@"):
            start = prev_start
        else:
            break
    return start


def _owner_at(bodies: list[tuple[str, int, int]], pos: int) -> tuple[str, int, int] | None:
    inside = [b for b in bodies if b[1] < pos < b[2]]
    return max(inside, key=lambda b: b[1]) if inside else None


def _depth_in(masked: str, open_brace: int, pos: int) -> int:
    depth = 0
    for ch in masked[open_brace:pos]:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
    return depth


def find(source: str, name: str, owner: str | None = None, nth: int = 1) -> Method:
    matches = [m for m in methods(source) if m.name == name and (owner is None or m.owner == owner)]
    if len(matches) < nth:
        where = f" in {owner}" if owner else ""
        raise LookupError(f"no method {name}{where}" + (f" (number {nth})" if nth > 1 else ""))
    return matches[nth - 1]


def blank(source: str, method: Method, todo_lines: list[str], tag: str) -> str:
    """Replace a method's body with TODO comments (and a throw when it must return a value)."""
    sig_line = source[method.decl_start : method.open_brace]
    indent = re.match(r"[ \t]*", sig_line.split("\n")[-1] if sig_line else "").group(0)
    inner = indent + "    "
    lines = [f"{inner}// {line}" if line else f"{inner}//" for line in todo_lines]
    if method.returns_value:
        lines.append(f'{inner}throw new UnsupportedOperationException("{tag}");')
    return (
        source[: method.open_brace + 1]
        + "\n"
        + "\n".join(lines)
        + "\n"
        + indent
        + source[method.close_brace :]
    )
