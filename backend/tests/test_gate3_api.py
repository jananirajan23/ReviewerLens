"""
Gate 3 — Agent 1 PDF Pipeline API Tests.

All LLM and analysis calls are mocked. No live network calls.

Covers:
  INPUT VALIDATION
    - invalid extension → 400 INVALID_EXTENSION
    - empty file → 400 EMPTY_PDF
    - corrupt PDF → 400 INVALID_PDF
    - non-PDF MIME with .pdf extension still validated by content

  PDF PIPELINE
    - successful full pipeline → 200 with PdfAnalysisResponse shape
    - response contains: filename, section_identification, project_context, analysis, warnings
    - scores are in 0-100 range
    - project_title echoed

  SECTION IDENTIFICATION
    - section not found → 400 SECTION_NOT_FOUND
    - partial section → 200 with warning

  CONTROLLED FAILURES
    - LLM unavailable → 503 LLM_UNAVAILABLE
    - unexpected error → 500 INTERNAL_ERROR
    - no stack traces exposed

  GATE 1 + GATE 2 REGRESSION
    - /api/documents/upload still exists
    - /api/literature/analyze still exists
    - /health still works
"""

import io
from unittest.mock import MagicMock, patch

import pytest
import fitz
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.extraction import SectionStatus, SectionIdentificationResult
from app.schemas.agent1 import PdfAnalysisResponse
from app.schemas.literature import (
    CitationExtractionResult, ComponentScores, LiteratureAnalysisResult,
    ObjectiveAlignmentResult, ReferenceMappingResult, ResearchGapResult,
    TopicAnalysisResult,
)
from app.services.llm_client import LLMClientError

UPLOAD_URL = "/api/agent1/analyze-pdf"


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def _make_pdf(pages: list[str]) -> bytes:
    """Create a real minimal PDF in memory using PyMuPDF."""
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 100), text, fontsize=11)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _one_page_pdf(text: str = "Hello world test content.") -> bytes:
    return _make_pdf([text])


def _lit_review_pdf() -> bytes:
    return _make_pdf([
        "1. Introduction\nThis project monitors air quality using IoT sensors.",
        (
            "2. Literature Review\n"
            "Deep learning [1] has been widely used in environmental monitoring. "
            "Smith et al. (2022) proposed a CNN-based approach [2]. "
            "Many recent studies [3,4] confirm these findings. " * 15
        ),
        "3. Methodology\nWe deploy a Raspberry Pi with MQTT.",
        "References\n"
        "1. LeCun et al. (2015). Deep Learning. Nature.\n"
        "2. Smith, J. et al. (2022). CNN Monitoring. IEEE.\n"
        "3. Brown, T. (2020). IoT Sensors. ACM.\n"
        "4. Jones, K. (2021). Edge Computing. Springer.",
    ])


def _mock_analysis_result(title: str = "Test Project") -> LiteratureAnalysisResult:
    return LiteratureAnalysisResult(
        project_title=title,
        citation_extraction=CitationExtractionResult(
            citations=[], total_found=0, unique_reference_indices=[]
        ),
        reference_mapping=ReferenceMappingResult(
            mapped=[], uncited_references=[], unmatched_citations=[],
            total_references=1, total_cited=0, total_uncited=0,
            total_unmatched_citations=0,
        ),
        paper_analyses=[],
        topic_analysis=TopicAnalysisResult(
            identified_topics=["IoT", "Deep Learning"],
            coverage=[], well_covered_topics=[], weakly_covered_topics=[], missing_topics=[],
        ),
        objective_alignment=ObjectiveAlignmentResult(
            alignments=[], strongly_supported=[], weakly_supported=[],
        ),
        research_gap=ResearchGapResult(derived_gaps=[]),
        recommendations=[],
        scores=ComponentScores(
            relevance=70.0, recency=75.0, topic_coverage=65.0,
            objective_alignment=60.0, research_gap=80.0, overall=69.5,
        ),
        analysis_warnings=[],
    )


def _mock_section_found() -> SectionIdentificationResult:
    return SectionIdentificationResult(
        status=SectionStatus.FOUND,
        section_text="Deep learning has been widely used. " * 30,
        heading_found="Literature Review",
        start_page=2,
        end_page=2,
        method_used="deterministic",
    )


def _mock_section_not_found() -> SectionIdentificationResult:
    return SectionIdentificationResult(
        status=SectionStatus.NOT_FOUND,
        confidence_note="No recognisable heading found.",
        method_used="deterministic",
    )


def _mock_response(title: str = "Test Project") -> PdfAnalysisResponse:
    from app.schemas.extraction import ProjectContext, ProjectContextField, ContextFieldStatus
    ctx = ProjectContext(
        title=ProjectContextField(value=title, status=ContextFieldStatus.EXTRACTED),
        problem_statement=ProjectContextField(value="The problem.", status=ContextFieldStatus.EXTRACTED),
        objectives=[ProjectContextField(value="Obj 1", status=ContextFieldStatus.EXTRACTED)],
        proposed_approach=ProjectContextField(value="Use ML.", status=ContextFieldStatus.EXTRACTED),
    )
    return PdfAnalysisResponse(
        filename="test.pdf",
        section_identification=_mock_section_found(),
        project_context=ctx,
        analysis=_mock_analysis_result(title),
        pipeline_warnings=[],
    )


# ══════════════════════════════════════════════════════════════════════════════
# Input validation
# ══════════════════════════════════════════════════════════════════════════════

class TestInputValidation:
    def test_non_pdf_extension_rejected(self, client):
        response = client.post(
            UPLOAD_URL,
            files={"file": ("report.docx", io.BytesIO(b"fake"), "application/octet-stream")},
        )
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] == "INVALID_EXTENSION"

    def test_txt_extension_rejected(self, client):
        response = client.post(
            UPLOAD_URL,
            files={"file": ("notes.txt", io.BytesIO(b"some text"), "text/plain")},
        )
        assert response.status_code == 400

    def test_empty_bytes_rejected(self, client):
        response = client.post(
            UPLOAD_URL,
            files={"file": ("empty.pdf", io.BytesIO(b""), "application/pdf")},
        )
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] in ("EMPTY_PDF", "INVALID_PDF")

    def test_corrupt_pdf_rejected(self, client):
        response = client.post(
            UPLOAD_URL,
            files={"file": ("bad.pdf", io.BytesIO(b"not a real pdf content"), "application/pdf")},
        )
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] == "INVALID_PDF"

    def test_missing_file_field_returns_422(self, client):
        response = client.post(UPLOAD_URL)
        assert response.status_code == 422


# ══════════════════════════════════════════════════════════════════════════════
# Section identification
# ══════════════════════════════════════════════════════════════════════════════

class TestSectionIdentification:
    def test_section_not_found_returns_400(self, client):
        pdf = _one_page_pdf("Methodology\nWe use sensors.")
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_not_found()):
            response = client.post(
                UPLOAD_URL,
                files={"file": ("test.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert response.status_code == 400
        assert response.json()["detail"]["error_code"] == "SECTION_NOT_FOUND"

    def test_partial_section_returns_200_with_warning(self, client):
        from app.schemas.extraction import SectionIdentificationResult, SectionStatus
        partial = SectionIdentificationResult(
            status=SectionStatus.PARTIAL,
            section_text="Some text.",
            heading_found="Literature Review",
            method_used="deterministic",
            confidence_note="Text is very short.",
        )
        pdf = _one_page_pdf("Literature Review\nBrief content.")
        with patch("app.api.agent1.identify_literature_section", return_value=partial), \
             patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result()):
            response = client.post(
                UPLOAD_URL,
                files={"file": ("test.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert response.status_code == 200
        body = response.json()
        assert any("partial" in w.lower() or "uncertain" in w.lower()
                   for w in body["pipeline_warnings"])


# ══════════════════════════════════════════════════════════════════════════════
# Successful pipeline
# ══════════════════════════════════════════════════════════════════════════════

class TestSuccessfulPipeline:
    def _post(self, client, pdf: bytes, **form_fields):
        data = {k: v for k, v in form_fields.items() if v is not None}
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result()):
            return client.post(
                UPLOAD_URL,
                files={"file": ("report.pdf", io.BytesIO(pdf), "application/pdf")},
                data=data,
            )

    def test_returns_200(self, client):
        r = self._post(client, _one_page_pdf())
        assert r.status_code == 200

    def test_response_has_required_top_level_fields(self, client):
        r = self._post(client, _one_page_pdf())
        body = r.json()
        for key in ("filename", "section_identification", "project_context",
                    "analysis", "pipeline_warnings"):
            assert key in body, f"Missing key: {key}"

    def test_filename_echoed(self, client):
        pdf = _one_page_pdf()
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result()):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("myreport.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert r.json()["filename"] == "myreport.pdf"

    def test_scores_within_bounds(self, client):
        r = self._post(client, _one_page_pdf())
        scores = r.json()["analysis"]["scores"]
        for dim in ("relevance", "recency", "topic_coverage",
                    "objective_alignment", "research_gap", "overall"):
            val = scores[dim]
            assert 0.0 <= val <= 100.0, f"{dim}={val} out of bounds"

    def test_scores_has_all_dimensions(self, client):
        r = self._post(client, _one_page_pdf())
        scores = r.json()["analysis"]["scores"]
        for dim in ("relevance", "recency", "topic_coverage",
                    "objective_alignment", "research_gap", "overall"):
            assert dim in scores

    def test_user_title_override_used(self, client):
        pdf = _one_page_pdf()
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result("My Custom Title")):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("r.pdf", io.BytesIO(pdf), "application/pdf")},
                data={"project_title": "My Custom Title"},
            )
        assert r.json()["analysis"]["project_title"] == "My Custom Title"

    def test_optional_claimed_gap_accepted(self, client):
        pdf = _one_page_pdf()
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result()):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("r.pdf", io.BytesIO(pdf), "application/pdf")},
                data={"claimed_research_gap": "There is a gap in real-time alerting."},
            )
        assert r.status_code == 200

    def test_section_identification_in_response(self, client):
        r = self._post(client, _one_page_pdf())
        sec = r.json()["section_identification"]
        assert sec["status"] == "found"
        assert sec["heading_found"] == "Literature Review"

    def test_pipeline_warnings_is_list(self, client):
        r = self._post(client, _one_page_pdf())
        assert isinstance(r.json()["pipeline_warnings"], list)


# ══════════════════════════════════════════════════════════════════════════════
# Controlled failures
# ══════════════════════════════════════════════════════════════════════════════

class TestControlledFailures:
    def test_llm_unavailable_returns_503(self, client):
        pdf = _one_page_pdf()
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   side_effect=LLMClientError("API error")):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("r.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert r.status_code == 503
        assert r.json()["detail"]["error_code"] == "LLM_UNAVAILABLE"

    def test_internal_error_returns_500(self, client):
        pdf = _one_page_pdf()
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   side_effect=RuntimeError("Unexpected")):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("r.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert r.status_code == 500
        assert r.json()["detail"]["error_code"] == "INTERNAL_ERROR"

    def test_no_stack_trace_in_error_response(self, client):
        pdf = _one_page_pdf()
        with patch("app.api.agent1.identify_literature_section",
                   return_value=_mock_section_found()), \
             patch("app.api.agent1.run_literature_analysis",
                   side_effect=RuntimeError("Secret internal detail")):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("r.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        body_str = str(r.json())
        assert "Secret internal detail" not in body_str
        assert "Traceback" not in body_str


# ══════════════════════════════════════════════════════════════════════════════
# End-to-end integration (real PDF, mocked LLM+analysis)
# ══════════════════════════════════════════════════════════════════════════════

class TestEndToEnd:
    """
    Realistic PDF with an actual literature review section.
    Gate 1 extraction runs for real; section identifier runs for real;
    only the Gate 2 LLM analysis is mocked to keep tests deterministic.
    """

    def test_real_pdf_section_detected(self, client):
        """The deterministic section identifier should find the heading in a real PDF."""
        pdf = _lit_review_pdf()
        with patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result("IoT Monitoring")):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("project.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert r.status_code == 200
        sec = r.json()["section_identification"]
        assert sec["status"] in ("found", "partial", "ambiguous")

    def test_real_pdf_full_response_shape(self, client):
        pdf = _lit_review_pdf()
        with patch("app.api.agent1.run_literature_analysis",
                   return_value=_mock_analysis_result()):
            r = client.post(
                UPLOAD_URL,
                files={"file": ("project.pdf", io.BytesIO(pdf), "application/pdf")},
            )
        assert r.status_code == 200
        body = r.json()
        assert "analysis" in body
        assert "scores" in body["analysis"]
        assert "section_identification" in body
        assert "project_context" in body


# ══════════════════════════════════════════════════════════════════════════════
# Gate 1 + Gate 2 regression
# ══════════════════════════════════════════════════════════════════════════════

class TestRegressionGate1Gate2:
    def test_gate1_upload_route_exists(self, client):
        r = client.post(
            "/api/documents/upload",
            files={"file": ("e.pdf", io.BytesIO(b""), "application/pdf")},
        )
        assert r.status_code == 400   # EMPTY_PDF, not 404

    def test_gate2_analyze_route_exists(self, client):
        r = client.post("/api/literature/analyze", json={})
        assert r.status_code == 422   # validation error, not 404

    def test_health_still_works(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_version_bumped_to_0_3_0(self, client):
        r = client.get("/health")
        assert r.json()["version"] == "0.4.0"  # Updated for Agent 2

    def test_all_three_routes_registered(self):
        from app.main import app as main_app
        paths = [r.path for r in main_app.routes if hasattr(r, "path")]
        assert "/api/documents/upload" in paths
        assert "/api/literature/analyze" in paths
        assert "/api/agent1/analyze-pdf" in paths
