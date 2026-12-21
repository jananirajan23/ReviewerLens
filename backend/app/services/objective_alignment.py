"""
Objective Alignment Service — ReviewerLens Gate 2.

Responsibility
──────────────
Analyse every project objective individually and determine how strongly
the literature supports each one.

The spec explicitly requires per-objective analysis — not one overall
alignment statement.  This service enforces that requirement.

Public interface
────────────────
  analyse_objective_alignment(input, paper_analyses, llm_client)
      -> ObjectiveAlignmentResult
"""

from __future__ import annotations

import logging

from app.agents.prompts.literature_prompts import (
    OBJECTIVE_ALIGNMENT_SYSTEM,
    objective_alignment_user,
)
from app.schemas.literature import (
    Evidence,
    EvidenceSource,
    LiteratureAnalysisInput,
    ObjectiveAlignmentItem,
    ObjectiveAlignmentResult,
    PaperAnalysisResult,
    SupportLevel,
)
from app.services.llm_client import LLMClient, LLMClientError
from app.services.paper_analysis import _parse_evidence_list, _safe_enum
from app.services.topic_analysis import _build_papers_summary

logger = logging.getLogger(__name__)


# ── Public interface ──────────────────────────────────────────────────────────


def analyse_objective_alignment(
    analysis_input: LiteratureAnalysisInput,
    paper_analyses: list[PaperAnalysisResult],
    llm_client: LLMClient,
) -> ObjectiveAlignmentResult:
    """
    Assess literature alignment for each project objective.

    Parameters
    ----------
    analysis_input : LiteratureAnalysisInput
    paper_analyses : list[PaperAnalysisResult]
    llm_client : LLMClient

    Returns
    -------
    ObjectiveAlignmentResult
    """
    papers_summary = _build_papers_summary(paper_analyses)
    survey_excerpt = analysis_input.literature_survey

    try:
        raw = llm_client.chat_json(
            system_prompt=OBJECTIVE_ALIGNMENT_SYSTEM,
            user_prompt=objective_alignment_user(
                project_title=analysis_input.project_title,
                objectives=analysis_input.objectives,
                papers_summary=papers_summary,
                literature_survey_excerpt=survey_excerpt,
            ),
        )
        return _parse_alignment_result(raw, analysis_input.objectives)

    except LLMClientError as exc:
        logger.warning("LLM objective alignment failed: %s", exc)
        return _fallback_alignment_result(analysis_input.objectives)


# ── Private helpers ───────────────────────────────────────────────────────────


def _parse_alignment_result(
    raw: dict, objectives: list[str]
) -> ObjectiveAlignmentResult:
    """Parse the LLM JSON response into an ObjectiveAlignmentResult."""
    alignments: list[ObjectiveAlignmentItem] = []

    for item in raw.get("alignments") or []:
        if not isinstance(item, dict):
            continue
        obj_index = item.get("objective_index")
        if obj_index is None:
            continue
        try:
            obj_index = int(obj_index)
        except (TypeError, ValueError):
            continue

        obj_text = item.get("objective_text") or (
            objectives[obj_index - 1] if 1 <= obj_index <= len(objectives) else ""
        )
        support_level = _safe_enum(
            SupportLevel, item.get("support_level"), SupportLevel.WEAK
        )
        supporting_refs = [
            int(r) for r in (item.get("supporting_references") or [])
            if str(r).isdigit()
        ]
        reasoning = item.get("reasoning") or "No reasoning provided."
        evidence = _parse_evidence_list(item.get("evidence") or [])

        alignments.append(
            ObjectiveAlignmentItem(
                objective_index=obj_index,
                objective_text=obj_text,
                support_level=support_level,
                supporting_references=supporting_refs,
                reasoning=reasoning,
                evidence=evidence,
            )
        )

    # Ensure every objective has an entry — fill missing ones with WEAK/no-evidence.
    existing_indices = {a.objective_index for a in alignments}
    for i, obj_text in enumerate(objectives, start=1):
        if i not in existing_indices:
            logger.warning(
                "Objective %d missing from LLM alignment response — adding placeholder.", i
            )
            alignments.append(
                ObjectiveAlignmentItem(
                    objective_index=i,
                    objective_text=obj_text,
                    support_level=SupportLevel.WEAK,
                    supporting_references=[],
                    reasoning="Alignment assessment was not returned for this objective.",
                    evidence=[],
                )
            )

    # Sort by objective index for consistent output.
    alignments.sort(key=lambda a: a.objective_index)

    strongly_supported = [
        a.objective_index for a in alignments
        if a.support_level == SupportLevel.STRONG
    ]
    weakly_supported = [
        a.objective_index for a in alignments
        if a.support_level in (SupportLevel.WEAK, SupportLevel.NONE)
    ]

    return ObjectiveAlignmentResult(
        alignments=alignments,
        strongly_supported=strongly_supported,
        weakly_supported=weakly_supported,
    )


def _fallback_alignment_result(objectives: list[str]) -> ObjectiveAlignmentResult:
    """Return a minimal result when LLM analysis fails."""
    alignments = [
        ObjectiveAlignmentItem(
            objective_index=i,
            objective_text=obj,
            support_level=SupportLevel.WEAK,
            supporting_references=[],
            reasoning="Objective alignment analysis could not be completed due to an LLM error.",
            evidence=[
                Evidence(
                    source=EvidenceSource.MODEL_INFERENCE,
                    content="LLM call failed; alignment could not be determined.",
                    is_inference=True,
                )
            ],
        )
        for i, obj in enumerate(objectives, start=1)
    ]
    return ObjectiveAlignmentResult(
        alignments=alignments,
        strongly_supported=[],
        weakly_supported=[a.objective_index for a in alignments],
    )
