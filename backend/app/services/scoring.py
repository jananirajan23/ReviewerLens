"""
Deterministic Scoring Engine — ReviewerLens Gate 2.

Responsibility
──────────────
Convert the structured analysis results into numerical component scores
(0–100) and a weighted overall score.

Critical design requirements (from spec)
─────────────────────────────────────────
* The LLM must NOT directly decide the final score.
* Scoring must be deterministic — same inputs → same outputs every time.
* Weights must be configurable from one central location (settings).
* Component scores must be individually exposed.
* Overall score must have clearly defined bounds (0–100).
* The scoring implementation must be separate from reasoning components.

Scoring methodology (implementation decision — documented)
──────────────────────────────────────────────────────────
The spec did not specify exact scoring formulas, only the requirements
above.  The following methodology was chosen:

  RELEVANCE (0–100)
    Average of per-paper relevance scores.
    support_level → score: strong=100, moderate=67, weak=33, none=0.
    Papers with no relevance result default to 0 (conservative).

  RECENCY (0–100)
    Average of per-paper recency scores.
    recent=100, older_relevant=70, foundational=60,
    potentially_outdated=30, unknown=50 (neutral).
    Rationale: foundational > potentially_outdated because older
    foundational work can still be appropriate.

  TOPIC COVERAGE (0–100)
    Average coverage score across all identified topics.
    strong=100, moderate=67, weak=33, missing=0.
    If no topics were identified: score = 0.

  OBJECTIVE ALIGNMENT (0–100)
    Average alignment score across all objectives.
    strong=100, moderate=67, weak=33, none=0.
    Every objective is weighted equally.

  RESEARCH GAP (0–100)
    Composite of:
      - Derived gaps penalty: each derived gap reduces score by 15 points
        (floor 0).  A project with no gaps scores 100.
      - Claimed-gap bonus/penalty (if present):
          supported → no change
          partially supported (moderate) → −5
          unsupported → −10
    Rationale: gaps are weaknesses; more gaps = lower score.

  OVERALL
    Weighted sum of component scores using weights from settings.
    Weights are validated to sum to 1.0 at call time.

All score values are clamped to [score_min, score_max] from settings.
"""

from __future__ import annotations

import logging
import math

from app.core.config import settings
from app.schemas.literature import (
    ComponentScores,
    CoverageLevel,
    ObjectiveAlignmentResult,
    PaperAnalysisResult,
    RecencyCategory,
    ResearchGapResult,
    SupportLevel,
    TopicAnalysisResult,
)

logger = logging.getLogger(__name__)

# ── Level → raw score mappings ────────────────────────────────────────────────

_SUPPORT_SCORES: dict[SupportLevel, float] = {
    SupportLevel.STRONG:   100.0,
    SupportLevel.MODERATE: 67.0,
    SupportLevel.WEAK:     33.0,
    SupportLevel.NONE:     0.0,
}

_RECENCY_SCORES: dict[RecencyCategory, float] = {
    RecencyCategory.RECENT:               100.0,
    RecencyCategory.OLDER_RELEVANT:       70.0,
    RecencyCategory.FOUNDATIONAL:         60.0,
    RecencyCategory.POTENTIALLY_OUTDATED: 30.0,
    RecencyCategory.UNKNOWN:              50.0,   # neutral — no penalty for missing year
}

_COVERAGE_SCORES: dict[CoverageLevel, float] = {
    CoverageLevel.STRONG:   100.0,
    CoverageLevel.MODERATE: 67.0,
    CoverageLevel.WEAK:     33.0,
    CoverageLevel.MISSING:  0.0,
}

# Penalty per derived research gap (applied before clamping)
_GAP_PENALTY_PER_DERIVED: float = 15.0

# Claimed-gap support penalties
_CLAIMED_GAP_PENALTIES: dict[SupportLevel, float] = {
    SupportLevel.STRONG:   0.0,
    SupportLevel.MODERATE: 5.0,
    SupportLevel.WEAK:     10.0,
    SupportLevel.NONE:     10.0,
}


# ── Public interface ──────────────────────────────────────────────────────────


def compute_scores(
    paper_analyses: list[PaperAnalysisResult],
    topic_result: TopicAnalysisResult,
    alignment_result: ObjectiveAlignmentResult,
    gap_result: ResearchGapResult,
) -> ComponentScores:
    """
    Compute all component scores and the weighted overall score.

    Parameters
    ----------
    paper_analyses      : list[PaperAnalysisResult]
    topic_result        : TopicAnalysisResult
    alignment_result    : ObjectiveAlignmentResult
    gap_result          : ResearchGapResult

    Returns
    -------
    ComponentScores
        All values in [score_min, score_max] (typically 0–100).
    """
    _validate_weights()

    relevance = _score_relevance(paper_analyses)
    recency = _score_recency(paper_analyses)
    topic_coverage = _score_topic_coverage(topic_result)
    objective_alignment = _score_objective_alignment(alignment_result)
    research_gap = _score_research_gap(gap_result)

    overall = _weighted_overall(relevance, recency, topic_coverage,
                                objective_alignment, research_gap)

    logger.info(
        "Scores — relevance=%.1f recency=%.1f topic=%.1f alignment=%.1f "
        "gap=%.1f overall=%.1f",
        relevance, recency, topic_coverage, objective_alignment,
        research_gap, overall,
    )

    return ComponentScores(
        relevance=round(relevance, 1),
        recency=round(recency, 1),
        topic_coverage=round(topic_coverage, 1),
        objective_alignment=round(objective_alignment, 1),
        research_gap=round(research_gap, 1),
        overall=round(overall, 1),
    )


# ── Component scoring functions ───────────────────────────────────────────────


def _score_relevance(paper_analyses: list[PaperAnalysisResult]) -> float:
    """Average support-level score across all analysed papers."""
    scores: list[float] = []
    for pa in paper_analyses:
        if pa.relevance is not None:
            scores.append(_SUPPORT_SCORES.get(pa.relevance.support_level, 0.0))
        else:
            scores.append(0.0)  # no result → conservative zero
    return _clamp(_average(scores, default=0.0))


def _score_recency(paper_analyses: list[PaperAnalysisResult]) -> float:
    """Average recency score across all analysed papers."""
    scores: list[float] = []
    for pa in paper_analyses:
        if pa.recency is not None:
            scores.append(_RECENCY_SCORES.get(pa.recency.category, 50.0))
        else:
            scores.append(50.0)  # unknown → neutral
    return _clamp(_average(scores, default=50.0))


def _score_topic_coverage(topic_result: TopicAnalysisResult) -> float:
    """Average coverage score across all identified project topics."""
    if not topic_result.coverage:
        return _clamp(0.0)
    scores = [_COVERAGE_SCORES.get(c.coverage_level, 0.0) for c in topic_result.coverage]
    return _clamp(_average(scores, default=0.0))


def _score_objective_alignment(alignment_result: ObjectiveAlignmentResult) -> float:
    """Average support-level score across all objectives."""
    if not alignment_result.alignments:
        return _clamp(0.0)
    scores = [
        _SUPPORT_SCORES.get(a.support_level, 0.0)
        for a in alignment_result.alignments
    ]
    return _clamp(_average(scores, default=0.0))


def _score_research_gap(gap_result: ResearchGapResult) -> float:
    """
    Gap score: start at 100, apply penalties for derived gaps and an
    unsupported claimed gap.
    """
    score = 100.0

    # Penalty for each derived gap detected
    num_derived = len(gap_result.derived_gaps)
    score -= num_derived * _GAP_PENALTY_PER_DERIVED

    # Penalty for poorly supported claimed gap
    cga = gap_result.claimed_gap_assessment
    if cga is not None:
        score -= _CLAIMED_GAP_PENALTIES.get(cga.support_level, 0.0)

    return _clamp(score)


def _weighted_overall(
    relevance: float,
    recency: float,
    topic_coverage: float,
    objective_alignment: float,
    research_gap: float,
) -> float:
    """Compute weighted composite score."""
    s = settings
    return _clamp(
        relevance          * s.score_weight_relevance
        + recency          * s.score_weight_recency
        + topic_coverage   * s.score_weight_topic_coverage
        + objective_alignment * s.score_weight_objective_alignment
        + research_gap     * s.score_weight_research_gap
    )


# ── Utilities ─────────────────────────────────────────────────────────────────


def _clamp(value: float) -> float:
    return max(settings.score_min, min(settings.score_max, value))


def _average(scores: list[float], default: float = 0.0) -> float:
    return sum(scores) / len(scores) if scores else default


def _validate_weights() -> None:
    """
    Assert that configured weights sum to 1.0 (within floating-point tolerance).
    Raises ValueError if not — fail fast rather than silently producing wrong scores.
    """
    s = settings
    total = (
        s.score_weight_relevance
        + s.score_weight_recency
        + s.score_weight_topic_coverage
        + s.score_weight_objective_alignment
        + s.score_weight_research_gap
    )
    if not math.isclose(total, 1.0, abs_tol=1e-6):
        raise ValueError(
            f"Scoring weights must sum to 1.0, but current sum is {total:.6f}. "
            "Check SCORE_WEIGHT_* settings in .env."
        )
