import re
from io import BytesIO
from pathlib import Path

from markitdown import MarkItDown, StreamInfo
from pydantic import Field


def binary_document_to_markdown(binary_data: bytes, file_type: str) -> str:
    """Converts binary document data to markdown-formatted text."""
    md = MarkItDown()
    file_obj = BytesIO(binary_data)
    stream_info = StreamInfo(extension=file_type)
    result = md.convert(file_obj, stream_info=stream_info)
    return result.text_content


SUPPORTED_EXTENSIONS = (".pdf", ".docx")
MAX_OUTPUT_CHARS = 200_000
TRUNCATION_NOTICE = "\n\n[Output truncated: document exceeds {limit} characters.]"


def _detect_type(data: bytes) -> str | None:
    """Detect the real format from magic bytes, ignoring the file extension."""
    if data.lstrip(b"\x00\t\n\r ")[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        return "docx"
    return None


def _validate_pdf(data: bytes) -> None:
    """Raise if the PDF structure is unreadable (markitdown silently falls back
    to plain text for corrupt PDFs)."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser

    PDFDocument(PDFParser(BytesIO(data)))


def _normalize(text: str) -> str:
    """Clean converter output: NBSPs, runs of blank lines, empty-bytes artifact."""
    # markitdown can return the repr of empty bytes for content-less documents.
    if text.strip() in ("b''", 'b""'):
        return ""
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def document_path_to_markdown(
    file_path: str = Field(
        description="Path to a .pdf or .docx file. May be absolute or relative, "
        "and may contain spaces, non-ASCII characters or '~'."
    ),
) -> str:
    """Convert a PDF or DOCX file on disk to markdown.

    Reads the file at the given path and returns its contents as markdown,
    preserving headings, lists, tables and inline formatting where the source
    format allows. Very long documents are truncated with a notice.

    When to use:
    - When the user refers to a local .pdf or .docx file and you need its text
    - Do NOT use for other formats (.txt, .xlsx, images, legacy .doc)

    Errors (raised as exceptions with a descriptive message):
    - FileNotFoundError: the path does not exist
    - IsADirectoryError: the path is a directory
    - ValueError: empty path, unsupported type, corrupt/encrypted file, or a
      PDF with no extractable text (e.g. a scan)

    Examples:
    >>> document_path_to_markdown("report.docx")
    '# Report\\n\\nFirst paragraph...'
    """
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError("file_path must be a non-empty string")

    path = Path(file_path.strip()).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if path.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {file_path}")

    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{path.suffix}'. "
            f"Supported types: {', '.join(SUPPORTED_EXTENSIONS)}"
        )

    data = path.read_bytes()  # PermissionError propagates unchanged
    # Trust the content over the extension (e.g. a PDF renamed to .docx).
    actual = _detect_type(data)
    if actual is None:
        raise ValueError(
            f"Could not read '{path.name}': content is not a valid PDF or DOCX "
            "(the file may be corrupt, truncated or encrypted)"
        )

    try:
        if actual == "pdf":
            _validate_pdf(data)
        text = binary_document_to_markdown(data, actual)
    except Exception as exc:
        raise ValueError(
            f"Could not convert '{path.name}': the file may be corrupt or "
            f"password-protected ({type(exc).__name__})"
        ) from exc

    text = _normalize(text)

    if actual == "pdf" and not text:
        raise ValueError(
            f"No extractable text in '{path.name}'. It may be a scanned "
            "image-only PDF."
        )

    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + TRUNCATION_NOTICE.format(limit=MAX_OUTPUT_CHARS)
    return text
