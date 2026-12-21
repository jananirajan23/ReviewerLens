"""
Agent 1 API Router — ReviewerLens Gate 3.

POST /api/agent1/analyze-pdf
    Full PDF-first pipeline:
    1. Validate and extract PDF (Gate 1)
    2. Identify literature section
    3. Extract project context
    4. Merge with optional user overrides
    5. Extract references
    6. Run Gate 2 analysis
    7. Return PdfAnalysisResponse

Error shape matches existing convention:
    { "detail": {"detail": "...", "error_code": "..."} }
"""
from __future__ import annotations
import logging
import re
from typing import Annotated, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from app.core.config import settings
from app.schemas.agent1 import PdfAnalysisResponse
from app.schemas.document import ExtractionStatus
from app.schemas.extraction import ContextFieldStatus, SectionStatus
from app.schemas.literature import LiteratureAnalysisInput, ReferenceEntry
from app.services.llm_client import LLMClient, LLMClientError
from app.services.pdf_ingestion import DocumentIngestionError, extract_document
from app.services.project_context_extractor import extract_project_context
from app.services.section_identifier import identify_literature_section
from app.agents.agent1_literature import run_literature_analysis

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent1", tags=["agent1"])


@router.post(
    "/analyze-pdf",
    response_model=PdfAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload project PDF and run full Agent 1 analysis",
    description=(
        "**PDF-first Agent 1 pipeline.**\n\n"
        "Accepts a student project PDF plus optional override fields.\n\n"
        "Pipeline stages:\n"
        "1. PDF validation & text extraction (Gate 1)\n"
        "2. Literature section identification\n"
        "3. Project context extraction\n"
        "4. Gate 2 literature analysis\n\n"
        "Requires `LLM_API_KEY` and `LLM_BASE_URL` in `.env`."
    ),
    responses={
        200: {"description": "Analysis complete — check pipeline_warnings for non-fatal issues."},
        400: {"description": "Invalid file, no extractable text, or section not found."},
        503: {"description": "LLM service unavailable."},
        500: {"description": "Unexpected pipeline error."},
    },
)
async def analyze_pdf(
    file: Annotated[UploadFile, File(description="Student project PDF.")],
    # All form fields are optional — extraction is attempted first
    project_title:        Annotated[Optional[str], Form()] = None,
    problem_statement:    Annotated[Optional[str], Form()] = None,
    objectives:           Annotated[Optional[str], Form()] = None,
    proposed_approach:    Annotated[Optional[str], Form()] = None,
    claimed_research_gap: Annotated[Optional[str], Form()] = None,
) -> PdfAnalysisResponse:
    """
    objectives is accepted as a newline-separated string from the
    multipart form and split server-side.
    """
    filename = file.filename or "upload.pdf"
    warnings: list[str] = []

    # ── 1. Extension check ────────────────────────────────────────────────────
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": f"Only PDF files are accepted. Got: '{filename}'.",
                    "error_code": "INVALID_EXTENSION"},
        )

    # ── 2. Read bytes ─────────────────────────────────────────────────────────
    try:
        pdf_bytes = await file.read()
    except Exception as exc:
        logger.exception("Failed to read file: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"detail": "Failed to read uploaded file.", "error_code": "READ_ERROR"},
        ) from exc
    finally:
        await file.close()

    if len(pdf_bytes) > settings.max_upload_size_bytes:
        mb = settings.max_upload_size_bytes / (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": f"File exceeds the {mb:.0f} MB limit.",
                    "error_code": "FILE_TOO_LARGE"},
        )

    # ── 3. Gate 1 PDF extraction ──────────────────────────────────────────────
    try:
        doc = extract_document(pdf_bytes, filename)
    except DocumentIngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": exc.message, "error_code": exc.error_code},
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected extraction error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"detail": "PDF extraction failed.", "error_code": "EXTRACTION_ERROR"},
        ) from exc

    if doc.extraction_metadata.extraction_status == ExtractionStatus.FAILED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": ("No text could be extracted. "
                               "Please provide a text-based (non-scanned) PDF."),
                    "error_code": "NO_TEXT_EXTRACTED"},
        )
    if doc.extraction_metadata.extraction_status == ExtractionStatus.PARTIAL:
        warnings.append(
            f"Only {doc.extraction_metadata.pages_with_text}/"
            f"{doc.extraction_metadata.total_pages} pages had extractable text."
        )

    # ── 4. Build LLM client (shared across all remaining stages) ─────────────
    llm_client = LLMClient()

    # ── 5. Literature section identification ──────────────────────────────────
    section = identify_literature_section(doc, llm_client=llm_client)

    if section.status == SectionStatus.NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": ("The literature review section could not be located. "
                               f"{section.confidence_note or ''}"),
                    "error_code": "SECTION_NOT_FOUND"},
        )
    if section.status in (SectionStatus.PARTIAL, SectionStatus.AMBIGUOUS):
        warnings.append(
            f"Literature section identification uncertain "
            f"(status={section.status.value}). "
            f"{section.confidence_note or ''}"
        )

    literature_text = section.section_text or doc.extracted_text

    # ── 6. Project context extraction ─────────────────────────────────────────
    ctx = extract_project_context(doc, llm_client=llm_client)
    warnings.extend(ctx.extraction_notes)

    # ── 7. Merge extracted context with user overrides ────────────────────────
    user_objectives: Optional[list[str]] = None
    if objectives:
        parsed = [o.strip() for o in objectives.splitlines() if o.strip()]
        if parsed:
            user_objectives = parsed

    final_title    = (project_title or ctx.title.value or filename).strip()
    final_problem  = (problem_statement or ctx.problem_statement.value or "").strip()
    final_approach = (proposed_approach or ctx.proposed_approach.value or "").strip()

    if user_objectives:
        final_objectives = user_objectives
    else:
        final_objectives = [
            o.value for o in ctx.objectives
            if o.value and o.status != ContextFieldStatus.MISSING
        ]

    if not final_objectives:
        final_objectives = ["Objectives could not be extracted — please review."]
        warnings.append(
            "Project objectives could not be extracted. "
            "Analysis quality may be reduced. Supply objectives manually for better results."
        )
    if not final_problem:
        warnings.append("Problem statement could not be extracted.")
        final_problem = "Problem statement could not be extracted from the document."
    if not final_approach:
        warnings.append("Proposed approach could not be extracted.")
        final_approach = "Proposed approach could not be extracted from the document."

    # Research Gap: form field takes priority; fall back to PDF-extracted value.
    # The field is passed through to LiteratureAnalysisInput as claimed_research_gap
    # so the existing gap-analysis stage can use it.  No gap-analysis logic is
    # changed here — this is purely an extraction data-flow connection.
    final_gap: Optional[str] = None
    if claimed_research_gap and claimed_research_gap.strip():
        final_gap = claimed_research_gap.strip()
    elif (
        ctx.research_gap.value
        and ctx.research_gap.status != ContextFieldStatus.MISSING
        and ctx.research_gap.value.strip()
    ):
        final_gap = ctx.research_gap.value.strip()
        logger.info(
            "Research Gap populated from PDF extraction (status=%s).",
            ctx.research_gap.status.value,
        )

    # ── 8. Extract references ─────────────────────────────────────────────────
    refs = _extract_references(doc.extracted_text)
    if not refs:
        refs = [ReferenceEntry(index=1,
                               raw_text="No reference list could be extracted.")]
        warnings.append(
            "No reference list section was found. "
            "Reference mapping and metadata retrieval will be limited."
        )

    # ── 9. Build LiteratureAnalysisInput ──────────────────────────────────────
    analysis_input = LiteratureAnalysisInput(
        project_title=final_title,
        problem_statement=final_problem,
        objectives=final_objectives,
        proposed_approach=final_approach,
        literature_survey=literature_text,
        claimed_research_gap=final_gap,
        references=refs,
    )

    # ── 10. Run Gate 2 analysis ────────────────────────────────────────────────
    try:
        result = run_literature_analysis(
            analysis_input=analysis_input,
            llm_client=llm_client,
        )
    except LLMClientError as exc:
        logger.error("LLM unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"detail": ("LLM service unavailable. "
                               "Check LLM_API_KEY and LLM_BASE_URL in .env."),
                    "error_code": "LLM_UNAVAILABLE"},
        ) from exc
    except ValueError as exc:
        logger.error("Config error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"detail": str(exc), "error_code": "CONFIGURATION_ERROR"},
        ) from exc
    except Exception as exc:
        logger.exception("Pipeline error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"detail": "Analysis pipeline failed.", "error_code": "INTERNAL_ERROR"},
        ) from exc

    warnings.extend(result.analysis_warnings)

    return PdfAnalysisResponse(
        filename=filename,
        section_identification=section,
        project_context=ctx,
        analysis=result,
        pipeline_warnings=warnings,
    )


# ── Reference extraction helper ───────────────────────────────────────────────

_REF_HEADINGS = [
    "references", "bibliography", "works cited",
    "list of references", "reference list",
]

# Sections that commonly follow the reference list in a project report.
# Reaching one of these marks the end of the reference block.
_REF_STOP_HEADINGS = [
    "appendix", "appendices", "annexure",
    "acknowledgement", "acknowledgements", "acknowledgment", "acknowledgments",
    "declaration",
]

# A reference entry numbered "[12] Author, ..." — IEEE / ACM style.
_REF_BRACKET_NUM_RE = re.compile(r"^\[(\d{1,4})\]\s+")
# A reference entry numbered "12. Author, ..." or "12) Author, ..." — plain
# numeric style.  Requires an uppercase letter right after the marker so a
# stray "3.14" or similar mid-sentence number is never mistaken for one.
_REF_PLAIN_NUM_RE = re.compile(r"^(\d{1,4})[\.\)]\s+(?=[A-Z])")


def _extract_references(text: str) -> list[ReferenceEntry]:
    """
    Extract individual reference-list entries from the document text.

    PDF text extraction gives one line per *visual* line of the PDF, not
    one line per reference — a single reference that wraps across two or
    three lines is indistinguishable, line-by-line, from three separate
    references, and consecutive references are rarely separated by a
    blank line the way this function used to assume.

    To split entries reliably this looks for the numbering convention the
    reference list actually uses — bracketed ``[12]`` or plain ``12.`` —
    and treats a line starting with that marker as the start of a new
    entry, merging every following unmarked line into it as a wrapped
    continuation.  The marker's own number becomes the reference's index,
    so it lines up with numeric in-text citations even if an entry is
    missing or the numbering is irregular.

    When no numeric marker is used at all (e.g. an unnumbered APA-style
    list), this falls back to treating blank lines as the boundary
    between entries, matching the only signal available in that case.
    """
    lines = text.splitlines()
    start = _find_references_start(lines)
    if start is None:
        return []

    body_lines = _collect_reference_body(lines, start)
    raw_entries = _split_reference_entries(body_lines)

    result: list[ReferenceEntry] = []
    for pos, (marker_index, entry_text) in enumerate(raw_entries, start=1):
        if len(entry_text) < 15:
            continue
        idx = marker_index if marker_index is not None else pos
        doi = _extract_doi_from_text(entry_text)
        result.append(ReferenceEntry(index=idx, raw_text=entry_text, doi=doi))
    return result


def _find_references_start(lines: list[str]) -> Optional[int]:
    for i, line in enumerate(lines):
        n = re.sub(r"^[\divxlcIVXLC]+[\.\)]\s*", "", line.strip().lower()).rstrip(":.- ")
        if any(n == h for h in _REF_HEADINGS):
            return i + 1
    return None


def _collect_reference_body(lines: list[str], start: int) -> list[str]:
    """Lines from the References heading up to (but excluding) the next
    known trailing section, or to the end of the document."""
    body: list[str] = []
    for line in lines[start:]:
        n = re.sub(r"^[\divxlcIVXLC]+[\.\)]\s*", "", line.strip().lower()).rstrip(":.- ")
        if n and any(n == h for h in _REF_STOP_HEADINGS):
            break
        body.append(line)
    return body


def _split_reference_entries(lines: list[str]) -> list[tuple[Optional[int], str]]:
    """
    Choose a splitting strategy based on the numbering style actually
    observed in the block, then split into (marker_index, entry_text)
    pairs.  marker_index is None when no reliable numeric marker exists,
    in which case the caller assigns a positional index.
    """
    non_blank = [line.strip() for line in lines if line.strip()]
    bracket_hits = sum(1 for s in non_blank if _REF_BRACKET_NUM_RE.match(s))
    plain_hits = sum(1 for s in non_blank if _REF_PLAIN_NUM_RE.match(s))

    # Require at least two hits before trusting a marker style — a single
    # match is too weak a signal (e.g. a lone "[1]" inside prose).
    if bracket_hits >= 2 and bracket_hits >= plain_hits:
        return _split_by_marker(lines, _REF_BRACKET_NUM_RE)
    if plain_hits >= 2:
        return _split_by_marker(lines, _REF_PLAIN_NUM_RE)
    return _split_by_blank_lines(lines)


def _split_by_marker(
    lines: list[str], marker_re: re.Pattern[str]
) -> list[tuple[Optional[int], str]]:
    entries: list[tuple[Optional[int], str]] = []
    current_idx: Optional[int] = None
    current: list[str] = []
    started = False

    for line in lines:
        s = line.strip()
        if not s:
            continue
        m = marker_re.match(s)
        if m:
            if started:
                entries.append((current_idx, " ".join(current).strip()))
            current_idx = int(m.group(1))
            current = [s[m.end():].strip()]
            started = True
        elif started:
            current.append(s)
        # Text before the first marker (e.g. a lead-in sentence) is not
        # part of any reference entry — ignored.
    if started:
        entries.append((current_idx, " ".join(current).strip()))
    return entries


def _split_by_blank_lines(lines: list[str]) -> list[tuple[Optional[int], str]]:
    entries: list[tuple[Optional[int], str]] = []
    current: list[str] = []

    for line in lines:
        s = line.strip()
        if not s:
            if current:
                entries.append((None, " ".join(current).strip()))
                current = []
            continue
        current.append(s)
    if current:
        entries.append((None, " ".join(current).strip()))
    return entries


def _extract_doi_from_text(text: str) -> Optional[str]:
    """
    Extract DOI from reference text if present.
    
    Common patterns:
    - doi:10.1234/example
    - DOI: 10.1234/example
    - https://doi.org/10.1234/example
    
    Returns None if no DOI found.
    """
    # Pattern: optional prefix (doi, DOI, https://doi.org/) followed by 10.xxxx/...
    doi_pattern = r"(?:doi|DOI)?:?\s*(?:https?://doi\.org/)?(10\.\d{4,}(?:\.\d+)?/[^\s,;]+)"
    match = re.search(doi_pattern, text, re.IGNORECASE)
    if match:
        doi = match.group(1)
        # Clean up trailing punctuation that's not part of DOI
        doi = re.sub(r"[.,;)\]]+$", "", doi)
        return doi
    return None
