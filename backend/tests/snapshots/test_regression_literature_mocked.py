"""Deterministic regression snapshot for POST /api/literature/analyze with
the Literature agent pipeline mocked.

Mocks:
  - app.api.literature.run_literature_analysis  → fixed LiteratureAnalysisResult
    (same pattern used by tests/test_gate2_api.py)

No real LLM call is made. The endpoint still runs its own request validation,
dependency injection and JSON serialisation, so this snapshot catches any
change to:
  * request/response schema shape,
  * status codes on the happy path,
  * JSON serialisation of enums / Decimal / datetime.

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
from app.schemas.literature import (
    CitationExtractionResult,
    ComponentScores,
    LiteratureAnalysisResult,
    ObjectiveAlignmentResult,
    ReferenceMappingResult,
    ResearchGapResult,
    TopicAnalysisResult,
)

SNAPSHOT_PATH = (
    Path(__file__).resolve().parent / "literature_analyze__gate2_payload.json"
)

VALID_PAYLOAD = {
    "project_title": "Smart Alert System",
    "problem_statement": "Manual monitoring is slow and error-prone.",
    "objectives": [
        "Develop a real-time alert mechanism.",
        "Build an anomaly detection model.",
    ],
    "proposed_approach": "Use deep learning on IoT sensor data.",
    "literature_survey": (
        "Deep learning [1] is widely used. Smith (2024) proposed [2]."
    ),
    "claimed_research_gap": None,
    "references": [
        {"index": 1, "raw_text": "LeCun (2015). Deep Learning. Nature."},
        {"index": 2, "raw_text": "Smith, J. (2024). Real-time Alerts. ICML."},
    ],
}


def _make_mock_result() -> LiteratureAnalysisResult:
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
def client() -> TestClient:
    return TestClient(app)


def test_literature_analyze_regression(client: TestClient) -> None:
    mock_result = _make_mock_result()
    with patch(
        "app.api.literature.run_literature_analysis",
        return_value=mock_result,
    ):
        response = client.post("/api/literature/analyze", json=VALID_PAYLOAD)

    live = {
        "endpoint": "POST /api/literature/analyze",
        "mock": "app.api.literature.run_literature_analysis returns _make_mock_result()",
        "status_code": response.status_code,
        "response": response.json(),
    }

    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        stored = {
            **live,
            "environment_note": (
                "Captured under fastapi 0.111.0, pydantic 2.7.1, python 3.12.10 "
                "(the pinned backend env). Regenerate only inside a reviewed PR."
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
        "Response drift. If intentional, re-run with UPDATE_SNAPSHOTS=1 inside "
        "a reviewed PR."
    )
