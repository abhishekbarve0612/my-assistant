"""The safe reader: stored HTML shown as sanitised, inert, semantic content.

Source HTML is kept as it was, privately, for download. What the reader shows is rebuilt
from an explicit allowlist of semantic tags: no scripts, styles, forms, frames, event
handlers, or external resources. Links may only jump within the page and images may
only be inline data. The result is wrapped in the app's own reading stylesheet and a
restrictive content policy, and routes serve it with a sandbox header so it can never
run as an app page.
"""

import html as htmlib
import re

import nh3

TAGS = {
    "a", "abbr", "article", "aside", "b", "blockquote", "br", "caption", "cite", "code",
    "col", "colgroup", "dd", "del", "details", "dfn", "div", "dl", "dt", "em", "figcaption",
    "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "i", "img", "ins",
    "kbd", "li", "main", "mark", "ol", "p", "pre", "q", "s", "samp", "section", "small",
    "span", "strong", "sub", "summary", "sup", "table", "tbody", "td", "tfoot", "th", "thead",
    "time", "tr", "u", "ul", "var",
}  # fmt: skip
# Removed together with everything inside them.
DROPPED = {
    "script", "style", "template", "noscript", "iframe", "object", "embed", "svg", "math",
    "title", "textarea", "select", "button",
}  # fmt: skip
ATTRIBUTES = {
    "*": {"id", "title", "lang", "dir"},
    "a": {"href"},
    "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan", "scope"},
    "ol": {"start", "reversed"},
    "time": {"datetime"},
}
_DATA_IMAGE = re.compile(r"^data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=\s]+$")

# The meta copy travels with a downloaded file. Browsers ignore frame-ancestors and
# sandbox in a meta tag, so only the response header (SANDBOX_POLICY) carries them.
CONTENT_POLICY = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none';"
    " form-action 'none'"
)
SANDBOX_POLICY = CONTENT_POLICY + "; frame-ancestors 'self'; sandbox"

READING_CSS = """
:root { color-scheme: light dark; --ink: #1f2328; --muted: #59636e; --rule: #d1d9e0;
  --code: #f6f8fa; --paper: #ffffff; }
@media (prefers-color-scheme: dark) { :root { --ink: #e6edf3; --muted: #9198a1;
  --rule: #3d444d; --code: #151b23; --paper: #0d1117; } }
html { background: var(--paper); color: var(--ink); }
body { margin: 0; font: 17px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
.reader { max-width: 72ch; margin: 0 auto; padding: 24px 16px 64px; }
h1, h2, h3, h4 { line-height: 1.25; margin: 1.6em 0 0.5em; }
h1 { font-size: 1.9em; margin-top: 0.4em; }
p, ul, ol, dl, blockquote, pre, table, figure { margin: 0 0 1em; }
a { color: #0969da; }
blockquote { border-left: 3px solid var(--rule); padding-left: 1em; color: var(--muted); }
code, kbd, samp, pre { font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.9em; }
code { background: var(--code); padding: 0.1em 0.3em; border-radius: 4px; }
pre { background: var(--code); padding: 12px 16px; border-radius: 6px; overflow-x: auto; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; display: block; overflow-x: auto; }
th, td { border: 1px solid var(--rule); padding: 6px 10px; text-align: left; }
img { max-width: 100%; height: auto; }
hr { border: 0; border-top: 1px solid var(--rule); margin: 2em 0; }
"""


def _keep(tag: str, attribute: str, value: str) -> str | None:
    if attribute == "href":
        return value if value.startswith("#") else None
    if attribute == "src":
        return value if _DATA_IMAGE.match(value) else None
    return value


def sanitize(html: str) -> str:
    """The inert, allowlisted body content of an HTML document or fragment."""
    body = re.search(r"<body\b[^>]*>(.*?)(?:</body\s*>|$)", html, re.I | re.S)
    fragment = body.group(1) if body else re.sub(r"(?is)<head\b.*?</head\s*>", "", html)
    return nh3.clean(
        fragment,
        tags=TAGS,
        clean_content_tags=DROPPED,
        attributes=ATTRIBUTES,
        attribute_filter=_keep,
        url_schemes={"data"},
        link_rel=None,
        strip_comments=True,
    )


def markdown_to_html(text: str) -> str:
    """A small, escaped Markdown subset for my notes: headings, lists, code, tables,
    paragraphs."""
    out: list[str] = []
    paragraph: list[str] = []
    items: list[str] = []
    list_tag = ""
    lines = text.replace("\r\n", "\n").split("\n")

    def inline(value: str) -> str:
        value = htmlib.escape(value)
        value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
        value = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", value)
        return re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", value)

    def flush() -> None:
        nonlocal list_tag
        if paragraph:
            out.append(f"<p>{inline(' '.join(paragraph))}</p>")
            paragraph.clear()
        if items:
            out.append(f"<{list_tag}>" + "".join(f"<li>{i}</li>" for i in items) + f"</{list_tag}>")
            items.clear()
            list_tag = ""

    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            flush()
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(f"<pre><code>{htmlib.escape(chr(10).join(code))}</code></pre>")
        elif _is_table_row(line) and i + 1 < len(lines) and _TABLE_RULE.match(lines[i + 1]):
            flush()
            header = _cells(line)
            i += 2
            rows = []
            while i < len(lines) and _is_table_row(lines[i]):
                rows.append(_cells(lines[i]))
                i += 1
            head = "".join(f"<th>{inline(c)}</th>" for c in header)
            body = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>" for row in rows
            )
            out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
            continue
        elif heading := re.match(r"^(#{1,6})\s+(.*)$", line):
            flush()
            level = len(heading.group(1))
            out.append(f"<h{level}>{inline(heading.group(2).strip())}</h{level}>")
        elif bullet := re.match(r"^\s*(?:([-*+])|\d+[.)])\s+(.*)$", line):
            tag = "ul" if bullet.group(1) else "ol"
            if paragraph or (list_tag and list_tag != tag):
                flush()
            list_tag = tag
            items.append(inline(bullet.group(2)))
        elif not line.strip():
            flush()
        else:
            if items:
                flush()
            paragraph.append(line.strip())
        i += 1
    flush()
    return "\n".join(out)


_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def _is_table_row(line: str) -> bool:
    return "|" in line and line.strip() != ""


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _document(title: str, body: str, policy: bool) -> str:
    meta = (
        f'<meta http-equiv="Content-Security-Policy" content="{CONTENT_POLICY}">' if policy else ""
    )
    return (
        '<!doctype html>\n<html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'{meta}<meta name="referrer" content="no-referrer">'
        f"<title>{htmlib.escape(title)}</title><style>{READING_CSS}</style></head>"
        f'<body><main class="reader">{body}</main></body></html>\n'
    )


def render_safe_preview(html: str, title: str = "Note") -> str:
    """A complete reader document for stored HTML. Serve it with SANDBOX_POLICY."""
    return _document(title, sanitize(html), policy=True)


def render_markdown_preview(text: str, title: str = "Note") -> str:
    return _document(title, sanitize(markdown_to_html(text)), policy=True)


def standard_page(title: str, body_html: str) -> str:
    """A standalone study page with the shared stylesheet, for generated study guides.

    The body is sanitised too, so a generated page carries the same guarantees as the
    reader when it is downloaded and opened on its own.
    """
    return _document(title, sanitize(body_html), policy=False)
