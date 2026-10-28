"""Word (.docx) files, read as the HTML they convert to: headings, lists, tables and text.

Mammoth maps Word's own heading styles to <h1>-<h6>, so a Word document gets the same
sections and citations as a web page. Pictures are left out (only their alt text stays), so a
document full of screenshots still fits the size limit.
"""

from __future__ import annotations

import io
import zipfile

from assistant.core.contracts import DomainError


def docx_to_html(data: bytes) -> bytes:
    import mammoth

    def no_picture(image) -> dict:
        return {"alt": image.alt_text or ""}

    try:
        result = mammoth.convert_to_html(
            io.BytesIO(data), convert_image=mammoth.images.img_element(no_picture)
        )
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise DomainError("invalid", "This Word file could not be read.") from exc
    body = result.value.strip()
    if not body:
        raise DomainError("invalid", "This document has no readable text.")
    return f"<html><body>{body}</body></html>".encode()
