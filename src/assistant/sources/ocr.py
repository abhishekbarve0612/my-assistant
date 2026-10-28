"""Text recognition on the Mac, for scanned PDF pages and photographed pages.

It uses Apple's Vision framework through `ocrmac`, on the device and free; handwriting is
recognised too. It is an optional extra (`uv sync --extra ocr`, macOS only): without it,
scanned pages are refused with a message saying how to turn it on.
"""

from __future__ import annotations

import io

from assistant.core.contracts import DomainError
from assistant.sources.models import MAX_PDF_PAGES

PAGE_SCALE = 2.0  # render at 144 dpi: small print stays readable


def available() -> bool:
    try:
        import ocrmac.ocrmac  # noqa: F401
    except Exception:  # noqa: BLE001 - not installed, or not on a Mac
        return False
    return True


def _recognise(image) -> list[tuple[str, float]]:
    """(text, top as a share of the height) for each recognised line, top to bottom."""
    from ocrmac import ocrmac

    found = ocrmac.OCR(image, recognition_level="accurate").recognize()
    lines = []
    for text, confidence, box in found:
        if confidence < 0.3 or not text.strip():
            continue
        # Vision's boxes are (x, y, w, h) from the bottom-left corner.
        lines.append((text.strip(), 1.0 - (box[1] + box[3])))
    return sorted(lines, key=lambda item: item[1])


def pdf_pages(data: bytes, only: list[int] | None = None):
    """Lines for each page of a PDF (or only the given page indexes), as pdf.Line."""
    import pypdfium2

    from assistant.sources.pdf import Line

    pdf = pypdfium2.PdfDocument(data)
    try:
        count = min(len(pdf), MAX_PDF_PAGES)
        pages: list[list] = [[] for _ in range(count)]
        for index in only if only is not None else range(count):
            image = pdf[index].render(scale=PAGE_SCALE).to_pil()
            height = float(image.height)
            for text, top in _recognise(image):
                y = top * height
                pages[index].append(
                    Line(text, 10.0, False, False, y, y + 12, 0.0, index + 1, height)
                )
    finally:
        pdf.close()
    return pages


def image_text(data: bytes) -> bytes:
    """The text of a photographed page (PNG or JPEG), one recognised line per line."""
    if not available():
        raise DomainError(
            "unavailable",
            "Reading photos needs the Mac's text recognition: install it with"
            " `uv sync --extra ocr`.",
        )
    from PIL import Image, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise DomainError("invalid", "This picture could not be read.") from exc
    text = "\n".join(line for line, _ in _recognise(image))
    if not text.strip():
        raise DomainError("invalid", "No text was found in this picture.")
    return text.encode()
