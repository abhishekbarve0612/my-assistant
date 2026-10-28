"""Source records shared by ingestion, folder scans, and retrieval."""

from dataclasses import asdict, dataclass, field

SOURCE_KINDS = ("html", "markdown", "text", "pdf")
# Accepted as input and recorded as the HTML it converts to (sources/docx.py).
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FOLDER_KINDS = ("web_notes", "plain")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_DOCUMENT_BYTES = 2 * 1024 * 1024  # one HTML, Markdown, or text document
MAX_PDF_PAGES = 100
# Bump when extraction or chunking changes, so stored chunks say how they were made.
EXTRACTION_VERSION = 2  # 2: main content of web pages, heading paths, PDF layout


@dataclass(frozen=True)
class SourceFolder:
    id: str
    path: str
    kind: str
    scan_interval_s: int


@dataclass(frozen=True)
class SourceInput:
    kind: str  # html | markdown | text | pdf
    name: str
    data: bytes
    origin: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedSection:
    location_id: str
    heading: str
    text: str
    page: int | None = None


@dataclass(frozen=True)
class Chunk:
    location_id: str
    heading: str
    text: str
    page: int | None
    ordinal: int


@dataclass(frozen=True)
class IngestionResult:
    source_id: str
    revision: str
    changed: bool
    chunks: int
    # Another source with nearly the same text, when there is one (service.similar_source).
    similar_to: dict | None = None

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class ScanReport:
    added: int = 0
    changed: int = 0
    removed: int = 0
    skipped: list[dict] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)
