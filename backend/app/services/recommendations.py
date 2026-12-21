"""
Recommendation Generator — ReviewerLens Gate 2.

Responsibility
──────────────
Generate specific, actionable improvement recommendations from the
weaknesses detected in the earlier analysis stages.

Recommendations must:
  - Identify the exact weakness (not just "add more papers").
  - Explain why the weakness matters.
  - Suggest a concrete action the student can take.
  - Be traceable to specific findings from topic/alignment/gap analysis.

The LLM receives structured weakness summaries — not the raw survey — so
its recommendations are grounded in the analysis pipeline's own findings
rather than re-interpreting the text from scratch.

Public interface
────────────────
  generate_recommendations(input, topic_result, alignment_result,
                            gap_result, mapping_result, llm_client)
      -> list[Recommendation]
"""

from __future__ import annotations

import logging

from app.agents.prompts.literature_prompts import (
    RECOMMENDATIONS_SYSTEM,
    recommendations_user,
)
from app.schemas.literature import (
    LiteratureAnalysisInput,
    ObjectiveAlignmentResult,
    Recommendation,
    ReferenceMappingResult,
    ResearchGapResult,
    TopicAnalysisResult,
)
from app.services.llm_client import LLMClient, LLMClientError

logger = logging.getLogger(__name__)


# ── Public interface ──────────────────────────────────────────────────────────


def generate_recommendations(
    analysis_input: LiteratureAnalysisInput,
    topic_result: TopicAnalysisResult,
    alignment_result: ObjectiveAlignmentResult,
    gap_result: ResearchGapResult,
    mapping_result: ReferenceMappingResult,
    llm_client: LLMClient,
) -> list[Recommendation]:
    """
    Generate improvement recommendations from identified weaknesses.

    Parameters
    ----------
    analysis_input         : Full student input
    topic_result           : Topic coverage analysis
    alignment_result       : Objective alignment analysis
    gap_result             : Research gap analysis
    mapping_result         : Reference mapping result (for citation issues)
    llm_client             : Injected LLM client

    Returns
    -------
    list[Recommendation]
        May be empty if no significant weaknesses were detected.
    """
    gap_descriptions = [g.description for g in gap_result.derived_gaps]
    if gap_result.claimed_gap_assessment:
        from app.schemas.literature import SupportLevel
        cga = gap_result.claimed_gap_assessment
        if cga.support_level in (SupportLevel.NONE, SupportLevel.WEAK):
            gap_descriptions.append(
                f"Student's claimed gap appears unsupported: {cga.claimed_gap_text[:100]}"
            )

    try:
        raw = llm_client.chat_json(
            system_prompt=RECOMMENDATIONS_SYSTEM,
            user_prompt=recommendations_user(
                project_title=analysis_input.project_title,
                weakly_covered_topics=topic_result.weakly_covered_topics,
                missing_topics=topic_result.missing_topics,
                weakly_supported_objective_indices=alignment_result.weakly_supported,
                objectives=analysis_input.objectives,
                gap_descriptions=gap_descriptions,
                uncited_reference_count=mapping_result.total_uncited,
                unmatched_citation_count=mapping_result.total_unmatched_citations,
            ),
        )
        return _parse_recommendations(raw)

    except LLMClientError as exc:
        logger.warning("LLM recommendation generation failed: %s", exc)
        return []


# ── Private helpers ───────────────────────────────────────────────────────────


def _parse_recommendations(raw: dict) -> list[Recommendation]:
    """Parse LLM JSON into a list of Recommendation objects."""
    items: list[Recommendation] = []
    for item in raw.get("recommendations") or []:
        if not isinstance(item, dict):
            continue
        issue = item.get("issue_summary") or ""
        why = item.get("why_it_matters") or ""
        action = item.get("suggested_action") or ""
        if not (issue and why and action):
            continue  # skip malformed entries

        obj_indices = [
            int(o) for o in (item.get("related_objective_indices") or [])
            if str(o).isdigit()
        ]
        topics = [str(t) for t in (item.get("related_topics") or []) if t]
        priority_raw = item.get("priority") or "medium"
        priority = priority_raw if priority_raw in ("high", "medium", "low") else "medium"

        items.append(
            Recommendation(
                issue_summary=issue,
                why_it_matters=why,
                suggested_action=action,
                related_objective_indices=obj_indices,
                related_topics=topics,
                priority=priority,
            )
        )
    return items
