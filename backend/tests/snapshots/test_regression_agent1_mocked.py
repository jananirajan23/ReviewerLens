"""Deterministic regression snapshot for POST /api/agent1/analyze-pdf with
all LLM-dependent stages mocked.

Mocks:
  - app.api.agent1.identify_literature_section
  - app.api.agent1.extract_project_context
  - app.api.agent1.run_literature_analysis

Not mocked (deterministic in the pinned env):
  - PDF extraction via pdf_ingestion.extract_document
  - Reference parsing via the module-local _extract_references
  - PdfAnalysisResponse serialisation (FastAPI + Pydantic)

Fixture: backend/tests/fixtures/literature_survey_test_report.pdf.

Set UPDATE_SNAPSHOTS=1 to regenerate the stored snapshot (reviewed PR only).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.extraction import (
    ContextFieldStatus,
    ProjectContext,
    ProjectContextField,
    SectionIdentificationResult,
    SectionStatus,
)
from app.schemas.literature import (
    CitationExtractionResult,
    ComponentScores,
    LiteratureAnalysisResult,
    ObjectiveAlignmentResult,
    ReferenceMappingResult,
    ResearchGapResult,
    TopicAnalysisResult,
)

FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures" / "literature_survey_test_report.pdf"
)

SNAPSHOT_PATH = (
    Path(__file__).resolve().parent / "agent1_analyze_pdf__literature_survey.json"
)


def _mock_section() -> SectionIdentificationResult:
    return SectionIdentificationResult(
        status=SectionStatus.FOUND,
        section_text="Mocked literature survey section body.",
        heading_found="Literature Survey",
        start_page=2,
        end_page=4,
        confidence_note="Mocked for regression snapshot — deterministic.",
        method_used="deterministic",
    )


def _mock_context() -> ProjectContext:
    extracted = ContextFieldStatus.EXTRACTED
    return ProjectContext(
        title=ProjectContextField(
            value="Fake News Detection Using Deep Learning",
            status=extracted, source_pages=[1],
        ),
        problem_statement=ProjectContextField(
            value="Mocked problem statement.",
            status=extracted, source_pages=[1],
        ),
        objectives=[
            ProjectContextField(value="Objective 1.", status=extracted, source_pages=[1]),
            ProjectContextField(value="Objective 2.", status=extracted, source_pages=[1]),
            ProjectContextField(value="Objective 3.", status=extracted, source_pages=[1]),
        ],
        proposed_approach=ProjectContextField(
            value="Mocked proposed approach.",
            status=extracted, source_pages=[1, 2],
        ),
        research_gap=ProjectContextField(
            value="Mocked research gap.",
            status=extracted, source_pages=[4],
        ),
        extraction_notes=[],
    )


def _mock_analysis() -> LiteratureAnalysisResult:
    return LiteratureAnalysisResult(
        project_title="Fake News Detection Using Deep Learning",
        citation_extraction=CitationExtractionResult(
            citations=[], total_found=0, unique_reference_indices=[],
        ),
        reference_mapping=ReferenceMappingResult(
            mapped=[], uncited_references=[], unmatched_citations=[],
            total_references=12, total_cited=0, total_uncited=12,
            total_unmatched_citations=0,
        ),
        paper_analyses=[],
        topic_analysis=TopicAnalysisResult(
            identified_topics=["Fake News Detection", "Deep Learning"],
            coverage=[], well_covered_topics=[], weakly_covered_topics=[],
            missing_topics=[],
        ),
        objective_alignment=ObjectiveAlignmentResult(
            alignments=[], strongly_supported=[], weakly_supported=[],
        ),
        research_gap=ResearchGapResult(derived_gaps=[]),
        recommendations=[],
        scores=ComponentScores(
            relevance=70.0, recency=75.0, topic_coverage=65.0,
            objective_alignment=60.0, research_gap=80.0, overall=70.0,
        ),
        analysis_warnings=[],
    )


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_agent1_analyze_pdf_regression(client: TestClient) -> None:
    pdf_bytes = FIXTURE.read_bytes()

    with patch(
        "app.api.agent1.identify_literature_section",
        return_value=_mock_section(),
    ), patch(
        "app.api.agent1.extract_project_context",
        return_value=_mock_context(),
    ), patch(
        "app.api.agent1.run_literature_analysis",
        return_value=_mock_analysis(),
    ):
        response = client.post(
            "/api/agent1/analyze-pdf",
            files={
                "file": (FIXTURE.name, pdf_bytes, "application/pdf"),
            },
        )

    live = {
        "endpoint": "POST /api/agent1/analyze-pdf",
        "fixture": FIXTURE.name,
        "mocks": [
            "app.api.agent1.identify_literature_section",
            "app.api.agent1.extract_project_context",
            "app.api.agent1.run_literature_analysis",
        ],
        "status_code": response.status_code,
        "response": response.json(),
    }

    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        stored = {
            **live,
            "environment_note": (
                "Captured under fastapi 0.111.0, pydantic 2.7.1, pymupdf 1.24.5, "
                "python 3.12.10 (the pinned backend env). Regenerate only inside "
                "a reviewed PR; the deterministic parts (filename, section_identification, "
                "project_context, analysis) reflect the mocks; only pipeline_warnings "
                "varies with actual PDF content via _extract_references."
            ),
        }
        SNAPSHOT_PATH.write_text(
            json.dumps(stored, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        pytest.skip(f"Regenerated snapshot: {SNAPSHOT_PATH.name}")

    assert SNAPSHOT_PATH.exists(), f"Snapshot missing: {SNAPSHOT_PATH}"
    stored = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    assert live["status_code"] == stored["status_code"]
    assert live["response"] == stored["response"], (
        "Response drift for agent1 analyze-pdf. If intentional, re-run with "
        "UPDATE_SNAPSHOTS=1 inside a reviewed PR."
    )
