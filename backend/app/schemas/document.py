"""
Document schemas for ReviewerLens Gate 1.

These schemas represent the output of the PDF ingestion service.
They are intentionally free of semantic fields (objectives, citations, etc.)
because section understanding belongs to a later stage.

Future stages that need to consume the extracted document should
import ExtractedDocument and work from its pages list.
"""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ExtractionStatus(str, Enum):
    """
    Describes the overall outcome of text extraction for the document.

    success  — all pages yielded extractable text.
    partial  — some pages yielded text, but one or more pages had little
               or no extractable content (e.g. scanned images).
    failed   — no text could be extracted from any page.
    """

    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class PageContent(BaseModel):
    """Text content extracted from a single PDF page.

    Retaining page-level provenance here means that later ReviewerLens
    components (e.g. citation locator, evidence tracer) can reference
    findings back to a specific page number in the source document.
    """

    page_number: int = Field(
        ...,
        ge=1,
        description="1-based page number within the source PDF.",
    )
    text: str = Field(
        ...,
        description="Raw text extracted from this page. Empty string if no text was found.",
    )
    char_count: int = Field(
        ...,
        ge=0,
        description="Number of characters extracted from this page (len of text).",
    )
    has_text: bool = Field(
        ...,
        description="True when the page contains at least one non-whitespace character.",
    )


class ExtractionMetadata(BaseModel):
    """
    Lightweight quality statistics about the extraction run.

    Allows callers to quickly assess whether the document is usable
    without scanning through all pages manually.
    """

    total_pages: int = Field(..., ge=0, description="Total number of pages in the PDF.")
    pages_with_text: int = Field(
        ...,
        ge=0,
        description="Number of pages that contain at least one non-whitespace character.",
    )
    pages_without_text: int = Field(
        ...,
        ge=0,
        description="Number of pages with no extractable text (may be scanned images).",
    )
    total_char_count: int = Field(
        ...,
        ge=0,
        description="Total characters extracted across all pages.",
    )
    extraction_status: ExtractionStatus = Field(
        ...,
        description="Overall extraction outcome: success | partial | failed.",
    )


class ExtractedDocument(BaseModel):
    """
    The structured output produced by the PDF ingestion service.

    This is the primary data contract between Gate 1 and all future
    ReviewerLens stages. The fields here are deliberately structural
    (what the document is) rather than semantic (what it means).

    Consuming stages should iterate over `pages` to access per-page text
    and use `extraction_metadata` to decide whether the document quality
    is sufficient for their analysis.
    """

    filename: str = Field(..., description="Original filename of the uploaded PDF.")
    page_count: int = Field(..., ge=0, description="Total number of pages in the PDF.")
    extracted_text: str = Field(
        ...,
        description=(
            "Full document text formed by concatenating all pages in order, "
            "separated by newlines. Provided as a convenience for stages that "
            "need the whole-document string; prefer `pages` for location-aware work."
        ),
    )
    pages: list[PageContent] = Field(
        ...,
        description="Ordered list of per-page content. Index 0 = page 1.",
    )
    extraction_metadata: ExtractionMetadata = Field(
        ...,
        description="Quality statistics about this extraction run.",
    )


class DocumentUploadError(BaseModel):
    """Standard error response body returned by the upload endpoint."""

    detail: str = Field(..., description="Human-readable description of the error.")
    error_code: Optional[str] = Field(
        None,
        description=(
            "Short machine-readable error code for programmatic handling. "
            "Example values: INVALID_EXTENSION, INVALID_PDF, EMPTY_PDF, NO_TEXT_EXTRACTED."
        ),
    )
