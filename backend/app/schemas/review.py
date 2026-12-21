"""
Review orchestration schemas — ReviewerLens Phase 1B.

The preview API returns a CombinedReviewResult. Individual agent statuses and
sub-stage statuses are preserved verbatim; an aggregate is computed but never
hides a FAILED.

Agent 1 payload is score-redacted (Agent1PreviewPayload): the existing
`scores` field is intentionally omitted from the preview response. The
existing /api/agent1/analyze-pdf endpoint is NOT changed and continues to
return the full LiteratureAnalysisResult with scores.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.review.run_status import AgentRunStatus
from app.review.section_registry import SectionContentStatus, SectionKind
from app.review.stages import ReviewStage
from app.schemas.extraction import SectionStatus
from app.schemas.literature import (
    CitationExtractionResult,
    ObjectiveAlignmentResult,
    PaperAnalysisResult,
    Recommendation,
    ReferenceMappingResult,
    ResearchGapResult,
    SupportLevel,
    TopicAnalysisResult,
)


# ── Agent 1 score-redacted preview payload ────────────────────────────────────


class Agent1PreviewPayload(BaseModel):
    """Agent 1 result without the `scores` field for preview responses.

    Mirrors LiteratureAnalysisResult but omits scores (per Phase 1B: no
    scoring exposed in the new preview API).
    """
    project_title: str
    citation_extraction: CitationExtractionResult
    reference_mapping: ReferenceMappingResult
    paper_analyses: list[PaperAnalysisResult]
    topic_analysis: TopicAnalysisResult
    objective_alignment: ObjectiveAlignmentResult
    research_gap: ResearchGapResult
    recommendations: list[Recommendation] = Field(default_factory=list)
    analysis_warnings: list[str] = Field(default_factory=list)


# ── Agent 1 outcome ───────────────────────────────────────────────────────────


class Agent1RunOutcome(BaseModel):
    status: AgentRunStatus
    result: Optional[Agent1PreviewPayload] = None
    reason: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


# ── Agent 2 MA schema (new) ───────────────────────────────────────────────────


class ModuleAlignmentItem(BaseModel):
    objective_index: int = Field(..., ge=1)
    objective_text: str
    support_level: SupportLevel
    supporting_modules: list[int] = Field(default_factory=list)
    reasoning: str


class ModuleAlignmentResult(BaseModel):
    project_title: str
    objectives: list[str]
    modules: list[str]
    alignments: list[ModuleAlignmentItem]
    unmatched_modules: list[int] = Field(default_factory=list)
    strongly_supported_objectives: list[int] = Field(default_factory=list)
    weakly_supported_objectives: list[int] = Field(default_factory=list)
    analysis_warnings: list[str] = Field(default_factory=list)


# ── Agent 2 AV payload (reuse existing architecture schema types) ─────────────


class Agent2AvPayload(BaseModel):
    """Score-redacted / summary view over the existing Agent 2 architecture
    analysis output. Preserves detection + verification structures; omits
    anything that would introduce a new combined score."""
    diagrams_detected: int
    # We re-expose the full DiagramAnalysis list because it carries status,
    # not a score. Serialised through Pydantic's dict() path.
    diagram_analyses: list[dict[str, Any]] = Field(default_factory=list)
    pipeline_warnings: list[str] = Field(default_factory=list)
    processing_summary: dict[str, Any] = Field(default_factory=dict)


# ── Agent 2 sub-stage + aggregate outcomes ────────────────────────────────────


class Agent2SubStageOutcome(BaseModel):
    name: str  # "AV" or "MA"
    status: AgentRunStatus
    reason: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)
    # One of these will be populated when status is COMPLETED or PARTIAL.
    av_result: Optional[Agent2AvPayload] = None
    ma_result: Optional[ModuleAlignmentResult] = None


class Agent2RunOutcome(BaseModel):
    status: AgentRunStatus  # aggregate
    av: Agent2SubStageOutcome
    ma: Agent2SubStageOutcome
    warnings: list[str] = Field(default_factory=list)


# ── Section summary ───────────────────────────────────────────────────────────


class SectionSummaryEntry(BaseModel):
    kind: SectionKind
    identification_status: SectionStatus
    content_status: SectionContentStatus
    heading_found: Optional[str] = None
    start_page: Optional[int] = None
    end_page: Optional[int] = None
    body_char_count: int = 0
    body_word_count: int = 0
    note: Optional[str] = None


# ── Combined result ───────────────────────────────────────────────────────────


class CombinedReviewResult(BaseModel):
    stage: ReviewStage
    filename: str
    agent1: Agent1RunOutcome
    agent2: Agent2RunOutcome
    review_aggregate_status: AgentRunStatus
    section_registry_summary: list[SectionSummaryEntry] = Field(default_factory=list)
    processing_warnings: list[str] = Field(default_factory=list)
