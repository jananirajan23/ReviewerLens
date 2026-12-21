"""
Reviews API router — ReviewerLens Phase 1B.

POST /api/reviews/preview
    Stateless multi-stage review preview. Returns a CombinedReviewResult.
    Agent 1 + Agent 2 (AV + MA) run independently; failure of one does not
    prevent the other from completing. Scores are NOT exposed (score-redacted
    preview per the Phase 1B agreement).

Error shape matches existing Agent 1 / Agent 2 convention.
"""
from __future__ import annotations

import logging
from typing import Annotated, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from app.core.config import settings
from app.review.concurrency import ReviewQueueFullError, ServiceShuttingDownError
from app.review.orchestrator import run_review
from app.review.overrides import ReviewOverrides
from app.review.stages import ReviewStage
from app.schemas.review import CombinedReviewResult
from app.services.pdf_ingestion import DocumentIngestionError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.post(
    "/preview",
    response_model=CombinedReviewResult,
    status_code=status.HTTP_200_OK,
    summary="Stateless multi-stage review preview",
    description=(
        "Runs Agent 1 (literature) and Agent 2 (architecture verification + "
        "module alignment) against a project PDF for a given stage. "
        "Each agent runs independently; one failing does not block the other. "
        "No scores are exposed in this preview response."
    ),
    responses={
        200: {"description": "Review completed — see individual agent statuses."},
        400: {"description": "Invalid file or PDF."},
        413: {"description": "File exceeds the size limit."},
        422: {"description": "Invalid form fields."},
        500: {"description": "Unexpected orchestration error."},
        503: {"description": "Review queue is full."},
    },
)
async def preview_review(
    file: Annotated[UploadFile, File(description="Project PDF to review.")],
    stage: Annotated[ReviewStage, Form(description="Review stage: R0 / R1 / R2 / FINAL")],
    project_title:        Annotated[Optional[str], Form()] = None,
    problem_statement:    Annotated[Optional[str], Form()] = None,
    objectives:           Annotated[Optional[str], Form()] = None,
    proposed_approach:    Annotated[Optional[str], Form()] = None,
    claimed_research_gap: Annotated[Optional[str], Form()] = None,
) -> CombinedReviewResult:
    filename = file.filename or "upload.pdf"

    # ── 1. Extension check ────────────────────────────────────────────────────
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "detail": f"Only PDF files are accepted. Got: '{filename}'.",
                "error_code": "INVALID_EXTENSION",
            },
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
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={
                "detail": f"File exceeds the {mb:.0f} MB limit.",
                "error_code": "FILE_TOO_LARGE",
            },
        )

    overrides = ReviewOverrides(
        project_title=project_title,
        problem_statement=problem_statement,
        objectives=objectives,
        proposed_approach=proposed_approach,
        claimed_research_gap=claimed_research_gap,
    )

    try:
        return await run_review(pdf_bytes, filename, stage, overrides)
    except ServiceShuttingDownError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"detail": str(exc), "error_code": "SERVICE_SHUTTING_DOWN"},
        ) from exc
    except ReviewQueueFullError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"detail": str(exc), "error_code": "REVIEW_QUEUE_FULL"},
        ) from exc
    except DocumentIngestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": exc.message, "error_code": exc.error_code},
        ) from exc
    except Exception as exc:
        logger.exception("Review orchestration failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": "Review orchestration failed.",
                "error_code": "ORCHESTRATION_ERROR",
            },
        ) from exc
