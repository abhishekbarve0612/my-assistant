import re

from assistant.library.preview import (
    markdown_to_html,
    render_markdown_preview,
    render_safe_preview,
    sanitize,
    standard_page,
)

HOSTILE = """<!doctype html><html><head>
<title>Hostile</title>
<style>@import url("https://evil.example/x.css");
body { background: url(https://evil.example/t.png) }</style>
<link rel="stylesheet" href="https://evil.example/a.css">
<script src="https://evil.example/a.js"></script>
<meta http-equiv="refresh" content="0;url=https://evil.example">
</head><body onload="steal()">
<h1 id="top" onclick="steal()">Binary search</h1>
<p style="background:url(https://evil.example/p.png)">Halve the range <a href="https://evil.example">here</a>,
<a href="javascript:steal()">there</a>, <a href="/api/v1/settings">app</a>
and <a href="#top">top</a>.</p>
<form action="https://evil.example"><input name="q"><button>Go</button></form>
<iframe src="https://evil.example"></iframe><object data="x.swf"></object><embed src="x">
<img src="https://evil.example/pixel.png" onerror="steal()" alt="pixel">
<img src="data:image/png;base64,iVBORw0KGgo=" alt="inline">
<svg onload="steal()"><script>steal()</script></svg>
<pre><code>int mid = lo + (hi - lo) / 2;</code></pre>
<table><tr><th scope="col">n</th></tr><tr><td colspan="1">1</td></tr></table>
<base href="https://evil.example/">
</body></html>"""


def test_preview_is_inert():
    out = sanitize(HOSTILE)
    lowered = out.lower()
    for banned in (
        "<script",
        "<style",
        "<form",
        "<input",
        "<button",
        "<iframe",
        "<object",
        "<embed",
        "<svg",
        "<link",
        "<meta",
        "<base",
        "@import",
        "url(",
    ):
        assert banned not in lowered, banned
    assert not re.search(r"\son\w+=", lowered)
    assert "evil.example" not in lowered
    assert "javascript:" not in lowered
    assert 'href="/api' not in lowered
    assert 'href="#top"' in out
    assert 'src="data:image/png;base64,iVBORw0KGgo="' in out
    assert "int mid = lo + (hi - lo) / 2;" in out
    assert '<th scope="col">' in out
    assert "Binary search" in out and "steal()" not in out


def test_reader_document_has_policy_and_shared_stylesheet():
    doc = render_safe_preview(HOSTILE, "Binary search")
    assert doc.startswith("<!doctype html>")
    assert "Content-Security-Policy" in doc and "default-src 'none'" in doc
    assert '<main class="reader">' in doc
    assert "<title>Binary search</title>" in doc
    assert doc.count("<style>") == 1  # only the app's own stylesheet


def test_title_is_escaped():
    doc = render_safe_preview("<p>x</p>", "</title><script>x()</script>")
    assert "<script>" not in doc


def test_markdown_notes_are_escaped_and_structured():
    text = (
        "# Heap\nA *min* heap keeps the **smallest** on top.\n\n- push `O(log n)`\n- pop\n\n"
        "```\n<script>alert(1)</script>\n```\n<img src=x onerror=alert(1)>"
    )
    html = markdown_to_html(text)
    assert "<h1>Heap</h1>" in html
    assert "<em>min</em>" in html and "<strong>smallest</strong>" in html
    assert "<ul><li>push <code>O(log n)</code></li><li>pop</li></ul>" in html
    assert "&lt;script&gt;" in html
    assert "<img" not in html
    doc = render_markdown_preview(text, "Heap")
    assert "<script>alert" not in doc


def test_standard_page_is_standalone_with_stylesheet():
    page = standard_page("Guide", "<h1>Guide</h1><script>x()</script><p>Body</p>")
    assert page.startswith("<!doctype html>")
    assert ".reader" in page and "<p>Body</p>" in page
    assert "<script>x()" not in page


def test_markdown_pipe_tables_render_as_escaped_tables():
    from assistant.library.preview import markdown_to_html, render_markdown_preview

    text = "| Lock | Fair |\n| --- | :-: |\n| `ReentrantLock` | <b>yes</b> |\n\nAfter."
    html = markdown_to_html(text)
    assert "<thead><tr><th>Lock</th><th>Fair</th></tr></thead>" in html
    assert "<td><code>ReentrantLock</code></td>" in html
    assert "&lt;b&gt;yes&lt;/b&gt;" in html
    assert "<p>After.</p>" in html
    assert "<table>" in render_markdown_preview(text)
    # A lone pipe in prose is not a table.
    assert "<table>" not in markdown_to_html("a | b\nnext line")


def test_frame_ancestors_only_in_the_header_policy():
    from assistant.library.preview import CONTENT_POLICY, SANDBOX_POLICY, render_safe_preview

    assert "frame-ancestors" not in CONTENT_POLICY
    assert "frame-ancestors 'self'" in SANDBOX_POLICY and "sandbox" in SANDBOX_POLICY
    assert "frame-ancestors" not in render_safe_preview("<p>x</p>")
