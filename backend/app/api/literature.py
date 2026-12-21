"""
Literature Analysis API Router — ReviewerLens Gate 2.

Endpoint
────────
POST /api/literature/analyze

Accepts a structured LiteratureAnalysisInput payload, validates it,
runs the full Literature Agent pipeline, and returns a
LiteratureAnalysisResult.

Error handling follows the same convention as Gate 1:
  { "detail": "...", "error_code": "..." }
Raw stack traces are never returned to the client.
"""

import logging

from fastapi import APIRouter, HTTPException, status

from app.schemas.literature import LiteratureAnalysisInput, LiteratureAnalysisResult
from app.services.llm_client import LLMClient, LLMClientError
from app.agents.literature_agent import run_literature_analysis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/literature", tags=["literature"])


@router.post(
    "/analyze",
    response_model=LiteratureAnalysisResult,
    status_code=status.HTTP_200_OK,
    summary="Analyse a literature survey",
    description=(
        "Runs the Literature Survey Verification Agent pipeline on the "
        "supplied project and literature data.\n\n"
        "Returns a fully structured result including citation analysis, "
        "topic coverage, objective alignment, research gaps, "
        "recommendations, and a numerical literature score.\n\n"
        "**Note:** This endpoint calls an external LLM. Ensure "
        "`LLM_API_KEY` and `LLM_BASE_URL` are configured in `.env`."
    ),
    responses={
        200: {"description": "Analysis completed successfully."},
        400: {"description": "Invalid input — validation failed."},
        503: {"description": "LLM service unavailable."},
        500: {"description": "Unexpected server error."},
    },
)
async def analyze_literature(
    payload: LiteratureAnalysisInput,
) -> LiteratureAnalysisResult:
    """
    Run the full literature analysis pipeline.

    Steps
    ─────
    1. FastAPI validates the payload against LiteratureAnalysisInput.
    2. Build an LLMClient from the current settings.
    3. Delegate to the literature agent pipeline.
    4. Return the structured result.
    """
    logger.info(
        "Literature analysis request received for project: '%s' "
        "(%d objectives, %d references)",
        payload.project_title,
        len(payload.objectives),
        len(payload.references),
    )

    llm_client = LLMClient()

    try:
        result = run_literature_analysis(
            analysis_input=payload,
            llm_client=llm_client,
        )
    except LLMClientError as exc:
        logger.error("LLM unavailable during analysis: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "detail": (
                    "The LLM service is currently unavailable. "
                    "Please check your LLM_API_KEY and LLM_BASE_URL settings "
                    "and try again."
                ),
                "error_code": "LLM_UNAVAILABLE",
            },
        ) from exc
    except ValueError as exc:
        # Raised by scoring engine when weights don't sum to 1.0
        logger.error("Configuration error during analysis: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": str(exc),
                "error_code": "CONFIGURATION_ERROR",
            },
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error during literature analysis: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "detail": "An unexpected error occurred during analysis.",
                "error_code": "INTERNAL_ERROR",
            },
        ) from exc

    return result
