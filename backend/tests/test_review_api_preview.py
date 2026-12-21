"""/api/reviews/preview HTTP behaviour (Phase 1B)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.review import orchestrator as orchestrator_mod
from app.review.concurrency import ReviewQueueFullError, reset_semaphore_for_tests
from app.review.run_status import AgentRunStatus
from app.schemas.review import (
    Agent1RunOutcome,
    Agent2RunOutcome,
    Agent2SubStageOutcome,
    CombinedReviewResult,
    SectionSummaryEntry,
)
from app.review.stages import ReviewStage


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def _fresh_semaphore():
    reset_semaphore_for_tests(4)
    orchestrator_mod._active_review_tasks.clear()
    yield
    orchestrator_mod._active_review_tasks.clear()


@pytest.fixture
def stub_run_review(monkeypatch):
    """Replaces orchestrator.run_review with a deterministic stub so API
    tests don't depend on LLM calls or OCR."""
    def _install(result=None, raise_exc=None):
        async def fake_run_review(pdf_bytes, filename, stage, overrides=None):
            if raise_exc is not None:
                raise raise_exc
            if result is not None:
                return result
            na = AgentRunStatus.COMPLETED
            return CombinedReviewResult(
                stage=stage,
                filename=filename,
                agent1=Agent1RunOutcome(status=na),
                agent2=Agent2RunOutcome(
                    status=na,
                    av=Agent2SubStageOutcome(name="AV", status=na),
                    ma=Agent2SubStageOutcome(name="MA", status=na),
                ),
                review_aggregate_status=na,
                section_registry_summary=[],
                processing_warnings=[],
            )
        # Patch at the reviews router's import site.
        from app.api import reviews as reviews_mod
        monkeypatch.setattr(reviews_mod, "run_review", fake_run_review)
    return _install


class TestHttpResponses:
    def test_non_pdf_returns_400(self, client):
        files = {"file": ("x.txt", b"not a pdf", "text/plain")}
        data = {"stage": "R0"}
        resp = client.post("/api/reviews/preview", files=files, data=data)
        assert resp.status_code == 400
        assert resp.json()["detail"]["error_code"] == "INVALID_EXTENSION"

    def test_missing_stage_returns_422(self, client):
        files = {"file": ("x.pdf", b"%PDF-1.4", "application/pdf")}
        resp = client.post("/api/reviews/preview", files=files)
        assert resp.status_code == 422

    def test_invalid_stage_returns_422(self, client):
        files = {"file": ("x.pdf", b"%PDF-1.4", "application/pdf")}
        data = {"stage": "R9"}
        resp = client.post("/api/reviews/preview", files=files, data=data)
        assert resp.status_code == 422

    def test_success_returns_combined_result(self, client, stub_run_review):
        stub_run_review()
        pdf = FIXTURES / "single_page.pdf"
        with pdf.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (pdf.name, f, "application/pdf")},
                data={"stage": "R0"},
            )
        assert resp.status_code == 200
        body = resp.json()
        assert body["stage"] == "R0"
        assert body["filename"] == pdf.name
        assert body["agent1"]["status"] == "completed"
        assert body["agent2"]["status"] == "completed"
        # Confirm no scores leaked into the preview payload.
        assert "scores" not in resp.text

    def test_queue_full_returns_503(self, client, stub_run_review):
        stub_run_review(raise_exc=ReviewQueueFullError("queue full"))
        pdf = FIXTURES / "single_page.pdf"
        with pdf.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (pdf.name, f, "application/pdf")},
                data={"stage": "R0"},
            )
        assert resp.status_code == 503
        assert resp.json()["detail"]["error_code"] == "REVIEW_QUEUE_FULL"

    def test_orchestration_error_returns_500(self, client, stub_run_review):
        stub_run_review(raise_exc=RuntimeError("unexpected"))
        pdf = FIXTURES / "single_page.pdf"
        with pdf.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (pdf.name, f, "application/pdf")},
                data={"stage": "R0"},
            )
        assert resp.status_code == 500
        assert resp.json()["detail"]["error_code"] == "ORCHESTRATION_ERROR"


class TestR0NotApplicableContract:
    def test_r0_agent2_na(self, client, stub_run_review):
        na = AgentRunStatus.NOT_APPLICABLE
        ok = AgentRunStatus.COMPLETED
        stub_run_review(result=CombinedReviewResult(
            stage=ReviewStage.R0,
            filename="x.pdf",
            agent1=Agent1RunOutcome(status=ok),
            agent2=Agent2RunOutcome(
                status=na,
                av=Agent2SubStageOutcome(name="AV", status=na, reason="R0"),
                ma=Agent2SubStageOutcome(name="MA", status=na, reason="R0"),
            ),
            review_aggregate_status=ok,
            section_registry_summary=[],
        ))
        pdf = FIXTURES / "single_page.pdf"
        with pdf.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (pdf.name, f, "application/pdf")},
                data={"stage": "R0"},
            )
        body = resp.json()
        assert body["agent2"]["status"] == "not_applicable"
        assert body["agent2"]["av"]["status"] == "not_applicable"
        assert body["agent2"]["ma"]["status"] == "not_applicable"
        # Preserved individually, not aggregated away.
        assert "score" not in resp.text.lower() or "scores" not in resp.text
