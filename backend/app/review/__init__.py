"""
ReviewerLens — Phase 1B review orchestration package.

This package wraps the existing Agent 1 and Agent 2 pipelines behind a
stage-aware, independent-execution orchestrator. It does NOT modify any
existing service or agent.

Public entry points
───────────────────
    run_review(pdf_bytes, filename, stage, overrides) -> CombinedReviewResult
    ReviewStage           — R0 / R1 / R2 / FINAL
    AgentRunStatus        — COMPLETED / PARTIAL / NOT_APPLICABLE /
                            NEEDS_MANUAL_VERIFICATION /
                            SKIPPED_MISSING_INPUTS / FAILED
"""
from app.review.stages import ReviewStage
from app.review.run_status import AgentRunStatus
from app.review.orchestrator import run_review

__all__ = ["ReviewStage", "AgentRunStatus", "run_review"]
