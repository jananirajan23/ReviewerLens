"""
Gate 2 — API Endpoint Tests.

All tests use FastAPI's TestClient and mock out the literature agent
pipeline so no LLM or external API calls are made.

Covers:
  INPUT VALIDATION
    - valid full payload → 200
    - missing required field → 422
    - empty objectives list → 422
    - empty references list → 422
    - optional claimed_gap absent → 200
    - optional claimed_gap present → 200

  SUCCESSFUL ANALYSIS
    - response shape matches LiteratureAnalysisResult
    - scores are in 0–100 range
    - project_title echoed in response

  CONTROLLED FAILURES
    - LLM unavailable → 503
    - unexpected error → 500

  GATE 1 COEXISTENCE
    - /api/documents/upload still exists alongside /api/literature/analyze
"""

import io
import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.literature import (
    CitationExtractionResult,
    ComponentScores,
    LiteratureAnalysisResult,
    ObjectiveAlignmentResult,
    ReferenceMappingResult,
    ResearchGapResult,
    TopicAnalysisResult,
)
from app.services.llm_client import LLMClientError

ANALYZE_URL = "/api/literature/analyze"

# ── Minimal valid payload ─────────────────────────────────────────────────────

VALID_PAYLOAD = {
    "project_title": "Smart Alert System",
    "problem_statement": "Manual monitoring is slow and error-prone.",
    "objectives": [
        "Develop a real-time alert mechanism.",
        "Build an anomaly detection model.",
    ],
    "proposed_approach": "Use deep learning on IoT sensor data.",
    "literature_survey": "Deep learning [1] is widely used. Smith (2024) proposed [2].",
    "claimed_research_gap": None,
    "references": [
        {"index": 1, "raw_text": "LeCun (2015). Deep Learning. Nature."},
        {"index": 2, "raw_text": "Smith, J. (2024). Real-time Alerts. ICML."},
    ],
}


def _make_mock_result() -> LiteratureAnalysisResult:
    """Build a minimal but valid LiteratureAnalysisResult for mocking."""
    return LiteratureAnalysisResult(
        project_title="Smart Alert System",
        citation_extraction=CitationExtractionResult(
            citations=[], total_found=0, unique_reference_indices=[]
        ),
        reference_mapping=ReferenceMappingResult(
            mapped=[], uncited_references=[], unmatched_citations=[],
            total_references=2, total_cited=0, total_uncited=0,
            total_unmatched_citations=0,
        ),
        paper_analyses=[],
        topic_analysis=TopicAnalysisResult(
            identified_topics=["Deep Learning"],
            coverage=[],
            well_covered_topics=[], weakly_covered_topics=[], missing_topics=[],
        ),
        objective_alignment=ObjectiveAlignmentResult(
            alignments=[], strongly_supported=[], weakly_supported=[],
        ),
        research_gap=ResearchGapResult(derived_gaps=[]),
        recommendations=[],
        scores=ComponentScores(
            relevance=75.0, recency=80.0, topic_coverage=70.0,
            objective_alignment=65.0, research_gap=85.0, overall=74.5,
        ),
        analysis_warnings=[],
    )


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


# ══════════════════════════════════════════════════════════════════════════════
# Input validation tests
# ══════════════════════════════════════════════════════════════════════════════

class TestInputValidation:
    def test_missing_project_title(self, client):
        payload = {**VALID_PAYLOAD, "project_title": ""}
        with patch("app.api.literature.run_literature_analysis"):
            response = client.post(ANALYZE_URL, json=payload)
        assert response.status_code == 422

    def test_missing_problem_statement(self, client):
        payload = {**VALID_PAYLOAD}
        payload.pop("problem_statement")
        with patch("app.api.literature.run_literature_analysis"):
            response = client.post(ANALYZE_URL, json=payload)
        assert response.status_code == 422

    def test_empty_objectives_rejected(self, client):
        payload = {**VALID_PAYLOAD, "objectives": []}
        with patch("app.api.literature.run_literature_analysis"):
            response = client.post(ANALYZE_URL, json=payload)
        assert response.status_code == 422

    def test_empty_references_rejected(self, client):
        payload = {**VALID_PAYLOAD, "references": []}
        with patch("app.api.literature.run_literature_analysis"):
            response = client.post(ANALYZE_URL, json=payload)
        assert response.status_code == 422

    def test_optional_claimed_gap_absent(self, client):
        payload = {**VALID_PAYLOAD, "claimed_research_gap": None}
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=payload)
        assert response.status_code == 200

    def test_optional_claimed_gap_present(self, client):
        payload = {**VALID_PAYLOAD,
                   "claimed_research_gap": "There is a gap in real-time alert research."}
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=payload)
        assert response.status_code == 200


# ══════════════════════════════════════════════════════════════════════════════
# Successful analysis tests
# ══════════════════════════════════════════════════════════════════════════════

class TestSuccessfulAnalysis:
    def test_returns_200(self, client):
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        assert response.status_code == 200

    def test_response_has_expected_top_level_fields(self, client):
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        body = response.json()
        required_keys = [
            "project_title", "citation_extraction", "reference_mapping",
            "paper_analyses", "topic_analysis", "objective_alignment",
            "research_gap", "recommendations", "scores", "analysis_warnings",
        ]
        for key in required_keys:
            assert key in body, f"Missing key: {key}"

    def test_project_title_echoed(self, client):
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        assert response.json()["project_title"] == "Smart Alert System"

    def test_scores_in_valid_range(self, client):
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        scores = response.json()["scores"]
        for dim in ("relevance", "recency", "topic_coverage",
                    "objective_alignment", "research_gap", "overall"):
            assert 0.0 <= scores[dim] <= 100.0, f"{dim} out of range"

    def test_scores_object_has_all_dimensions(self, client):
        with patch("app.api.literature.run_literature_analysis",
                   return_value=_make_mock_result()):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        scores = response.json()["scores"]
        for dim in ("relevance", "recency", "topic_coverage",
                    "objective_alignment", "research_gap", "overall"):
            assert dim in scores


# ══════════════════════════════════════════════════════════════════════════════
# Controlled failure tests
# ══════════════════════════════════════════════════════════════════════════════

class TestControlledFailures:
    def test_llm_unavailable_returns_503(self, client):
        with patch(
            "app.api.literature.run_literature_analysis",
            side_effect=LLMClientError("API key invalid"),
        ):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        assert response.status_code == 503
        assert response.json()["detail"]["error_code"] == "LLM_UNAVAILABLE"

    def test_unexpected_error_returns_500(self, client):
        with patch(
            "app.api.literature.run_literature_analysis",
            side_effect=RuntimeError("Something unexpected"),
        ):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        assert response.status_code == 500
        assert response.json()["detail"]["error_code"] == "INTERNAL_ERROR"

    def test_error_response_never_exposes_traceback(self, client):
        with patch(
            "app.api.literature.run_literature_analysis",
            side_effect=RuntimeError("Secret internal detail"),
        ):
            response = client.post(ANALYZE_URL, json=VALID_PAYLOAD)
        body = str(response.json())
        assert "Secret internal detail" not in body
        assert "Traceback" not in body


# ══════════════════════════════════════════════════════════════════════════════
# Gate 1 coexistence test
# ══════════════════════════════════════════════════════════════════════════════

class TestGate1Coexistence:
    def test_document_upload_endpoint_still_exists(self, client):
        """Gate 1 endpoint must not be broken by Gate 2 additions."""
        response = client.post(
            "/api/documents/upload",
            files={"file": ("empty.pdf", io.BytesIO(b""), "application/pdf")},
        )
        # Should return 400 (empty PDF), not 404 (missing route)
        assert response.status_code == 400

    def test_health_endpoint_still_works(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_both_routes_registered(self, client):
        routes = [r.path for r in app.routes]
        assert "/api/documents/upload" in routes
        assert "/api/literature/analyze" in routes
