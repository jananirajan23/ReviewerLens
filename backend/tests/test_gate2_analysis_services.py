"""
Gate 2 — Analysis Services Tests (mocked LLM).

Tests paper_analysis, topic_analysis, objective_alignment, research_gap,
and recommendations services with mocked LLM responses.

No live LLM or network calls are made.  The LLMClient is replaced with a
MockLLMClient that returns pre-built JSON for each service's expected format.

Covers:
  RELEVANCE
    - highly relevant paper
    - moderately relevant paper
    - unrelated paper
    - LLM failure → fallback LOW confidence result

  RECENCY (deterministic — no mock needed)
    - recent paper (year within 5 years)
    - older foundational / relevant
    - potentially outdated
    - unknown year

  TOPIC COVERAGE
    - strong coverage
    - partial coverage
    - weak coverage
    - missing topic
    - LLM failure → fallback

  OBJECTIVE ALIGNMENT
    - strong support
    - moderate support
    - weak support
    - missing objective filled with placeholder
    - LLM failure → fallback

  RESEARCH GAP
    - supported claimed gap
    - partially supported gap
    - unsupported claimed gap
    - derived gap
    - LLM failure → fallback

  EVIDENCE
    - evidence attached to finding
    - inference correctly labelled
    - unavailable evidence handled

  RECOMMENDATIONS
    - recommendations generated from weaknesses
    - LLM failure → empty list returned
"""

import datetime
import pytest

from app.schemas.literature import (
    ConfidenceLevel,
    CoverageLevel,
    LiteratureAnalysisInput,
    MetadataRetrievalResult,
    ObjectiveAlignmentItem,
    ObjectiveAlignmentResult,
    PaperAnalysisResult,
    PaperMetadata,
    PaperRecencyResult,
    RecencyCategory,
    ReferenceEntry,
    ResearchGapResult,
    SupportLevel,
    TopicAnalysisResult,
    TopicCoverageItem,
)
from app.services.llm_client import LLMClient, LLMClientError
from app.services.paper_analysis import analyse_papers, _assess_recency
from app.services.topic_analysis import analyse_topics
from app.services.objective_alignment import analyse_objective_alignment
from app.services.research_gap import analyse_research_gaps
from app.services.recommendations import generate_recommendations


# ── Shared fixtures ───────────────────────────────────────────────────────────

CURRENT_YEAR = datetime.datetime.now().year


def _make_input(objectives=None, claimed_gap=None) -> LiteratureAnalysisInput:
    return LiteratureAnalysisInput(
        project_title="Smart Monitoring System",
        problem_statement="Manual monitoring is error-prone and slow.",
        objectives=objectives or [
            "Develop a real-time alert mechanism.",
            "Build a classification model for anomaly detection.",
        ],
        proposed_approach="Use deep learning with IoT sensor data.",
        literature_survey="Deep learning [1] has been applied to monitoring. Smith (2024) proposed alerts [2].",
        claimed_research_gap=claimed_gap,
        references=[
            ReferenceEntry(index=1, raw_text="LeCun (2015). Deep Learning. Nature."),
            ReferenceEntry(index=2, raw_text="Smith, J. (2024). Real-time Alerts. ICML."),
        ],
    )


def _meta_result(ref_index: int, year: int = 2023) -> MetadataRetrievalResult:
    return MetadataRetrievalResult(
        reference_index=ref_index,
        reference_raw_text=f"Ref {ref_index}",
        metadata=PaperMetadata(
            title=f"Paper {ref_index}",
            authors=["Test Author"],
            year=year,
            abstract=f"Abstract for paper {ref_index}.",
            retrieval_source="mock",
            retrieval_success=True,
        ),
    )


class MockLLMClient(LLMClient):
    """LLMClient that returns a pre-configured response without calling any API."""

    def __init__(self, response: dict):
        # Do NOT call super().__init__() — we don't want to build a real OpenAI client.
        self._response = response

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict:
        return self._response


class FailingLLMClient(LLMClient):
    """LLMClient that always raises LLMClientError."""

    def __init__(self):
        pass  # skip super().__init__()

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict:
        raise LLMClientError("Simulated LLM failure")


# ══════════════════════════════════════════════════════════════════════════════
# Relevance tests
# ══════════════════════════════════════════════════════════════════════════════

class TestRelevanceAnalysis:
    def _run(self, support_level: str, confidence: str = "high") -> list[PaperAnalysisResult]:
        llm = MockLLMClient({
            "support_level": support_level,
            "reasoning": f"Test reasoning for {support_level}.",
            "confidence": confidence,
            "evidence": [
                {"source": "paper_abstract", "content": "Relevant content.", "is_inference": False}
            ],
        })
        return analyse_papers(_make_input(), [_meta_result(1), _meta_result(2)], llm)

    def test_highly_relevant_paper(self):
        results = self._run("strong")
        assert any(r.relevance.support_level == SupportLevel.STRONG for r in results)

    def test_moderately_relevant_paper(self):
        results = self._run("moderate")
        assert any(r.relevance.support_level == SupportLevel.MODERATE for r in results)

    def test_unrelated_paper(self):
        results = self._run("none")
        assert any(r.relevance.support_level == SupportLevel.NONE for r in results)

    def test_llm_failure_produces_low_confidence_fallback(self):
        results = analyse_papers(_make_input(), [_meta_result(1)], FailingLLMClient())
        assert results[0].relevance is not None
        assert results[0].relevance.confidence == ConfidenceLevel.LOW

    def test_evidence_attached(self):
        results = self._run("strong")
        assert len(results[0].relevance.evidence) > 0

    def test_inference_labelled_correctly(self):
        llm = MockLLMClient({
            "support_level": "moderate",
            "reasoning": "Inferred from context.",
            "confidence": "low",
            "evidence": [
                {"source": "model_inference", "content": "Inferred.", "is_inference": True}
            ],
        })
        results = analyse_papers(_make_input(), [_meta_result(1)], llm)
        inferred = [e for e in results[0].relevance.evidence if e.is_inference]
        assert len(inferred) > 0


# ══════════════════════════════════════════════════════════════════════════════
# Recency tests (deterministic)
# ══════════════════════════════════════════════════════════════════════════════

class TestRecencyAnalysis:
    def _recency(self, year: int) -> PaperRecencyResult:
        ref = ReferenceEntry(index=1, raw_text=f"Author ({year}). Paper.")
        meta = PaperMetadata(year=year, retrieval_source="mock", retrieval_success=True)
        return _assess_recency(ref, meta)

    def test_recent_paper(self):
        result = self._recency(CURRENT_YEAR - 2)
        assert result.category == RecencyCategory.RECENT

    def test_older_relevant_paper(self):
        result = self._recency(CURRENT_YEAR - 10)
        assert result.category == RecencyCategory.OLDER_RELEVANT

    def test_potentially_outdated_paper(self):
        result = self._recency(CURRENT_YEAR - 20)
        assert result.category == RecencyCategory.POTENTIALLY_OUTDATED

    def test_unknown_year_when_metadata_none(self):
        ref = ReferenceEntry(index=1, raw_text="Author. Paper with no year.")
        result = _assess_recency(ref, None)
        assert result.category == RecencyCategory.UNKNOWN

    def test_year_extracted_from_raw_text_fallback(self):
        """Year in raw_text should be used when metadata.year is None."""
        ref = ReferenceEntry(index=1, raw_text=f"Smith ({CURRENT_YEAR - 3}). Paper.")
        meta = PaperMetadata(retrieval_source="mock", retrieval_success=True, year=None)
        result = _assess_recency(ref, meta)
        assert result.category == RecencyCategory.RECENT

    def test_recency_reasoning_is_populated(self):
        result = self._recency(CURRENT_YEAR - 1)
        assert result.reasoning != ""


# ══════════════════════════════════════════════════════════════════════════════
# Topic coverage tests
# ══════════════════════════════════════════════════════════════════════════════

class TestTopicCoverageAnalysis:
    def _run(self, coverage_items: list[dict]) -> TopicAnalysisResult:
        llm = MockLLMClient({
            "identified_topics": [c["topic"] for c in coverage_items],
            "coverage": coverage_items,
        })
        paper = PaperAnalysisResult(reference_index=1, reference_raw_text="Ref 1")
        return analyse_topics(_make_input(), [paper], llm)

    def test_strong_coverage(self):
        result = self._run([{
            "topic": "Deep Learning", "coverage_level": "strong",
            "supporting_references": [1], "reasoning": "Well covered.", "evidence": []
        }])
        assert any(c.coverage_level == CoverageLevel.STRONG for c in result.coverage)

    def test_partial_coverage(self):
        result = self._run([{
            "topic": "IoT Sensors", "coverage_level": "moderate",
            "supporting_references": [1], "reasoning": "Partially covered.", "evidence": []
        }])
        assert any(c.coverage_level == CoverageLevel.MODERATE for c in result.coverage)

    def test_weak_coverage(self):
        result = self._run([{
            "topic": "Alert Systems", "coverage_level": "weak",
            "supporting_references": [], "reasoning": "Barely covered.", "evidence": []
        }])
        assert "Alert Systems" in result.weakly_covered_topics

    def test_missing_topic(self):
        result = self._run([{
            "topic": "Edge Computing", "coverage_level": "missing",
            "supporting_references": [], "reasoning": "Not covered.", "evidence": []
        }])
        assert "Edge Computing" in result.missing_topics

    def test_llm_failure_returns_fallback(self):
        paper = PaperAnalysisResult(reference_index=1, reference_raw_text="Ref 1")
        result = analyse_topics(_make_input(), [paper], FailingLLMClient())
        assert result is not None
        assert len(result.coverage) > 0


# ══════════════════════════════════════════════════════════════════════════════
# Objective alignment tests
# ══════════════════════════════════════════════════════════════════════════════

class TestObjectiveAlignmentAnalysis:
    def _run(self, alignments: list[dict]) -> object:
        llm = MockLLMClient({"alignments": alignments})
        paper = PaperAnalysisResult(reference_index=1, reference_raw_text="Ref 1")
        return analyse_objective_alignment(_make_input(), [paper], llm)

    def test_strong_alignment(self):
        result = self._run([{
            "objective_index": 1, "objective_text": "Develop a real-time alert mechanism.",
            "support_level": "strong", "supporting_references": [2],
            "reasoning": "Strongly supported.", "evidence": []
        }, {
            "objective_index": 2, "objective_text": "Build a classification model.",
            "support_level": "strong", "supporting_references": [1],
            "reasoning": "Strongly supported.", "evidence": []
        }])
        assert 1 in result.strongly_supported

    def test_weak_alignment(self):
        result = self._run([{
            "objective_index": 1, "objective_text": "Develop a real-time alert mechanism.",
            "support_level": "weak", "supporting_references": [],
            "reasoning": "Weakly supported.", "evidence": []
        }, {
            "objective_index": 2, "objective_text": "Build classification model.",
            "support_level": "weak", "supporting_references": [],
            "reasoning": "Weak.", "evidence": []
        }])
        assert 1 in result.weakly_supported

    def test_missing_objective_filled_with_placeholder(self):
        """LLM returns only obj 1 — obj 2 must be filled."""
        result = self._run([{
            "objective_index": 1, "objective_text": "Obj 1",
            "support_level": "moderate", "supporting_references": [1],
            "reasoning": "ok", "evidence": []
        }])
        indices = [a.objective_index for a in result.alignments]
        assert 1 in indices
        assert 2 in indices  # filled by service

    def test_all_objectives_present_in_output(self):
        result = self._run([])  # LLM returns nothing
        assert len(result.alignments) == 2  # both objectives filled

    def test_llm_failure_produces_fallback_for_all_objectives(self):
        paper = PaperAnalysisResult(reference_index=1, reference_raw_text="Ref 1")
        result = analyse_objective_alignment(_make_input(), [paper], FailingLLMClient())
        assert len(result.alignments) == 2
        assert all(a.support_level == SupportLevel.WEAK for a in result.alignments)


# ══════════════════════════════════════════════════════════════════════════════
# Research gap tests
# ══════════════════════════════════════════════════════════════════════════════

class TestResearchGapAnalysis:
    def _make_topic_result(self) -> TopicAnalysisResult:
        return TopicAnalysisResult(
            identified_topics=["DL", "Alerts"],
            coverage=[
                TopicCoverageItem(topic="DL", coverage_level=CoverageLevel.STRONG, reasoning="ok"),
                TopicCoverageItem(topic="Alerts", coverage_level=CoverageLevel.WEAK, reasoning="ok"),
            ],
            well_covered_topics=["DL"],
            weakly_covered_topics=["Alerts"],
            missing_topics=[],
        )

    def _make_align_result(self, support: SupportLevel) -> ObjectiveAlignmentResult:
        a = ObjectiveAlignmentItem(
            objective_index=1, objective_text="Obj",
            support_level=support, reasoning="test",
        )
        return ObjectiveAlignmentResult(
            alignments=[a],
            strongly_supported=[1] if support == SupportLevel.STRONG else [],
            weakly_supported=[1] if support != SupportLevel.STRONG else [],
        )

    def _run(self, claimed_gap_response: dict | None,
             derived_gaps: list[dict]) -> ResearchGapResult:
        llm = MockLLMClient({
            "claimed_gap_assessment": claimed_gap_response,
            "derived_gaps": derived_gaps,
        })
        inp = _make_input(claimed_gap="The gap is X." if claimed_gap_response else None)
        return analyse_research_gaps(
            inp,
            self._make_topic_result(),
            self._make_align_result(SupportLevel.WEAK),
            llm,
        )

    def test_supported_claimed_gap(self):
        result = self._run(
            claimed_gap_response={
                "claimed_gap_text": "The gap is X.",
                "support_level": "strong", "reasoning": "Yes supported.",
                "confidence": "high", "evidence": []
            },
            derived_gaps=[],
        )
        assert result.claimed_gap_assessment is not None
        assert result.claimed_gap_assessment.support_level == SupportLevel.STRONG

    def test_partially_supported_gap(self):
        result = self._run(
            claimed_gap_response={
                "claimed_gap_text": "The gap is X.",
                "support_level": "moderate", "reasoning": "Partially.",
                "confidence": "medium", "evidence": []
            },
            derived_gaps=[],
        )
        assert result.claimed_gap_assessment.support_level == SupportLevel.MODERATE

    def test_unsupported_claimed_gap(self):
        result = self._run(
            claimed_gap_response={
                "claimed_gap_text": "The gap is X.",
                "support_level": "none", "reasoning": "Not supported.",
                "confidence": "high", "evidence": []
            },
            derived_gaps=[],
        )
        assert result.claimed_gap_assessment.support_level == SupportLevel.NONE

    def test_derived_gap_produced(self):
        result = self._run(
            claimed_gap_response=None,
            derived_gaps=[{
                "description": "Alert literature is sparse.",
                "reasoning": "Only 1 paper covers alerts.",
                "related_objectives": [1],
                "related_topics": ["Alerts"],
                "evidence": [{"source": "model_inference", "content": "Inferred.", "is_inference": True}],
            }],
        )
        assert len(result.derived_gaps) == 1
        assert "sparse" in result.derived_gaps[0].description

    def test_no_claimed_gap_when_not_provided(self):
        llm = MockLLMClient({"claimed_gap_assessment": None, "derived_gaps": []})
        inp = _make_input()  # no claimed_research_gap
        result = analyse_research_gaps(
            inp, self._make_topic_result(),
            self._make_align_result(SupportLevel.STRONG), llm
        )
        assert result.claimed_gap_assessment is None

    def test_llm_failure_returns_fallback(self):
        inp = _make_input(claimed_gap="Some gap.")
        result = analyse_research_gaps(
            inp, self._make_topic_result(),
            self._make_align_result(SupportLevel.WEAK), FailingLLMClient()
        )
        assert result is not None
        assert result.claimed_gap_assessment is not None
        assert result.claimed_gap_assessment.support_level == SupportLevel.WEAK


# ══════════════════════════════════════════════════════════════════════════════
# Recommendations tests
# ══════════════════════════════════════════════════════════════════════════════

class TestRecommendations:
    def _make_mapping_result(self):
        from app.schemas.literature import ReferenceMappingResult
        return ReferenceMappingResult(
            mapped=[], uncited_references=[], unmatched_citations=[],
            total_references=2, total_cited=2, total_uncited=0,
            total_unmatched_citations=0,
        )

    def _make_topic(self) -> TopicAnalysisResult:
        return TopicAnalysisResult(
            identified_topics=["Alerts"],
            coverage=[TopicCoverageItem(topic="Alerts", coverage_level=CoverageLevel.WEAK,
                                        reasoning="ok")],
            well_covered_topics=[],
            weakly_covered_topics=["Alerts"],
            missing_topics=[],
        )

    def _make_align(self) -> ObjectiveAlignmentResult:
        a = ObjectiveAlignmentItem(
            objective_index=1, objective_text="Develop alerts.",
            support_level=SupportLevel.WEAK, reasoning="weak",
        )
        return ObjectiveAlignmentResult(
            alignments=[a], strongly_supported=[], weakly_supported=[1]
        )

    def _make_gap(self) -> ResearchGapResult:
        from app.schemas.literature import DerivedGap, Evidence, EvidenceSource
        return ResearchGapResult(
            derived_gaps=[DerivedGap(
                description="Alert literature is sparse.",
                reasoning="Limited coverage.",
                evidence=[Evidence(source=EvidenceSource.MODEL_INFERENCE,
                                   content="Inferred.", is_inference=True)],
            )],
        )

    def test_recommendations_generated(self):
        llm = MockLLMClient({
            "recommendations": [{
                "issue_summary": "Weak alert coverage.",
                "why_it_matters": "Objective 1 requires alert mechanism.",
                "suggested_action": "Add papers on real-time alerting.",
                "related_objective_indices": [1],
                "related_topics": ["Alerts"],
                "priority": "high",
            }]
        })
        recs = generate_recommendations(
            _make_input(), self._make_topic(), self._make_align(),
            self._make_gap(), self._make_mapping_result(), llm,
        )
        assert len(recs) >= 1
        assert recs[0].priority == "high"
        assert "Alerts" in recs[0].related_topics

    def test_llm_failure_returns_empty_list(self):
        recs = generate_recommendations(
            _make_input(), self._make_topic(), self._make_align(),
            self._make_gap(), self._make_mapping_result(), FailingLLMClient(),
        )
        assert recs == []

    def test_malformed_recommendation_skipped(self):
        """Recommendations missing required fields should be skipped."""
        llm = MockLLMClient({
            "recommendations": [
                {"issue_summary": "", "why_it_matters": "", "suggested_action": ""},  # empty
                {"issue_summary": "Real issue.", "why_it_matters": "Matters.",
                 "suggested_action": "Add papers.", "related_objective_indices": [],
                 "related_topics": [], "priority": "low"},
            ]
        })
        recs = generate_recommendations(
            _make_input(), self._make_topic(), self._make_align(),
            self._make_gap(), self._make_mapping_result(), llm,
        )
        assert len(recs) == 1  # only the valid one
