"""
Agent 2 API Router — Architecture Diagram Verification.

POST /api/agent2/analyze-architecture
    Full architecture diagram verification pipeline:
    1. Validate and extract PDF (reuse Gate 1)
    2. Detect all architecture diagram candidates
    3. For each diagram:
       a. Extract visual evidence (OCR + CV)
       b. Build structured evidence
       c. Run text-only LLM verification
    4. Return multi-diagram analysis results

CRITICAL: LLM receives ONLY structured JSON evidence, NEVER diagram images.
This is a core research constraint.

Error handling matches existing Agent 1 convention.
"""
from __future__ import annotations

import logging
import os
from typing import Annotated, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.core.config import settings
from app.schemas.architecture import (
    ArchitectureAnalysisResponse,
    DiagramAnalysis,
    DiagramDetectionStatus,
)
from app.schemas.document import ExtractionStatus
from app.services.architecture_evidence import EvidenceBuilder
from app.services.architecture_extraction import ArchitectureExtractor
from app.services.architecture_ocr import ArchitectureOCRError
from app.services.architecture_verification import ArchitectureVerifier
from app.services.diagram_detection import DiagramDetector, DiagramDetectionError
from app.services.llm_client import LLMClient
from app.services.pdf_ingestion import DocumentIngestionError, extract_document

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agent2", tags=["agent2"])


# Tesseract path configuration
# Set via environment variable or use common Windows default
TESSERACT_CMD = os.environ.get(
    "TESSERACT_CMD",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)


@router.post(
    "/analyze-architecture",
    response_model=ArchitectureAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload PDF and analyze architecture diagrams",
    description=(
        "**Agent 2: Architecture Diagram Verification Pipeline**\n\n"
        "Analyzes architecture diagrams in a research paper PDF.\n\n"
        "Pipeline stages:\n"
        "1. PDF validation & text extraction\n"
        "2. Architecture diagram detection (may find 0-N diagrams)\n"
        "3. For each diagram:\n"
        "   - Visual extraction (OCR + computer vision)\n"
        "   - Structured evidence generation\n"
        "   - Text-only LLM semantic verification\n\n"
        "**IMPORTANT:** The LLM receives ONLY structured JSON evidence, "
        "NEVER the diagram image. This is a research constraint.\n\n"
        "Requires:\n"
        "- `LLM_API_KEY` in `.env`\n"
        "- `tesseract-ocr` installed on system\n"
        "- OpenCV dependencies (opencv-python)"
    ),
    responses={
        200: {"description": "Analysis complete. Check diagram_analyses for results."},
        400: {"description": "Invalid file, no extractable text, or processing error."},
        503: {"description": "LLM or OCR service unavailable."},
        500: {"description": "Unexpected pipeline error."},
    },
)
async def analyze_architecture(
    file: Annotated[UploadFile, File(description="Research paper PDF")],
) -> ArchitectureAnalysisResponse:
    """
    Analyze architecture diagrams in a research paper PDF.
    
    Returns analysis for ALL detected architecture diagrams.
    """
    filename = file.filename or "upload.pdf"
    warnings: list[str] = []
    
    logger.info(f"Starting Agent 2 analysis for: {filename}")
    
    # ── 1. Extension check ────────────────────────────────────────────────────
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "detail": f"Only PDF files are accepted. Got: '{filename}'.",
                "error_code": "INVALID_EXTENSION"
            },
        )
    
    # ── 2. Read bytes ─────────────────────────────────────────────────────────
    try:
        pdf_bytes = await file.read()
    except Exception as exc:
        logger.exception("Failed to read file: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": "Failed to read uploaded file.",
                "error_code": "READ_ERROR"
            },
        ) from exc
    finally:
        await file.close()
    
    if len(pdf_bytes) > settings.max_upload_size_bytes:
        mb = settings.max_upload_size_bytes / (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "detail": f"File exceeds the {mb:.0f} MB limit.",
                "error_code": "FILE_TOO_LARGE"
            },
        )
    
    # ── 3. PDF text extraction (Gate 1) ───────────────────────────────────────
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
            detail={
                "detail": "PDF extraction failed.",
                "error_code": "EXTRACTION_ERROR"
            },
        ) from exc
    
    if doc.extraction_metadata.extraction_status == ExtractionStatus.FAILED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "detail": (
                    "No text could be extracted. "
                    "Please provide a text-based (non-scanned) PDF."
                ),
                "error_code": "NO_TEXT_EXTRACTED"
            },
        )
    
    if doc.extraction_metadata.extraction_status == ExtractionStatus.PARTIAL:
        warnings.append(
            f"Only {doc.extraction_metadata.pages_with_text}/"
            f"{doc.extraction_metadata.total_pages} pages had extractable text."
        )
    
    # ── 4. Detect architecture diagrams ───────────────────────────────────────
    try:
        detector = DiagramDetector()
        diagram_candidates = detector.detect_diagrams(doc, pdf_bytes)
    except DiagramDetectionError as exc:
        logger.error(f"Diagram detection failed: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": f"Diagram detection failed: {exc}",
                "error_code": "DETECTION_ERROR"
            },
        ) from exc
    
    logger.info(f"Detected {len(diagram_candidates)} diagram candidates")
    
    # Filter to architecture diagrams only (not uncertain)
    architecture_diagrams = [
        c for c in diagram_candidates
        if c.detection_status == DiagramDetectionStatus.ARCHITECTURE
    ]
    
    if len(architecture_diagrams) == 0:
        # No architecture diagrams found
        logger.info("No architecture diagrams detected")
        return ArchitectureAnalysisResponse(
            filename=filename,
            total_pages=doc.page_count,
            diagrams_detected=0,
            diagram_analyses=[],
            pipeline_warnings=[
                "No architecture diagrams were confidently identified in this PDF."
            ],
            processing_summary={
                "total_candidates": len(diagram_candidates),
                "architecture_diagrams": 0,
                "uncertain_candidates": len([
                    c for c in diagram_candidates
                    if c.detection_status == DiagramDetectionStatus.UNCERTAIN
                ])
            }
        )
    
    logger.info(f"Analyzing {len(architecture_diagrams)} architecture diagrams")
    
    # ── 5. Initialize services ────────────────────────────────────────────────
    try:
        extractor = ArchitectureExtractor(tesseract_cmd=TESSERACT_CMD)
    except ArchitectureOCRError as exc:
        logger.error(f"OCR initialization failed: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "detail": (
                    "OCR service unavailable. Tesseract not found. "
                    f"Expected at: {TESSERACT_CMD}"
                ),
                "error_code": "OCR_UNAVAILABLE"
            },
        ) from exc
    
    evidence_builder = EvidenceBuilder()
    llm_client = LLMClient()
    verifier = ArchitectureVerifier(llm_client=llm_client)
    
    # ── 6. Process each diagram ───────────────────────────────────────────────
    diagram_analyses: list[DiagramAnalysis] = []
    
    for candidate in architecture_diagrams:
        logger.info(f"Processing {candidate.diagram_id}")
        
        try:
            # Extract diagram image
            diagram_image = detector.extract_diagram_image(pdf_bytes, candidate)
            
            if diagram_image is None:
                logger.warning(f"Failed to extract image for {candidate.diagram_id}")
                warnings.append(
                    f"Could not extract image for diagram on page {candidate.page}"
                )
                continue
            
            # Extract visual evidence (OCR + CV)
            components, connections = extractor.extract(
                diagram_image,
                page=candidate.page
            )
            
            # Build structured evidence
            evidence = evidence_builder.build_evidence(
                components=components,
                connections=connections,
                page=candidate.page,
                image_width=diagram_image.shape[1],
                image_height=diagram_image.shape[0]
            )
            
            # Get relevant paper text for verification
            # Use full document text for now; could be refined to section extraction
            paper_text = doc.extracted_text
            
            # Run LLM verification (text-only - NO image sent to LLM)
            verification = verifier.verify(
                evidence, 
                paper_text,
                diagram_caption=candidate.caption
            )
            
            # Convert diagram image to base64 for frontend display
            image_base64 = detector.diagram_to_base64_png(diagram_image)
            
            # Create analysis result
            analysis = DiagramAnalysis(
                diagram_candidate=candidate,
                image_base64=image_base64,
                evidence=evidence,
                verification=verification,
                analysis_warnings=evidence.extraction_warnings
            )
            
            diagram_analyses.append(analysis)
            
            logger.info(
                f"Completed {candidate.diagram_id}: "
                f"{verification.status.value} "
                f"(confidence: {verification.confidence:.2f})"
            )
            
        except Exception as exc:
            logger.exception(f"Failed to process {candidate.diagram_id}: {exc}")
            warnings.append(
                f"Failed to analyze diagram on page {candidate.page}: {exc}"
            )
            continue
    
    # ── 7. Build response ─────────────────────────────────────────────────────
    processing_summary = {
        "total_candidates": len(diagram_candidates),
        "architecture_diagrams": len(architecture_diagrams),
        "successfully_analyzed": len(diagram_analyses),
        "failed_analyses": len(architecture_diagrams) - len(diagram_analyses),
        "average_evidence_quality": (
            sum(a.evidence.evidence_quality.overall for a in diagram_analyses) / len(diagram_analyses)
            if diagram_analyses else 0.0
        )
    }
    
    response = ArchitectureAnalysisResponse(
        filename=filename,
        total_pages=doc.page_count,
        diagrams_detected=len(diagram_analyses),
        diagram_analyses=diagram_analyses,
        pipeline_warnings=warnings,
        processing_summary=processing_summary
    )
    
    logger.info(
        f"Agent 2 analysis complete: {len(diagram_analyses)} diagrams analyzed"
    )
    
    return response


# ── Health check for Agent 2 services ─────────────────────────────────────────

@router.get(
    "/health",
    summary="Check Agent 2 service availability",
    description="Verifies that OCR (Tesseract) and LLM services are accessible."
)
async def health_check() -> dict:
    """Check availability of Agent 2 dependencies."""
    status_dict = {
        "agent2": "available",
        "services": {}
    }
    
    # Check OCR
    try:
        from app.services.architecture_ocr import ArchitectureOCR
        _ = ArchitectureOCR(tesseract_cmd=TESSERACT_CMD)
        status_dict["services"]["ocr"] = "available"
    except Exception as exc:
        status_dict["services"]["ocr"] = f"unavailable: {exc}"
        status_dict["agent2"] = "degraded"
    
    # Check LLM
    try:
        if settings.llm_api_key:
            status_dict["services"]["llm"] = "configured"
        else:
            status_dict["services"]["llm"] = "not configured"
            status_dict["agent2"] = "degraded"
    except Exception as exc:
        status_dict["services"]["llm"] = f"error: {exc}"
        status_dict["agent2"] = "degraded"
    
    return status_dict
