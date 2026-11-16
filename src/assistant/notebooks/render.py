"""Deterministic, escaped HTML projection of a notebook document."""

import html

TAGS = {
    "doc": "article",
    "paragraph": "p",
    "bulletList": "ul",
    "orderedList": "ol",
    "listItem": "li",
    "blockquote": "blockquote",
    "table": "table",
    "tableRow": "tr",
    "tableCell": "td",
    "tableHeader": "th",
    "details": "details",
    "detailsSummary": "summary",
    "detailsContent": "div",
}


def render_document(document) -> str:
    def render(node):
        kind, attrs = node["type"], node.get("attrs", {})
        if kind == "text":
            out = html.escape(node["text"])
            for mark in node.get("marks", []):
                name, ma = mark["type"], mark.get("attrs", {})
                tag = {
                    "bold": "strong",
                    "italic": "em",
                    "underline": "u",
                    "strike": "s",
                    "code": "code",
                }.get(name)
                if tag:
                    out = f"<{tag}>{out}</{tag}>"
                elif name in {"textStyle", "highlight"}:
                    prefix = "nb-color" if name == "textStyle" else "nb-highlight"
                    color = html.escape(ma["color"], quote=True)
                    out = f'<span class="{prefix}-{color}">{out}</span>'
                elif name == "link":
                    out = f'<a href="{html.escape(ma["href"], quote=True)}">{out}</a>'
            return out
        children = "".join(render(c) for c in node.get("content", []))
        if kind == "codeBlock":
            return f"<pre><code>{children}</code></pre>"
        if kind == "hardBreak":
            return "<br>"
        if kind == "horizontalRule":
            return "<hr>"
        if kind == "image":
            src = html.escape(attrs["src"], quote=True)
            alt = html.escape(attrs.get("alt", ""), quote=True)
            return f'<img src="{src}" alt="{alt}">'
        tag = f"h{attrs['level']}" if kind == "heading" else TAGS.get(kind, "aside")
        props = ""
        if kind == "details" and attrs.get("open"):
            props = " open"
        if kind == "orderedList" and "start" in attrs:
            props = f' start="{attrs["start"]}"'
        if kind in {"tableCell", "tableHeader"}:
            props = "".join(
                f' {key}="{attrs[key]}"' for key in ("colspan", "rowspan") if key in attrs
            )
        label = ""
        if kind not in TAGS and kind != "heading":
            label = "<p><strong>" + html.escape(attrs.get("title", kind)) + "</strong></p>"
        return f"<{tag}{props}>{label}{children}</{tag}>"

    out = render(document["content"])
    for a in document["annotations"]:
        label = html.escape(str(a.get("label", "Note")))
        body = html.escape(str(a.get("body", "")))
        out += f"<aside><p>{label}</p><p>{body}</p></aside>"
    for a in document["annotations"]:
        if a.get("quote"):
            out += "<blockquote>" + html.escape(a["quote"]) + "</blockquote>"
    for source in document["sources"]:
        out += "<footer><strong>Source: </strong>" + html.escape(source["label"])
        if source.get("url"):
            out += " · " + html.escape(source["url"])
        if source.get("revision"):
            out += " · revision " + html.escape(source["revision"])
        out += "</footer>"
    for origin in document["origins"]:
        if origin["kind"] == "assistant":
            out += (
                "<p><small>Assistant addition · accepted by you · "
                + html.escape(origin.get("patch_id", ""))
                + "</small></p>"
            )
    return out
