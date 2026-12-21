"""
Literature Survey Verification Agent — ReviewerLens Gate 2.

This module is the controlled pipeline orchestrator for Agent 1.

Pipeline
────────
Input
 ↓  validate
 ↓  extract citations
 ↓  map references
 ↓  retrieve metadata
 ↓  analyse papers (relevance, recency, contribution)
 ↓  analyse topics
 ↓  analyse objective alignment
 ↓  analyse research gaps
 ↓  generate recommendations
 ↓  deterministic scoring
 ↓
LiteratureAnalysisResult

Design rules
────────────
* This is a controlled pipeline — not an autonomous agent that decides
  its own workflow.
* Each stage is a separate service call.  Stages are run in order and
  each stage's output is the input to the next.
* LLM calls happen only inside the individual analysis services.
  The orchestrator itself makes no LLM calls.
* Metadata retrieval uses the configured provider (or injected mock).
* Failures in individual stages produce degraded-but-complete output
  (never a crash) thanks to graceful fallbacks in each service.
* Warnings from each stage accumulate into analysis_warnings so the
  caller can see what was degraded without inspecting logs.

Public interface
────────────────
  run_literature_analysis(input, llm_client, metadata_provider)
      -> LiteratureAnalysisResult
"""

from __future__ import annotations

import logging
from typing import Optional

from app.schemas.literature import (
    LiteratureAnalysisInput,
    LiteratureAnalysisResult,
    ReferenceEntry,
)
from app.services.citation_extractor import extract_citations
from app.services.llm_client import LLMClient
from app.services.metadata_service import (
    MetadataProvider,
    retrieve_metadata_for_references,
)
from app.services.objective_alignment import analyse_objective_alignment
from app.services.paper_analysis import analyse_papers
from app.services.recommendations import generate_recommendations
from app.services.reference_mapper import map_references
from app.services.research_gap import analyse_research_gaps
from app.services.scoring import compute_scores
from app.services.topic_analysis import analyse_topics

logger = logging.getLogger(__name__)


# ── Public interface ──────────────────────────────────────────────────────────


def run_literature_analysis(
    analysis_input: LiteratureAnalysisInput,
    llm_client: LLMClient,
    metadata_provider: Optional[MetadataProvider] = None,
) -> LiteratureAnalysisResult:
    """
    Run the full Literature Survey Verification Agent pipeline.

    Parameters
    ----------
    analysis_input : LiteratureAnalysisInput
        Validated student input.
    llm_client : LLMClient
        LLM client to inject into all analysis services.
    metadata_provider : MetadataProvider | None
        Override the metadata provider (used in tests).
        When None, the default provider from settings is used.

    Returns
    -------
    LiteratureAnalysisResult
        Fully populated result.  Never raises — all failures produce
        degraded output captured in analysis_warnings.
    """
    warnings: list[str] = []
    project_title = analysis_input.project_title
    logger.info("Literature analysis pipeline starting for: '%s'", project_title)

    # ── 1. Assign reference indices ───────────────────────────────────────────
    # Ensure every reference has a 1-based index before downstream use.
    indexed_refs = _assign_indices(analysis_input.references)
    analysis_input = analysis_input.model_copy(update={"references": indexed_refs})

    # ── 2. Citation extraction ────────────────────────────────────────────────
    logger.info("Stage 1/9: Citation extraction")
    citation_result = extract_citations(analysis_input.literature_survey)
    if citation_result.total_found == 0:
        warnings.append(
            "No citations were detected in the literature survey. "
            "Ensure the survey contains inline citations."
        )

    # ── 3. Reference mapping ──────────────────────────────────────────────────
    logger.info("Stage 2/9: Reference mapping")
    mapping_result = map_references(citation_result, analysis_input.references)
    if mapping_result.total_unmatched_citations > 0:
        warnings.append(
            f"{mapping_result.total_unmatched_citations} citation(s) could not be "
            "matched to any reference entry."
        )
    if mapping_result.total_uncited > 0:
        warnings.append(
            f"{mapping_result.total_uncited} reference(s) appear in the list but "
            "were never cited in the survey."
        )

    # ── 4. Metadata retrieval ─────────────────────────────────────────────────
    logger.info("Stage 3/9: Metadata retrieval")
    metadata_results = retrieve_metadata_for_references(
        analysis_input.references,
        provider=metadata_provider,
    )
    successful_metadata = sum(
        1 for r in metadata_results if r.metadata and r.metadata.retrieval_success
    )
    if successful_metadata < len(analysis_input.references):
        warnings.append(
            f"Metadata could only be retrieved for {successful_metadata}/"
            f"{len(analysis_input.references)} references. "
            "Analysis quality may be reduced for papers without metadata."
        )

    # ── 5. Paper analysis (relevance, recency, contribution) ──────────────────
    logger.info("Stage 4/9: Paper analysis")
    paper_analyses = analyse_papers(analysis_input, metadata_results, llm_client)

    # ── 6. Topic analysis ─────────────────────────────────────────────────────
    logger.info("Stage 5/9: Topic analysis")
    topic_result = analyse_topics(analysis_input, paper_analyses, llm_client)
    if not topic_result.identified_topics:
        warnings.append(
            "Topic analysis did not identify any project topics. "
            "Topic coverage assessment may be incomplete."
        )

    # ── 7. Objective alignment ────────────────────────────────────────────────
    logger.info("Stage 6/9: Objective alignment")
    alignment_result = analyse_objective_alignment(
        analysis_input, paper_analyses, llm_client
    )

    # ── 8. Research gap analysis ──────────────────────────────────────────────
    logger.info("Stage 7/9: Research gap analysis")
    gap_result = analyse_research_gaps(
        analysis_input, topic_result, alignment_result, llm_client
    )

    # ── 9. Recommendations ────────────────────────────────────────────────────
    logger.info("Stage 8/9: Recommendation generation")
    recommendations = generate_recommendations(
        analysis_input,
        topic_result,
        alignment_result,
        gap_result,
        mapping_result,
        llm_client,
    )

    # ── 10. Deterministic scoring ─────────────────────────────────────────────
    logger.info("Stage 9/9: Scoring")
    scores = compute_scores(paper_analyses, topic_result, alignment_result, gap_result)

    logger.info(
        "Literature analysis complete for '%s' — overall score: %.1f",
        project_title,
        scores.overall,
    )

    return LiteratureAnalysisResult(
        project_title=project_title,
        citation_extraction=citation_result,
        reference_mapping=mapping_result,
        paper_analyses=paper_analyses,
        topic_analysis=topic_result,
        objective_alignment=alignment_result,
        research_gap=gap_result,
        recommendations=recommendations,
        scores=scores,
        analysis_warnings=warnings,
    )


# ── Private helpers ───────────────────────────────────────────────────────────


def _assign_indices(references: list[ReferenceEntry]) -> list[ReferenceEntry]:
    """Ensure every reference has a non-None 1-based index."""
    result: list[ReferenceEntry] = []
    for pos, ref in enumerate(references, start=1):
        if ref.index is not None:
            result.append(ref)
        else:
            result.append(ref.model_copy(update={"index": pos}))
    return result
