"""
Preview adapters — ReviewerLens Phase 1B.

Converts the existing full Agent 1 LiteratureAnalysisResult into a
score-redacted Agent1PreviewPayload for the new preview API.

Agent 1's internal scoring behaviour is unchanged. The score is simply not
exposed on the new /api/reviews/preview endpoint.
"""
from __future__ import annotations

from app.schemas.literature import LiteratureAnalysisResult
from app.schemas.review import Agent1PreviewPayload


def to_agent1_preview(result: LiteratureAnalysisResult) -> Agent1PreviewPayload:
    return Agent1PreviewPayload(
        project_title=result.project_title,
        citation_extraction=result.citation_extraction,
        reference_mapping=result.reference_mapping,
        paper_analyses=result.paper_analyses,
        topic_analysis=result.topic_analysis,
        objective_alignment=result.objective_alignment,
        research_gap=result.research_gap,
        recommendations=result.recommendations,
        analysis_warnings=result.analysis_warnings,
    )
