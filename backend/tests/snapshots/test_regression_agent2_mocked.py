"""Deterministic regression snapshot for POST /api/agent2/analyze-architecture
with the diagram detector mocked to return zero diagram candidates.

This exercises the "no architecture diagrams found" branch of agent2.py,
which:
  * runs real PDF extraction via pdf_ingestion.extract_document,
  * never reaches ArchitectureOCR (so Tesseract is not required), and
  * never reaches the LLM.

Covered by this snapshot:
  * request shape (multipart file upload),
  * HTTP status on the happy "no diagrams" path,
  * ArchitectureAnalysisResponse full shape,
  * processing_summary formatting and counts,
  * pipeline_warnings default message.

Not covered (requires Tesseract + LLM mocks, deferred to Phase 1B):
  * the "architecture diagrams detected" branch,
  * ArchitectureOCR / ArchitectureExtractor / ArchitectureVerifier integration,
  * the multi-diagram iteration loop.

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

FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures" / "single_page.pdf"
)

SNAPSHOT_PATH = (
    Path(__file__).resolve().parent / "agent2_analyze__no_diagrams.json"
)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_agent2_no_diagrams_regression(client: TestClient) -> None:
    pdf_bytes = FIXTURE.read_bytes()

    # Mock the detector to return an empty list — the handler then returns the
    # "no architecture diagrams" branch before any OCR or LLM is touched.
    with patch(
        "app.api.agent2.DiagramDetector.detect_diagrams",
        return_value=[],
    ):
        response = client.post(
            "/api/agent2/analyze-architecture",
            files={
                "file": (FIXTURE.name, pdf_bytes, "application/pdf"),
            },
        )

    live = {
        "endpoint": "POST /api/agent2/analyze-architecture",
        "fixture": FIXTURE.name,
        "mocks": ["app.api.agent2.DiagramDetector.detect_diagrams returns []"],
        "status_code": response.status_code,
        "response": response.json(),
    }

    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        stored = {
            **live,
            "environment_note": (
                "Captured under fastapi 0.111.0, pydantic 2.7.1, pymupdf 1.24.5, "
                "python 3.12.10 (the pinned backend env). Covers the "
                "no-architecture-diagrams branch only; the detected-diagram "
                "branch is deferred to Phase 1B when Tesseract + LLM mocks are "
                "added."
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
        "Response drift for agent2 no-diagrams branch. If intentional, re-run "
        "with UPDATE_SNAPSHOTS=1 inside a reviewed PR."
    )
