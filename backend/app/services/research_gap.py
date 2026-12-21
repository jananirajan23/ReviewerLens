"""
Research Gap Analysis Service — ReviewerLens Gate 2.

Responsibility
──────────────
Perform two distinct gap analyses:

  A. Claimed-gap assessment (only when the student provides one):
     Evaluate whether the literature actually supports the student's
     stated research gap.  Does NOT auto-agree.

  B. Derived-gap identification:
     Independently compare the literature against the project's problem,
     objectives, and approach to detect gaps ReviewerLens finds.

Both analyses use the outputs of the topic and alignment services as
structured context, so the LLM reasons from structured evidence rather
than re-reading the raw survey.

Public interface
────────────────
  analyse_research_gaps(input, topic_result, alignment_result, llm_client)
      -> ResearchGapResult
"""

from __future__ import annotations

import logging
from typing import Optional

from app.agents.prompts.literature_prompts import RESEARCH_GAP_SYSTEM, research_gap_user
from app.schemas.literature import (
    ClaimedGapAssessment,
    ConfidenceLevel,
    DerivedGap,
    Evidence,
    EvidenceSource,
    LiteratureAnalysisInput,
    ObjectiveAlignmentResult,
    ResearchGapResult,
    SupportLevel,
    TopicAnalysisResult,
)
from app.services.llm_client import LLMClient, LLMClientError
from app.services.paper_analysis import _parse_evidence_list, _safe_enum

logger = logging.getLogger(__name__)


# ── Public interface ──────────────────────────────────────────────────────────


def analyse_research_gaps(
    analysis_input: LiteratureAnalysisInput,
    topic_result: TopicAnalysisResult,
    alignment_result: ObjectiveAlignmentResult,
    llm_client: LLMClient,
) -> ResearchGapResult:
    """
    Perform research-gap analysis.

    Parameters
    ----------
    analysis_input : LiteratureAnalysisInput
    topic_result : TopicAnalysisResult
        Output from the topic analysis service.
    alignment_result : ObjectiveAlignmentResult
        Output from the objective alignment service.
    llm_client : LLMClient

    Returns
    -------
    ResearchGapResult
    """
    topic_summary = _summarise_topic_coverage(topic_result)
    alignment_summary = _summarise_alignments(alignment_result)

    try:
        raw = llm_client.chat_json(
            system_prompt=RESEARCH_GAP_SYSTEM,
            user_prompt=research_gap_user(
                project_title=analysis_input.project_title,
                problem_statement=analysis_input.problem_statement,
                objectives=analysis_input.objectives,
                proposed_approach=analysis_input.proposed_approach,
                claimed_gap=analysis_input.claimed_research_gap,
                topic_coverage_summary=topic_summary,
                objective_alignment_summary=alignment_summary,
            ),
        )
        return _parse_gap_result(raw, analysis_input.claimed_research_gap)

    except LLMClientError as exc:
        logger.warning("LLM research gap analysis failed: %s", exc)
        return _fallback_gap_result(analysis_input.claimed_research_gap)


# ── Private helpers ───────────────────────────────────────────────────────────


def _summarise_topic_coverage(topic_result: TopicAnalysisResult) -> str:
    """Convert topic coverage to a concise text block for the LLM prompt."""
    lines = [f"Identified topics: {', '.join(topic_result.identified_topics) or 'None'}"]
    for c in topic_result.coverage:
        lines.append(f"  - {c.topic}: {c.coverage_level.value} coverage")
    if topic_result.missing_topics:
        lines.append(f"Missing topics: {', '.join(topic_result.missing_topics)}")
    if topic_result.weakly_covered_topics:
        lines.append(f"Weakly covered: {', '.join(topic_result.weakly_covered_topics)}")
    return "\n".join(lines)


def _summarise_alignments(alignment_result: ObjectiveAlignmentResult) -> str:
    """Convert objective alignments to a concise text block for the LLM prompt."""
    lines = []
    for a in alignment_result.alignments:
        lines.append(
            f"  Objective {a.objective_index} ({a.support_level.value}): "
            f"{a.objective_text[:80]}"
        )
    if alignment_result.weakly_supported:
        lines.append(
            f"Weakly supported objectives: {alignment_result.weakly_supported}"
        )
    return "\n".join(lines)


def _parse_gap_result(
    raw: dict, claimed_gap_text: Optional[str]
) -> ResearchGapResult:
    """Parse the LLM JSON response into a ResearchGapResult."""

    # ── A. Claimed gap assessment ─────────────────────────────────────────────
    claimed_assessment: Optional[ClaimedGapAssessment] = None
    raw_claimed = raw.get("claimed_gap_assessment")
    if claimed_gap_text and raw_claimed and isinstance(raw_claimed, dict):
        support_level = _safe_enum(
            SupportLevel, raw_claimed.get("support_level"), SupportLevel.WEAK
        )
        confidence = _safe_enum(
            ConfidenceLevel, raw_claimed.get("confidence"), ConfidenceLevel.LOW
        )
        claimed_assessment = ClaimedGapAssessment(
            claimed_gap_text=claimed_gap_text,
            support_level=support_level,
            reasoning=raw_claimed.get("reasoning") or "No reasoning provided.",
            confidence=confidence,
            evidence=_parse_evidence_list(raw_claimed.get("evidence") or []),
        )

    # ── B. Derived gaps ───────────────────────────────────────────────────────
    derived_gaps: list[DerivedGap] = []
    for item in raw.get("derived_gaps") or []:
        if not isinstance(item, dict):
            continue
        description = item.get("description") or ""
        if not description:
            continue
        related_objectives = [
            int(o) for o in (item.get("related_objectives") or [])
            if str(o).isdigit()
        ]
        related_topics = [
            str(t) for t in (item.get("related_topics") or []) if t
        ]
        derived_gaps.append(
            DerivedGap(
                description=description,
                reasoning=item.get("reasoning") or "No reasoning provided.",
                related_objectives=related_objectives,
                related_topics=related_topics,
                evidence=_parse_evidence_list(item.get("evidence") or []),
            )
        )

    return ResearchGapResult(
        claimed_gap_assessment=claimed_assessment,
        derived_gaps=derived_gaps,
    )


def _fallback_gap_result(claimed_gap_text: Optional[str]) -> ResearchGapResult:
    """Return a minimal result when LLM analysis fails."""
    claimed_assessment: Optional[ClaimedGapAssessment] = None
    if claimed_gap_text:
        claimed_assessment = ClaimedGapAssessment(
            claimed_gap_text=claimed_gap_text,
            support_level=SupportLevel.WEAK,
            reasoning="Research gap analysis could not be completed due to an LLM error.",
            confidence=ConfidenceLevel.LOW,
            evidence=[
                Evidence(
                    source=EvidenceSource.MODEL_INFERENCE,
                    content="LLM call failed; gap assessment is unavailable.",
                    is_inference=True,
                )
            ],
        )
    return ResearchGapResult(
        claimed_gap_assessment=claimed_assessment,
        derived_gaps=[],
    )
