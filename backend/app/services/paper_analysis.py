"""
Paper Analysis Service — ReviewerLens Gate 2.

Responsibility
──────────────
For each reference that was successfully mapped and has metadata available,
produce three assessments:

  1. Relevance    — how relevant is this paper to the student's project?
                    (LLM-assisted, uses project context + paper metadata)

  2. Recency      — how recent is the paper, and does its age matter?
                    (deterministic classification from publication year)

  3. Contribution — what does the paper contribute, and what are its limits?
                    (LLM-assisted, uses abstract when available)

Recency is intentionally deterministic so the score is reproducible.
The LLM does not decide the recency category — it is computed from the year.

Public interface
────────────────
  analyse_papers(input, metadata_results, llm_client) -> list[PaperAnalysisResult]
"""

from __future__ import annotations

import datetime
import logging
from typing import Optional

from app.agents.prompts.literature_prompts import (
    CONTRIBUTION_SYSTEM,
    RELEVANCE_SYSTEM,
    contribution_user,
    relevance_user,
)
from app.schemas.literature import (
    ConfidenceLevel,
    Evidence,
    EvidenceSource,
    LiteratureAnalysisInput,
    MetadataRetrievalResult,
    PaperAnalysisResult,
    PaperContribution,
    PaperMetadata,
    PaperRecencyResult,
    PaperRelevanceResult,
    RecencyCategory,
    ReferenceEntry,
    SupportLevel,
)
from app.services.llm_client import LLMClient, LLMClientError

logger = logging.getLogger(__name__)

# ── Recency thresholds (years back from current year) ────────────────────────
# Implementation decision (documented):
# These thresholds were chosen to reflect typical academic expectations for
# a final-year capstone project:
#   - "Recent": within 5 years — actively current literature
#   - "Foundational" / "Older relevant": 6–15 years — established work
#   - "Potentially outdated": >15 years — may need justification
# These are configurable constants here, not buried in logic.

_RECENT_YEARS = 5
_OLDER_RELEVANT_YEARS = 15
_CURRENT_YEAR = datetime.datetime.now().year


# ── Public interface ──────────────────────────────────────────────────────────


def analyse_papers(
    analysis_input: LiteratureAnalysisInput,
    metadata_results: list[MetadataRetrievalResult],
    llm_client: LLMClient,
) -> list[PaperAnalysisResult]:
    """
    Produce a PaperAnalysisResult for every reference.

    Papers without metadata still receive a recency assessment (if the
    year can be extracted from the raw reference text) and a low-confidence
    relevance assessment.

    Parameters
    ----------
    analysis_input : LiteratureAnalysisInput
        The full student input (project context).
    metadata_results : list[MetadataRetrievalResult]
        Output of the metadata retrieval step.
    llm_client : LLMClient
        Injected LLM client (allows mocking in tests).

    Returns
    -------
    list[PaperAnalysisResult]
        One result per reference.
    """
    results: list[PaperAnalysisResult] = []

    for meta_result in metadata_results:
        ref = _find_reference(analysis_input.references, meta_result.reference_index)
        if ref is None:
            logger.warning(
                "No reference found for index %d — skipping paper analysis.",
                meta_result.reference_index,
            )
            continue

        metadata = meta_result.metadata if (meta_result.metadata and
                                             meta_result.metadata.retrieval_success) else None

        relevance = _assess_relevance(analysis_input, ref, metadata, llm_client)
        recency = _assess_recency(ref, metadata)
        contribution = _assess_contribution(
            analysis_input.project_title, ref, metadata, llm_client
        )

        results.append(
            PaperAnalysisResult(
                reference_index=meta_result.reference_index,
                reference_raw_text=ref.raw_text,
                metadata=meta_result.metadata,
                relevance=relevance,
                recency=recency,
                contribution=contribution,
            )
        )

    return results


# ── Private — relevance ───────────────────────────────────────────────────────


def _assess_relevance(
    analysis_input: LiteratureAnalysisInput,
    ref: ReferenceEntry,
    metadata: Optional[PaperMetadata],
    llm_client: LLMClient,
) -> PaperRelevanceResult:
    """Call the LLM to assess paper relevance."""
    ref_index = ref.index or 0

    try:
        raw = llm_client.chat_json(
            system_prompt=RELEVANCE_SYSTEM,
            user_prompt=relevance_user(
                project_title=analysis_input.project_title,
                problem_statement=analysis_input.problem_statement,
                objectives=analysis_input.objectives,
                proposed_approach=analysis_input.proposed_approach,
                reference_index=ref_index,
                reference_raw_text=ref.raw_text,
                paper_title=metadata.title if metadata else None,
                paper_abstract=metadata.abstract if metadata else None,
                paper_year=metadata.year if metadata else None,
                paper_venue=metadata.venue if metadata else None,
            ),
        )
        return _parse_relevance(raw, ref_index)

    except LLMClientError as exc:
        logger.warning(
            "LLM relevance assessment failed for ref %d: %s", ref_index, exc
        )
        return PaperRelevanceResult(
            reference_index=ref_index,
            support_level=SupportLevel.WEAK,
            reasoning="LLM analysis could not be completed. Assessment is unavailable.",
            confidence=ConfidenceLevel.LOW,
            evidence=[
                Evidence(
                    source=EvidenceSource.MODEL_INFERENCE,
                    content="LLM call failed; relevance could not be determined.",
                    is_inference=True,
                )
            ],
        )


def _parse_relevance(raw: dict, ref_index: int) -> PaperRelevanceResult:
    """Parse the LLM JSON response into a PaperRelevanceResult."""
    support_level = _safe_enum(SupportLevel, raw.get("support_level"), SupportLevel.WEAK)
    confidence = _safe_enum(ConfidenceLevel, raw.get("confidence"), ConfidenceLevel.LOW)
    reasoning = raw.get("reasoning") or "No reasoning provided."
    evidence = _parse_evidence_list(raw.get("evidence", []))

    return PaperRelevanceResult(
        reference_index=ref_index,
        support_level=support_level,
        reasoning=reasoning,
        confidence=confidence,
        evidence=evidence,
    )


# ── Private — recency (deterministic) ────────────────────────────────────────


def _assess_recency(
    ref: ReferenceEntry,
    metadata: Optional[PaperMetadata],
) -> PaperRecencyResult:
    """
    Classify paper recency deterministically from its publication year.

    Year source priority: metadata.year → extracted from raw_text → None.
    """
    ref_index = ref.index or 0
    year = _resolve_year(ref, metadata)

    if year is None:
        return PaperRecencyResult(
            reference_index=ref_index,
            year=None,
            category=RecencyCategory.UNKNOWN,
            reasoning="Publication year could not be determined from metadata or reference text.",
        )

    age = _CURRENT_YEAR - year
    if age <= _RECENT_YEARS:
        category = RecencyCategory.RECENT
        reasoning = (
            f"Published in {year} ({age} year{'s' if age != 1 else ''} ago), "
            "which is within the recent literature window."
        )
    elif age <= _OLDER_RELEVANT_YEARS:
        category = RecencyCategory.OLDER_RELEVANT
        reasoning = (
            f"Published in {year} ({age} years ago). "
            "The paper may still be relevant depending on the topic; "
            "verify whether more recent work has superseded it."
        )
    else:
        category = RecencyCategory.POTENTIALLY_OUTDATED
        reasoning = (
            f"Published in {year} ({age} years ago). "
            "Older papers may still be foundational; however, the student should "
            "confirm this work has not been superseded by more recent literature."
        )

    return PaperRecencyResult(
        reference_index=ref_index,
        year=year,
        category=category,
        reasoning=reasoning,
    )


def _resolve_year(ref: ReferenceEntry, metadata: Optional[PaperMetadata]) -> Optional[int]:
    """Return the best available publication year."""
    if metadata and metadata.year:
        return metadata.year
    # Fallback: extract a 4-digit year from the raw reference string.
    import re
    m = re.search(r"\b(19|20)\d{2}\b", ref.raw_text)
    if m:
        return int(m.group(0))
    return None


# ── Private — contribution ────────────────────────────────────────────────────


def _assess_contribution(
    project_title: str,
    ref: ReferenceEntry,
    metadata: Optional[PaperMetadata],
    llm_client: LLMClient,
) -> PaperContribution:
    """Call the LLM to identify contribution and limitations."""
    ref_index = ref.index or 0

    try:
        raw = llm_client.chat_json(
            system_prompt=CONTRIBUTION_SYSTEM,
            user_prompt=contribution_user(
                project_title=project_title,
                reference_index=ref_index,
                reference_raw_text=ref.raw_text,
                paper_title=metadata.title if metadata else None,
                paper_abstract=metadata.abstract if metadata else None,
            ),
        )
        return PaperContribution(
            reference_index=ref_index,
            contribution=raw.get("contribution") or None,
            limitation=raw.get("limitation") or None,
            relevance_to_project=raw.get("relevance_to_project") or None,
            is_inferred=bool(raw.get("is_inferred", True)),
        )

    except LLMClientError as exc:
        logger.warning(
            "LLM contribution assessment failed for ref %d: %s", ref_index, exc
        )
        return PaperContribution(
            reference_index=ref_index,
            contribution=None,
            limitation=None,
            relevance_to_project=None,
            is_inferred=True,
        )


# ── Shared parse utilities ────────────────────────────────────────────────────


def _find_reference(
    references: list[ReferenceEntry], index: int
) -> Optional[ReferenceEntry]:
    return next((r for r in references if r.index == index), None)


def _safe_enum(enum_cls, value, default):
    """Return enum member for value, or default if value is invalid."""
    try:
        return enum_cls(value)
    except (ValueError, KeyError):
        return default


def _parse_evidence_list(raw_list: list) -> list[Evidence]:
    """Parse a list of raw evidence dicts into Evidence objects."""
    items: list[Evidence] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        source = _safe_enum(EvidenceSource, item.get("source"), EvidenceSource.MODEL_INFERENCE)
        content = item.get("content") or ""
        if not content:
            continue
        items.append(
            Evidence(
                source=source,
                content=content,
                location=item.get("location") or None,
                is_inference=bool(item.get("is_inference", False)),
            )
        )
    return items
