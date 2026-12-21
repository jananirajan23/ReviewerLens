"""
Gate 2 — Scoring Engine Tests.

Covers:
  - determinism: same inputs → same outputs
  - reproducibility: called twice gives identical result
  - bounds: all scores in [0, 100]
  - configurability: weight validation catches bad config
  - component scores are individually exposed
  - relevance scoring for each support level
  - recency scoring for each recency category
  - topic coverage scoring for each coverage level
  - objective alignment scoring
  - research gap penalty for derived gaps
  - research gap penalty for unsupported claimed gap
  - overall score is weighted composite
  - empty paper list produces valid (zero) scores
"""

import math
import pytest

from app.schemas.literature import (
    ClaimedGapAssessment,
    ConfidenceLevel,
    CoverageLevel,
    DerivedGap,
    Evidence,
    EvidenceSource,
    ObjectiveAlignmentItem,
    ObjectiveAlignmentResult,
    PaperAnalysisResult,
    PaperRecencyResult,
    PaperRelevanceResult,
    RecencyCategory,
    ResearchGapResult,
    SupportLevel,
    TopicAnalysisResult,
    TopicCoverageItem,
)
from app.services.scoring import (
    _COVERAGE_SCORES,
    _RECENCY_SCORES,
    _SUPPORT_SCORES,
    _validate_weights,
    compute_scores,
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _paper(ref_index: int, support: SupportLevel, recency: RecencyCategory,
           year: int = 2023) -> PaperAnalysisResult:
    return PaperAnalysisResult(
        reference_index=ref_index,
        reference_raw_text=f"Ref {ref_index}",
        relevance=PaperRelevanceResult(
            reference_index=ref_index,
            support_level=support,
            reasoning="test",
            confidence=ConfidenceLevel.HIGH,
        ),
        recency=PaperRecencyResult(
            reference_index=ref_index,
            year=year,
            category=recency,
            reasoning="test",
        ),
    )


def _topic(name: str, level: CoverageLevel) -> TopicCoverageItem:
    return TopicCoverageItem(topic=name, coverage_level=level, reasoning="test")


def _alignment(idx: int, text: str, level: SupportLevel) -> ObjectiveAlignmentItem:
    return ObjectiveAlignmentItem(
        objective_index=idx, objective_text=text,
        support_level=level, reasoning="test",
    )


def _gap_result(num_derived: int = 0, claimed_support: SupportLevel = None) -> ResearchGapResult:
    derived = [
        DerivedGap(description=f"Gap {i}", reasoning="test",
                   evidence=[Evidence(source=EvidenceSource.MODEL_INFERENCE,
                                      content="test", is_inference=True)])
        for i in range(num_derived)
    ]
    claimed = None
    if claimed_support is not None:
        claimed = ClaimedGapAssessment(
            claimed_gap_text="The gap is X.",
            support_level=claimed_support,
            reasoning="test",
            confidence=ConfidenceLevel.LOW,
        )
    return ResearchGapResult(derived_gaps=derived, claimed_gap_assessment=claimed)


def _topic_result(*items: tuple) -> TopicAnalysisResult:
    coverage = [_topic(name, level) for name, level in items]
    return TopicAnalysisResult(
        identified_topics=[c.topic for c in coverage],
        coverage=coverage,
        well_covered_topics=[c.topic for c in coverage if c.coverage_level == CoverageLevel.STRONG],
        weakly_covered_topics=[c.topic for c in coverage if c.coverage_level == CoverageLevel.WEAK],
        missing_topics=[c.topic for c in coverage if c.coverage_level == CoverageLevel.MISSING],
    )


def _alignment_result(*items: tuple) -> ObjectiveAlignmentResult:
    alignments = [_alignment(i + 1, text, level) for i, (text, level) in enumerate(items)]
    return ObjectiveAlignmentResult(
        alignments=alignments,
        strongly_supported=[a.objective_index for a in alignments if a.support_level == SupportLevel.STRONG],
        weakly_supported=[a.objective_index for a in alignments if a.support_level in (SupportLevel.WEAK, SupportLevel.NONE)],
    )


# ── Tests ─────────────────────────────────────────────────────────────────────


class TestScoringDeterminism:
    def test_same_inputs_same_output(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("ML", CoverageLevel.STRONG))
        align = _alignment_result(("Obj 1", SupportLevel.STRONG))
        gap = _gap_result(0)

        s1 = compute_scores(papers, topic, align, gap)
        s2 = compute_scores(papers, topic, align, gap)
        assert s1 == s2

    def test_reproducible_across_calls(self):
        papers = [_paper(1, SupportLevel.MODERATE, RecencyCategory.OLDER_RELEVANT)]
        topic = _topic_result(("AI", CoverageLevel.MODERATE))
        align = _alignment_result(("Obj 1", SupportLevel.MODERATE))
        gap = _gap_result(1)

        scores = [compute_scores(papers, topic, align, gap) for _ in range(3)]
        assert scores[0] == scores[1] == scores[2]


class TestScoringBounds:
    def test_all_scores_bounded_0_100(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("ML", CoverageLevel.STRONG))
        align = _alignment_result(("Obj", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        for field in ("relevance", "recency", "topic_coverage",
                      "objective_alignment", "research_gap", "overall"):
            val = getattr(s, field)
            assert 0.0 <= val <= 100.0, f"{field}={val} out of bounds"

    def test_maximum_possible_score(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("ML", CoverageLevel.STRONG))
        align = _alignment_result(("Obj", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        assert s.overall == 100.0

    def test_minimum_possible_score_does_not_go_below_zero(self):
        papers = [_paper(1, SupportLevel.NONE, RecencyCategory.POTENTIALLY_OUTDATED)]
        topic = _topic_result(("ML", CoverageLevel.MISSING))
        align = _alignment_result(("Obj", SupportLevel.NONE))
        # 10 derived gaps would push gap score below 0 — must clamp
        gap = _gap_result(10)
        s = compute_scores(papers, topic, align, gap)
        assert s.research_gap >= 0.0
        assert s.overall >= 0.0

    def test_empty_papers_list(self):
        topic = _topic_result(("ML", CoverageLevel.STRONG))
        align = _alignment_result(("Obj", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores([], topic, align, gap)
        assert 0.0 <= s.overall <= 100.0


class TestComponentScores:
    def test_relevance_strong(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("T", CoverageLevel.STRONG))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        assert s.relevance == 100.0

    def test_relevance_none(self):
        papers = [_paper(1, SupportLevel.NONE, RecencyCategory.RECENT)]
        topic = _topic_result(("T", CoverageLevel.STRONG))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        assert s.relevance == 0.0

    def test_recency_recent_scores_100(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("T", CoverageLevel.STRONG))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        assert s.recency == 100.0

    def test_recency_outdated_scores_30(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.POTENTIALLY_OUTDATED)]
        topic = _topic_result(("T", CoverageLevel.STRONG))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        assert s.recency == 30.0

    def test_topic_missing_scores_0(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("T", CoverageLevel.MISSING))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        assert s.topic_coverage == 0.0

    def test_gap_penalty_per_derived(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("T", CoverageLevel.STRONG))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap_0 = _gap_result(0)
        gap_1 = _gap_result(1)
        gap_2 = _gap_result(2)
        s0 = compute_scores(papers, topic, align, gap_0)
        s1 = compute_scores(papers, topic, align, gap_1)
        s2 = compute_scores(papers, topic, align, gap_2)
        assert s0.research_gap > s1.research_gap > s2.research_gap

    def test_claimed_gap_unsupported_adds_penalty(self):
        papers = [_paper(1, SupportLevel.STRONG, RecencyCategory.RECENT)]
        topic = _topic_result(("T", CoverageLevel.STRONG))
        align = _alignment_result(("O", SupportLevel.STRONG))
        gap_supported = _gap_result(0, SupportLevel.STRONG)
        gap_unsupported = _gap_result(0, SupportLevel.NONE)
        s_sup = compute_scores(papers, topic, align, gap_supported)
        s_unsup = compute_scores(papers, topic, align, gap_unsupported)
        assert s_sup.research_gap >= s_unsup.research_gap


class TestWeightValidation:
    def test_valid_weights_pass(self):
        # Should not raise with default settings (sum = 1.0)
        _validate_weights()

    def test_invalid_weights_raise(self, monkeypatch):
        from app.core import config as cfg
        original = cfg.settings.score_weight_relevance
        monkeypatch.setattr(cfg.settings, "score_weight_relevance", 0.99)
        with pytest.raises(ValueError, match="sum to 1.0"):
            _validate_weights()
        monkeypatch.setattr(cfg.settings, "score_weight_relevance", original)

    def test_overall_is_weighted_composite(self):
        """Verify overall = weighted sum of components."""
        papers = [_paper(1, SupportLevel.MODERATE, RecencyCategory.OLDER_RELEVANT)]
        topic = _topic_result(("T", CoverageLevel.MODERATE))
        align = _alignment_result(("O", SupportLevel.MODERATE))
        gap = _gap_result(0)
        s = compute_scores(papers, topic, align, gap)
        from app.core.config import settings as st
        expected = (
            s.relevance * st.score_weight_relevance
            + s.recency * st.score_weight_recency
            + s.topic_coverage * st.score_weight_topic_coverage
            + s.objective_alignment * st.score_weight_objective_alignment
            + s.research_gap * st.score_weight_research_gap
        )
        assert math.isclose(s.overall, round(expected, 1), abs_tol=0.15)
