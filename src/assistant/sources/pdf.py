"""Digital PDF text, one section per page. Scanned pages (no text layer) need OCR, later."""

import io
import unicodedata

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from assistant.core.contracts import DomainError
from assistant.sources.models import MAX_PDF_PAGES, ExtractedSection


def extract_pdf(data: bytes) -> list[ExtractedSection]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DomainError(
                "invalid", "This PDF is encrypted. Save an unlocked copy and try again."
            )
        pages = reader.pages
        if len(pages) > MAX_PDF_PAGES:
            raise DomainError(
                "too_large",
                f"A PDF can have at most {MAX_PDF_PAGES} pages; this one has {len(pages)}.",
            )
        sections = []
        for number, page in enumerate(pages, start=1):
            text = unicodedata.normalize("NFC", page.extract_text() or "")
            text = "\n".join(line.rstrip() for line in text.splitlines()).strip()
            if text:
                sections.append(ExtractedSection(f"page-{number}", f"Page {number}", text, number))
    except DomainError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise DomainError("invalid", "This PDF could not be read.") from exc
    if not sections:
        raise DomainError(
            "invalid",
            "This PDF has no text layer (it may be scanned). Scanned PDFs need OCR, "
            "which is not available yet.",
        )
    return sections
