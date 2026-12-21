"""
Phase 1D — targeted regression tests for the two Agent 2 Architecture
Verification integration defects confirmed in Phase 1C validation.

Defect 1: agent2_runner passed `candidate.page` (int) instead of the
          DiagramCandidate object to DiagramDetector.extract_diagram_image.
Defect 2: agent2_runner treated the method's np.ndarray return as bytes.

These tests exercise the REAL candidate→image-extraction and REAL
numpy-image-handling paths (only the LLM-dependent stages are mocked).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch, MagicMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.review import orchestrator as orchestrator_mod
from app.review.concurrency import (
    reset_semaphore_for_tests,
    clear_shutdown_for_tests,
)
from app.services.architecture_extraction import Component, Connection
from app.services.diagram_detection import DiagramDetector


FIXTURES_DIR = Path(__file__).resolve().parents[2] / "data" / "synthetic_fixtures_phase1c"
R1_PDF = FIXTURES_DIR / "synthetic_r1_complete_v2.pdf"


# ──────────────────────────────────────────────────────────────────────────
# Fixtures / helpers
# ──────────────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_concurrency():
    reset_semaphore_for_tests(4)
    clear_shutdown_for_tests()
    orchestrator_mod._active_review_tasks.clear()
    yield
    orchestrator_mod._active_review_tasks.clear()


def _mock_components_and_connections():
    comps = [
        Component(
            id=f"c{i}", raw_text=f"Node {i}", normalized_text=f"node {i}",
            bbox=(10 * i, 10, 40 + 10 * i, 30), center=(25.0 + 10 * i, 20.0),
            visual_region="center", ocr_confidence=0.9, component_confidence=0.9,
        )
        for i in range(7)
    ]
    conns = [
        Connection(
            source_id=f"c{i}", target_id=f"c{i+1}", direction="forward",
            confidence=0.85, evidence_type="arrow",
        )
        for i in range(6)
    ]
    return comps, conns


def _mocked_chat_json(system_prompt=None, user_prompt=None, *args, **kwargs):
    if system_prompt is None and args:
        system_prompt = args[0]
    sp = (system_prompt or "").lower()
    if "architecture" in sp and ("verif" in sp or "evidence" in sp):
        return {
            "status": "verified", "confidence": "medium",
            "components_identified": 7, "connections_identified": 6,
            "concerns": [], "reasoning": "mock verifier",
            "overall_assessment": "mock",
        }
    if "module" in sp and "alignment" in sp:
        return {
            "alignments": [
                {"module_index": i, "module_name": f"M{i}", "objective_index": i,
                 "support_level": "moderate", "reasoning": "mock",
                 "evidence": []}
                for i in range(1, 7)
            ],
            "unmatched_modules": [],
        }
    # Agent 1 prompt families — minimal stubs.
    return {
        "support_level": "moderate", "reasoning": "mock", "evidence": [],
        "confidence": "medium",
        "category": "recent", "year": 2023,
        "contribution": "mock", "limitation": "mock",
        "relevance_to_project": "mock", "is_inferred": True,
        "identified_topics": [], "coverage": [],
        "well_covered_topics": [], "weakly_covered_topics": [],
        "missing_topics": [],
        "alignments": [], "unmatched_modules": [],
        "claimed_gap_assessment": None, "derived_gaps": [],
        "recommendations": [],
    }


# ══════════════════════════════════════════════════════════════════════════
# Test A — defect 1: full DiagramCandidate reaches extract_diagram_image
# ══════════════════════════════════════════════════════════════════════════

def test_defect_1_extract_diagram_image_receives_full_candidate():
    """agent2_runner must pass the DiagramCandidate object, not candidate.page."""
    from app.review import agent2_runner

    captured: dict = {}

    def spy(self, pdf_bytes, candidate):
        captured["pdf_bytes_type"] = type(pdf_bytes).__name__
        captured["second_arg_type"] = type(candidate).__name__
        captured["second_arg_has_page"] = hasattr(candidate, "page")
        captured["second_arg_has_diagram_id"] = hasattr(candidate, "diagram_id")
        if hasattr(candidate, "page"):
            captured["page"] = candidate.page
        # Return a simple valid RGB array so downstream can proceed.
        return np.full((100, 100, 3), 255, dtype=np.uint8)

    extractor_mock = MagicMock()
    extractor_mock.extract.return_value = _mock_components_and_connections()

    with patch.object(DiagramDetector, "extract_diagram_image", spy), \
         patch("app.review.agent2_runner.ArchitectureExtractor",
               return_value=extractor_mock), \
         patch("app.services.llm_client.LLMClient.chat_json",
               side_effect=_mocked_chat_json), \
         patch("app.agents.literature_agent.retrieve_metadata_for_references",
               return_value=[]), \
         patch("app.services.metadata_service.retrieve_metadata_for_references",
               return_value=[]):
        client = TestClient(app)
        with R1_PDF.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (R1_PDF.name, f, "application/pdf")},
                data={"stage": "R1"},
            )

    assert resp.status_code == 200, resp.text
    assert captured, "DiagramDetector.extract_diagram_image was never called"
    assert captured["pdf_bytes_type"] == "bytes"
    assert captured["second_arg_type"] == "DiagramCandidate", (
        f"agent2_runner passed {captured['second_arg_type']} instead of "
        "DiagramCandidate (defect 1 regression)"
    )
    assert captured["second_arg_has_page"] is True
    assert captured["second_arg_has_diagram_id"] is True
    assert captured["page"] == 4


# ══════════════════════════════════════════════════════════════════════════
# Test B — defect 2: numpy-image handling
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("shape,dtype,label", [
    ((200, 200, 3), np.uint8, "rgb"),
    ((200, 200),    np.uint8, "grayscale"),
    ((200, 200, 4), np.uint8, "rgba"),
])
def test_defect_2_numpy_image_shapes_are_handled(shape, dtype, label):
    """RGB, grayscale and RGBA numpy images must all reach the extractor
    as 3-channel RGB without an intermediate BytesIO decode."""
    from app.review import agent2_runner

    seen_image_shape: dict = {}

    def recording_extract(self, image, page=1):
        seen_image_shape["ndim"] = image.ndim
        seen_image_shape["shape"] = tuple(image.shape)
        return _mock_components_and_connections()

    def return_numpy(self, pdf_bytes, candidate):
        return np.full(shape, 123, dtype=dtype)

    extractor_mock = MagicMock()
    extractor_mock.extract.side_effect = recording_extract.__get__(extractor_mock)

    with patch.object(DiagramDetector, "extract_diagram_image", return_numpy), \
         patch("app.review.agent2_runner.ArchitectureExtractor",
               return_value=extractor_mock), \
         patch("app.services.llm_client.LLMClient.chat_json",
               side_effect=_mocked_chat_json), \
         patch("app.agents.literature_agent.retrieve_metadata_for_references",
               return_value=[]), \
         patch("app.services.metadata_service.retrieve_metadata_for_references",
               return_value=[]):
        client = TestClient(app)
        with R1_PDF.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (R1_PDF.name, f, "application/pdf")},
                data={"stage": "R1"},
            )

    assert resp.status_code == 200
    assert seen_image_shape, (
        f"[{label}] ArchitectureExtractor.extract was never called "
        "(defect 2 regression — numpy image was wrongly decoded as bytes)"
    )
    assert seen_image_shape["ndim"] == 3, (
        f"[{label}] extractor saw ndim={seen_image_shape['ndim']}"
    )
    assert seen_image_shape["shape"][2] == 3, (
        f"[{label}] extractor saw channels={seen_image_shape['shape'][2]}; "
        "grayscale/RGBA must be normalised to 3-channel RGB"
    )


def test_defect_2_none_image_is_skipped_gracefully():
    """If extract_diagram_image returns None, that diagram is skipped and the
    pipeline does not crash."""
    def return_none(self, pdf_bytes, candidate):
        return None

    with patch.object(DiagramDetector, "extract_diagram_image", return_none), \
         patch("app.services.llm_client.LLMClient.chat_json",
               side_effect=_mocked_chat_json), \
         patch("app.agents.literature_agent.retrieve_metadata_for_references",
               return_value=[]), \
         patch("app.services.metadata_service.retrieve_metadata_for_references",
               return_value=[]):
        client = TestClient(app)
        with R1_PDF.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (R1_PDF.name, f, "application/pdf")},
                data={"stage": "R1"},
            )

    assert resp.status_code == 200
    body = resp.json()
    av = body["agent2"]["av"]
    # No diagrams were extractable → AV reports failed, not crashed.
    assert av["status"] == "failed", av
    assert body["agent2"]["ma"]["status"] in ("completed", "failed"), body["agent2"]["ma"]


def test_defect_2_empty_array_is_skipped_gracefully():
    """A zero-sized numpy array must not crash downstream stages."""
    def return_empty(self, pdf_bytes, candidate):
        return np.zeros((0, 0, 3), dtype=np.uint8)

    with patch.object(DiagramDetector, "extract_diagram_image", return_empty), \
         patch("app.services.llm_client.LLMClient.chat_json",
               side_effect=_mocked_chat_json), \
         patch("app.agents.literature_agent.retrieve_metadata_for_references",
               return_value=[]), \
         patch("app.services.metadata_service.retrieve_metadata_for_references",
               return_value=[]):
        client = TestClient(app)
        with R1_PDF.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (R1_PDF.name, f, "application/pdf")},
                data={"stage": "R1"},
            )

    assert resp.status_code == 200
    av = resp.json()["agent2"]["av"]
    assert av["status"] == "failed", av


# ══════════════════════════════════════════════════════════════════════════
# Test C — full AV pipeline on the real R1 fixture
# ══════════════════════════════════════════════════════════════════════════

def test_complete_av_pipeline_on_r1_fixture():
    """
    End-to-end AV pipeline exercise on synthetic_r1_complete_v2.pdf.

    Mocks only:
      - ArchitectureExtractor.__init__ (tesseract-OCR binary absent)
      - ArchitectureExtractor.extract (returns canned components)
      - LLMClient.chat_json (no credentials)
      - external metadata retrieval

    Everything else — DiagramDetector.detect_diagrams,
    DiagramDetector.extract_diagram_image, EvidenceBuilder.build_evidence,
    ArchitectureVerifier invocation — runs for real.
    """
    hits: dict = {"detect": 0, "extract_image": 0, "extract": 0,
                  "verify": 0, "evidence": 0,
                  "image_shape": None, "candidate_arg_type": None}

    real_detect = DiagramDetector.detect_diagrams

    def spy_detect(self, *args, **kwargs):
        hits["detect"] += 1
        return real_detect(self, *args, **kwargs)

    real_extract_image = DiagramDetector.extract_diagram_image

    def spy_extract_image(self, pdf_bytes, candidate):
        hits["extract_image"] += 1
        hits["candidate_arg_type"] = type(candidate).__name__
        out = real_extract_image(self, pdf_bytes, candidate)
        if out is not None:
            hits["image_shape"] = tuple(out.shape)
        return out

    def mock_extract(self, image, page=1):
        hits["extract"] += 1
        return _mock_components_and_connections()

    def noop_init(self, *a, **kw):
        pass

    real_build_evidence = None  # bound below
    from app.services.architecture_evidence import EvidenceBuilder
    real_build_evidence = EvidenceBuilder.build_evidence

    def spy_build_evidence(self, *args, **kwargs):
        hits["evidence"] += 1
        return real_build_evidence(self, *args, **kwargs)

    from app.services.architecture_verification import ArchitectureVerifier
    real_verify = ArchitectureVerifier.verify

    def spy_verify(self, *args, **kwargs):
        hits["verify"] += 1
        return real_verify(self, *args, **kwargs)

    with patch.object(DiagramDetector, "detect_diagrams", spy_detect), \
         patch.object(DiagramDetector, "extract_diagram_image", spy_extract_image), \
         patch("app.review.agent2_runner.ArchitectureExtractor.__init__", noop_init), \
         patch("app.review.agent2_runner.ArchitectureExtractor.extract", mock_extract), \
         patch.object(EvidenceBuilder, "build_evidence", spy_build_evidence), \
         patch.object(ArchitectureVerifier, "verify", spy_verify), \
         patch("app.services.llm_client.LLMClient.chat_json",
               side_effect=_mocked_chat_json), \
         patch("app.agents.literature_agent.retrieve_metadata_for_references",
               return_value=[]), \
         patch("app.services.metadata_service.retrieve_metadata_for_references",
               return_value=[]):
        client = TestClient(app)
        with R1_PDF.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (R1_PDF.name, f, "application/pdf")},
                data={"stage": "R1"},
            )

    assert resp.status_code == 200, resp.text
    body = resp.json()

    # 1. DiagramDetector was invoked.
    assert hits["detect"] >= 1, "DiagramDetector.detect_diagrams was not called"
    # 2. The correct DiagramCandidate reached image extraction.
    assert hits["extract_image"] >= 1
    assert hits["candidate_arg_type"] == "DiagramCandidate", (
        f"extract_diagram_image got {hits['candidate_arg_type']!r} "
        "(defect 1 would have made this 'int')"
    )
    # 3. Image extraction returned a usable numpy image.
    assert hits["image_shape"] is not None, (
        "extract_diagram_image returned None — check the fixture has an "
        "embedded image on page 4"
    )
    assert len(hits["image_shape"]) == 3 and hits["image_shape"][2] == 3
    # 4. ArchitectureExtractor received the image.
    assert hits["extract"] >= 1
    # 5. EvidenceBuilder ran.
    assert hits["evidence"] >= 1
    # 6. ArchitectureVerifier ran.
    assert hits["verify"] >= 1
    # 7. AV result is represented in the Agent 2 response.
    av = body["agent2"]["av"]
    assert av["status"] in ("completed", "partial"), av
    av_payload = av.get("av_result") or {}
    assert av_payload.get("diagrams_detected", 0) >= 1


# ══════════════════════════════════════════════════════════════════════════
# AV/MA independence matrix
# ══════════════════════════════════════════════════════════════════════════

def _run_with_av_result(av_image_result, ma_crashes: bool = False):
    """Helper — run the R1 fixture with a given AV outcome and optional MA
    crash, return the parsed response body."""
    def image_cb(self, pdf_bytes, candidate):
        return av_image_result

    def mock_extract(self, image, page=1):
        return _mock_components_and_connections()

    def noop_init(self, *a, **kw):
        pass

    def maybe_crashing_chat(system_prompt=None, user_prompt=None, *a, **kw):
        if system_prompt is None and a:
            system_prompt = a[0]
        sp = (system_prompt or "").lower()
        if ma_crashes and "module" in sp and "alignment" in sp:
            raise RuntimeError("induced MA failure")
        return _mocked_chat_json(system_prompt, user_prompt)

    with patch.object(DiagramDetector, "extract_diagram_image", image_cb), \
         patch("app.review.agent2_runner.ArchitectureExtractor.__init__", noop_init), \
         patch("app.review.agent2_runner.ArchitectureExtractor.extract", mock_extract), \
         patch("app.services.llm_client.LLMClient.chat_json",
               side_effect=maybe_crashing_chat), \
         patch("app.agents.literature_agent.retrieve_metadata_for_references",
               return_value=[]), \
         patch("app.services.metadata_service.retrieve_metadata_for_references",
               return_value=[]):
        client = TestClient(app)
        with R1_PDF.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (R1_PDF.name, f, "application/pdf")},
                data={"stage": "R1"},
            )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_independence_av_ok_ma_ok():
    body = _run_with_av_result(np.full((200, 200, 3), 200, dtype=np.uint8))
    assert body["agent2"]["av"]["status"] in ("completed", "partial")
    assert body["agent2"]["ma"]["status"] == "completed"


def test_independence_av_fails_ma_ok():
    # None image → AV fails; MA must still run independently.
    body = _run_with_av_result(None)
    assert body["agent2"]["av"]["status"] == "failed"
    assert body["agent2"]["ma"]["status"] == "completed"


def test_independence_av_ok_ma_fails():
    body = _run_with_av_result(
        np.full((200, 200, 3), 200, dtype=np.uint8),
        ma_crashes=True,
    )
    assert body["agent2"]["av"]["status"] in ("completed", "partial")
    assert body["agent2"]["ma"]["status"] == "failed"


def test_independence_both_fail():
    body = _run_with_av_result(None, ma_crashes=True)
    assert body["agent2"]["av"]["status"] == "failed"
    assert body["agent2"]["ma"]["status"] == "failed"
