"""Selectable, self-contained notebook presentation; styling never changes content."""

import base64
import html
from pathlib import Path

from assistant.core.contracts import DomainError
from assistant.library.preview import READING_CSS, sanitize
from assistant.notebooks.render import render_document

ASSETS = Path(__file__).parent / "assets"


def present(document, style="clean", *, standalone=False):
    if style not in {"clean", "handwritten"}:
        raise DomainError("invalid", "Choose Clean or Handwritten.")
    body = sanitize(render_document(document))
    font = ""
    if style == "handwritten":
        path = ASSETS / "kalam-regular.woff2"
        if path.exists():
            font = (
                "@font-face{font-family:NotebookHand;src:url(data:font/woff2;base64,"
                + base64.b64encode(path.read_bytes()).decode()
                + ") format('woff2');font-display:block}"
            )
        font += (
            ".reader{font-family:NotebookHand,'Segoe "
            "Print',cursive;font-size:19px;line-height:1.8}pre,code{font-family:ui-monospace,monospace!important}"
        )
    policy = (
        "default-src 'none';style-src 'unsafe-inline';img-src data:;font-src "
        "data:;base-uri 'none';form-action 'none'"
    )
    css = (
        READING_CSS
        + font
        + """
@media print {
body{background:white;color:#17212b}.reader{max-width:none;padding:0}
pre{white-space:pre-wrap;overflow-wrap:anywhere}
table{display:table;max-width:100%;font-size:.85em}thead{display:table-header-group}
img{max-width:100%}details>*{display:block!important}aside{break-inside:avoid}
}"""
    )
    return (
        (
            '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport"'
            ' content="width=device-width, initial-scale=1"><meta '
            'http-equiv="Content-Security-Policy" content="'
        )
        + policy
        + '"><title>'
        + html.escape(document["title"])
        + "</title><style>"
        + css
        + '</style></head><body><main class="reader"><h1>'
        + html.escape(document["title"])
        + "</h1>"
        + body
        + "<footer><small>Study Notebook · "
        + style
        + (
            " presentation · text remains selectable. Handwritten font: Kalam, SIL "
            "Open Font License.</small></footer></main></body></html>"
        )
    )
