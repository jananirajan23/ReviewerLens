"""
Topic Analysis Service — ReviewerLens Gate 2.

Responsibility
──────────────
1. Identify the important technical/domain topics in the student's project
   (derived from problem statement, objectives, and proposed approach).
2. Assess how well the available literature covers each topic.

The LLM is asked to derive topics from the project context — not from a
predefined list.  This ensures the analysis is specific to each project.

Public interface
────────────────
  analyse_topics(input, paper_analyses, llm_client) -> TopicAnalysisResult
"""

from __future__ import annotations

import logging

from app.agents.prompts.literature_prompts import TOPIC_SYSTEM, topic_user
from app.schemas.literature import (
    CoverageLevel,
    Evidence,
    EvidenceSource,
    LiteratureAnalysisInput,
    PaperAnalysisResult,
    TopicAnalysisResult,
    TopicCoverageItem,
)
from app.services.llm_client import LLMClient, LLMClientError
from app.services.paper_analysis import _parse_evidence_list, _safe_enum

logger = logging.getLogger(__name__)


# ── Public interface ──────────────────────────────────────────────────────────


def analyse_topics(
    analysis_input: LiteratureAnalysisInput,
    paper_analyses: list[PaperAnalysisResult],
    llm_client: LLMClient,
) -> TopicAnalysisResult:
    """
    Identify project topics and assess their literature coverage.

    Parameters
    ----------
    analysis_input : LiteratureAnalysisInput
        Student's project context.
    paper_analyses : list[PaperAnalysisResult]
        Per-paper results produced by the paper analysis service.
    llm_client : LLMClient
        Injected LLM client.

    Returns
    -------
    TopicAnalysisResult
    """
    papers_summary = _build_papers_summary(paper_analyses)

    try:
        raw = llm_client.chat_json(
            system_prompt=TOPIC_SYSTEM,
            user_prompt=topic_user(
                project_title=analysis_input.project_title,
                problem_statement=analysis_input.problem_statement,
                objectives=analysis_input.objectives,
                proposed_approach=analysis_input.proposed_approach,
                papers_summary=papers_summary,
            ),
        )
        return _parse_topic_result(raw)

    except LLMClientError as exc:
        logger.warning("LLM topic analysis failed: %s", exc)
        return _fallback_topic_result()


# ── Private helpers ───────────────────────────────────────────────────────────


def _build_papers_summary(paper_analyses: list[PaperAnalysisResult]) -> str:
    """
    Build a concise text block summarising available paper metadata.
    The LLM uses this to assess topic coverage.
    """
    lines: list[str] = []
    for pa in paper_analyses:
        title = (pa.metadata.title if pa.metadata and pa.metadata.title
                 else "Title unknown")
        year = (str(pa.metadata.year) if pa.metadata and pa.metadata.year
                else "Year unknown")
        abstract_snippet = ""
        if pa.metadata and pa.metadata.abstract:
            abstract_snippet = pa.metadata.abstract[:300].replace("\n", " ")

        lines.append(
            f"[{pa.reference_index}] {title} ({year})\n"
            f"    {abstract_snippet or 'No abstract available.'}"
        )
    return "\n\n".join(lines) if lines else "No paper metadata available."


def _parse_topic_result(raw: dict) -> TopicAnalysisResult:
    """Parse the LLM JSON response into a TopicAnalysisResult."""
    identified_topics: list[str] = [
        str(t) for t in (raw.get("identified_topics") or []) if t
    ]

    coverage_items: list[TopicCoverageItem] = []
    for item in raw.get("coverage") or []:
        if not isinstance(item, dict):
            continue
        topic = item.get("topic") or ""
        if not topic:
            continue
        coverage_level = _safe_enum(
            CoverageLevel, item.get("coverage_level"), CoverageLevel.WEAK
        )
        supporting_refs = [
            int(r) for r in (item.get("supporting_references") or [])
            if str(r).isdigit()
        ]
        reasoning = item.get("reasoning") or "No reasoning provided."
        evidence = _parse_evidence_list(item.get("evidence") or [])

        coverage_items.append(
            TopicCoverageItem(
                topic=topic,
                coverage_level=coverage_level,
                supporting_references=supporting_refs,
                reasoning=reasoning,
                evidence=evidence,
            )
        )

    well_covered = [
        c.topic for c in coverage_items if c.coverage_level == CoverageLevel.STRONG
    ]
    weakly_covered = [
        c.topic for c in coverage_items if c.coverage_level == CoverageLevel.WEAK
    ]
    missing = [
        c.topic for c in coverage_items if c.coverage_level == CoverageLevel.MISSING
    ]

    return TopicAnalysisResult(
        identified_topics=identified_topics,
        coverage=coverage_items,
        well_covered_topics=well_covered,
        weakly_covered_topics=weakly_covered,
        missing_topics=missing,
    )


def _fallback_topic_result() -> TopicAnalysisResult:
    """Return a minimal result when LLM analysis fails."""
    return TopicAnalysisResult(
        identified_topics=[],
        coverage=[
            TopicCoverageItem(
                topic="Unknown (analysis failed)",
                coverage_level=CoverageLevel.WEAK,
                supporting_references=[],
                reasoning="Topic analysis could not be completed due to an LLM error.",
                evidence=[
                    Evidence(
                        source=EvidenceSource.MODEL_INFERENCE,
                        content="LLM call failed; topic coverage could not be determined.",
                        is_inference=True,
                    )
                ],
            )
        ],
        well_covered_topics=[],
        weakly_covered_topics=[],
        missing_topics=[],
    )
