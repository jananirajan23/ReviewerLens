"""
PDF Ingestion Service — ReviewerLens Gate 1.

Single responsibility: accept raw PDF bytes and a filename, validate the
file, extract text page-by-page using PyMuPDF, and return a structured
ExtractedDocument.

Design decisions
────────────────
* PyMuPDF (fitz) is used for text extraction because it is reliable,
  actively maintained, handles most text-based PDFs well, and does not
  require an external binary. OCR is NOT included; if scanned PDFs need
  to be supported later, an OCR layer can be introduced that pre-processes
  the bytes before they reach `extract_document`.

* The public surface is a single function: `extract_document(bytes, str)`.
  The rest are private helpers. This keeps the interface minimal and easy
  to mock in tests.

* All PyMuPDF exceptions are caught and converted into DocumentIngestionError
  so the API layer never has to import fitz.

* No LLM calls, no semantic analysis, no agent logic.
"""

import logging
from io import BytesIO

import fitz  # PyMuPDF

from app.schemas.document import (
    ExtractedDocument,
    ExtractionMetadata,
    ExtractionStatus,
    PageContent,
)

logger = logging.getLogger(__name__)

# A page is considered to have "little or no text" when it contains fewer
# than this many non-whitespace characters.  Pages below this threshold
# still appear in the output but count as pages_without_text.
_MIN_MEANINGFUL_CHARS = 10


class DocumentIngestionError(Exception):
    """
    Raised when ingestion cannot proceed due to a file-level problem.

    Attributes
    ----------
    message : str
        Human-readable description of what went wrong.
    error_code : str
        Short uppercase token for programmatic handling by the API layer.
        E.g. INVALID_PDF, EMPTY_PDF, NO_TEXT_EXTRACTED.
    """

    def __init__(self, message: str, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


# ── Public interface ──────────────────────────────────────────────────────────


def extract_document(pdf_bytes: bytes, filename: str) -> ExtractedDocument:
    """
    Validate and extract text from a PDF supplied as raw bytes.

    Parameters
    ----------
    pdf_bytes : bytes
        Raw content of the uploaded file.
    filename : str
        Original filename from the upload (used only for labelling output).

    Returns
    -------
    ExtractedDocument
        Structured extraction result.  Callers should inspect
        ``extraction_metadata.extraction_status`` to determine usability.

    Raises
    ------
    DocumentIngestionError
        If the file is empty, cannot be opened as a PDF, or contains no
        pages at all.  A PDF with pages but no extractable text does NOT
        raise — it returns an ExtractedDocument with status FAILED so the
        caller can decide what to do.
    """
    logger.info("Starting PDF ingestion for file: %s (%d bytes)", filename, len(pdf_bytes))

    _validate_not_empty(pdf_bytes, filename)

    pdf_document = _open_pdf(pdf_bytes, filename)

    try:
        pages = _extract_pages(pdf_document, filename)
    finally:
        pdf_document.close()

    metadata = _compute_metadata(pages)
    full_text = _join_page_texts(pages)

    logger.info(
        "Ingestion complete for '%s': %d pages, %d chars, status=%s",
        filename,
        metadata.total_pages,
        metadata.total_char_count,
        metadata.extraction_status.value,
    )

    return ExtractedDocument(
        filename=filename,
        page_count=metadata.total_pages,
        extracted_text=full_text,
        pages=pages,
        extraction_metadata=metadata,
    )


# ── Private helpers ───────────────────────────────────────────────────────────


def _validate_not_empty(pdf_bytes: bytes, filename: str) -> None:
    """Raise DocumentIngestionError when the byte buffer is empty."""
    if not pdf_bytes:
        logger.warning("Rejected '%s': file is empty.", filename)
        raise DocumentIngestionError(
            message=f"The uploaded file '{filename}' is empty.",
            error_code="EMPTY_PDF",
        )


def _open_pdf(pdf_bytes: bytes, filename: str) -> fitz.Document:
    """
    Attempt to open the bytes as a PDF with PyMuPDF.

    Raises DocumentIngestionError for corrupted or non-PDF content.
    """
    try:
        pdf_document: fitz.Document = fitz.open(stream=BytesIO(pdf_bytes), filetype="pdf")
    except Exception as exc:
        logger.warning("Failed to open '%s' as PDF: %s", filename, exc)
        raise DocumentIngestionError(
            message=f"'{filename}' could not be opened as a valid PDF. "
                    "The file may be corrupted or is not a PDF.",
            error_code="INVALID_PDF",
        ) from exc

    if pdf_document.page_count == 0:
        pdf_document.close()
        logger.warning("Rejected '%s': PDF has zero pages.", filename)
        raise DocumentIngestionError(
            message=f"'{filename}' is a valid PDF but contains no pages.",
            error_code="EMPTY_PDF",
        )

    return pdf_document


def _extract_pages(pdf_document: fitz.Document, filename: str) -> list[PageContent]:
    """
    Iterate over every page in the document and extract text.

    PyMuPDF page numbers are 0-based; we convert to 1-based for the schema.
    """
    pages: list[PageContent] = []

    for zero_based_index in range(pdf_document.page_count):
        page_number = zero_based_index + 1
        try:
            page = pdf_document.load_page(zero_based_index)
            raw_text: str = page.get_text("text")  # plain-text extraction
        except Exception as exc:
            # A single unreadable page should not crash the whole extraction.
            # Record it as empty and continue.
            logger.warning(
                "Could not extract text from page %d of '%s': %s",
                page_number,
                filename,
                exc,
            )
            raw_text = ""

        char_count = len(raw_text)
        has_text = len(raw_text.strip()) >= _MIN_MEANINGFUL_CHARS

        pages.append(
            PageContent(
                page_number=page_number,
                text=raw_text,
                char_count=char_count,
                has_text=has_text,
            )
        )

    return pages


def _compute_metadata(pages: list[PageContent]) -> ExtractionMetadata:
    """
    Derive extraction quality statistics from the list of extracted pages.

    Status logic
    ────────────
    success  — every page has text.
    partial  — at least one page has text, but not all pages do.
    failed   — no page has any text.
    """
    total_pages = len(pages)
    pages_with_text = sum(1 for p in pages if p.has_text)
    pages_without_text = total_pages - pages_with_text
    total_chars = sum(p.char_count for p in pages)

    if pages_with_text == total_pages:
        status = ExtractionStatus.SUCCESS
    elif pages_with_text > 0:
        status = ExtractionStatus.PARTIAL
    else:
        status = ExtractionStatus.FAILED

    return ExtractionMetadata(
        total_pages=total_pages,
        pages_with_text=pages_with_text,
        pages_without_text=pages_without_text,
        total_char_count=total_chars,
        extraction_status=status,
    )


def _join_page_texts(pages: list[PageContent]) -> str:
    """
    Concatenate all page texts into a single string separated by newlines.

    The full-text string is a convenience for stages that operate on the
    whole document at once.  Page-level work should use `pages` directly.
    """
    return "\n".join(p.text for p in pages)
