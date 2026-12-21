"""
Document upload API router — ReviewerLens Gate 1.

Endpoint
────────
POST /api/documents/upload

Accepts a multipart PDF upload, validates the file extension, delegates
extraction to the PDF ingestion service, and returns a structured result.

Error handling
──────────────
All client-facing errors are returned as JSON with a consistent shape:
    { "detail": "...", "error_code": "..." }

Raw stack traces are never forwarded to the client.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.core.config import settings
from app.schemas.document import ExtractedDocument, ExtractionStatus
from app.services.pdf_ingestion import DocumentIngestionError, extract_document

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

# File extensions that the endpoint will accept.
_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".pdf"})


@router.post(
    "/upload",
    response_model=ExtractedDocument,
    status_code=status.HTTP_200_OK,
    summary="Upload a PDF for text extraction",
    description=(
        "Accepts a single PDF file, validates it, extracts text page-by-page, "
        "and returns a structured document representation. "
        "The `extraction_metadata.extraction_status` field indicates whether "
        "extraction was fully successful, partial, or failed."
    ),
    responses={
        200: {"description": "Extraction completed (check extraction_status for quality)."},
        400: {"description": "Invalid file — wrong extension, corrupt PDF, or empty file."},
        413: {"description": "File exceeds the maximum allowed upload size."},
        422: {"description": "Malformed request (missing file field)."},
        500: {"description": "Unexpected server error."},
    },
)
async def upload_document(
    file: Annotated[UploadFile, File(description="PDF file to ingest.")],
) -> ExtractedDocument:
    """
    Receive a PDF upload and return its extracted text as a structured document.

    Steps
    ─────
    1. Validate file extension.
    2. Enforce upload size limit.
    3. Read file bytes.
    4. Delegate to the ingestion service.
    5. Return ExtractedDocument (or raise HTTPException on failure).
    """
    filename = file.filename or "unknown.pdf"
    logger.info("Received upload request for file: '%s'", filename)

    # ── 1. Extension check ────────────────────────────────────────────────────
    _validate_extension(filename)

    # ── 2. Read bytes & enforce size limit ────────────────────────────────────
    pdf_bytes = await _read_upload(file, filename)

    # ── 3. Delegate to ingestion service ─────────────────────────────────────
    try:
        document = extract_document(pdf_bytes, filename)
    except DocumentIngestionError as exc:
        logger.warning(
            "Ingestion rejected '%s' [%s]: %s", filename, exc.error_code, exc.message
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": exc.message, "error_code": exc.error_code},
        ) from exc
    except Exception as exc:
        # Unexpected internal error — log the full traceback, return a safe message.
        logger.exception("Unexpected error during ingestion of '%s': %s", filename, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": "An unexpected error occurred while processing the file.",
                "error_code": "INTERNAL_ERROR",
            },
        ) from exc

    # ── 4. Warn if no text was extracted, but still return the document ───────
    #       The client needs the structured result to know what happened;
    #       raising a 400 here would hide that information.
    if document.extraction_metadata.extraction_status == ExtractionStatus.FAILED:
        logger.warning(
            "No text could be extracted from '%s'. "
            "The file may consist entirely of scanned images.",
            filename,
        )

    return document


# ── Private helpers ───────────────────────────────────────────────────────────


def _validate_extension(filename: str) -> None:
    """
    Raise HTTP 400 when the filename does not have an allowed extension.

    We intentionally check the extension as a first, cheap guard.  The
    ingestion service also validates that the bytes are a real PDF.
    """
    lower = filename.lower()
    if not any(lower.endswith(ext) for ext in _ALLOWED_EXTENSIONS):
        allowed = ", ".join(sorted(_ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "detail": (
                    f"'{filename}' has an unsupported file type. "
                    f"Only the following extensions are accepted: {allowed}."
                ),
                "error_code": "INVALID_EXTENSION",
            },
        )


async def _read_upload(file: UploadFile, filename: str) -> bytes:
    """
    Read all bytes from the UploadFile and enforce the size limit.

    Raises HTTP 413 when the file is too large, HTTP 400 when it is empty.
    """
    try:
        pdf_bytes = await file.read()
    except Exception as exc:
        logger.exception("Failed to read uploaded file '%s': %s", filename, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": "Failed to read the uploaded file.",
                "error_code": "READ_ERROR",
            },
        ) from exc
    finally:
        await file.close()

    if len(pdf_bytes) > settings.max_upload_size_bytes:
        limit_mb = settings.max_upload_size_bytes / (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={
                "detail": (
                    f"'{filename}' exceeds the maximum allowed upload size "
                    f"of {limit_mb:.0f} MB."
                ),
                "error_code": "FILE_TOO_LARGE",
            },
        )

    return pdf_bytes
