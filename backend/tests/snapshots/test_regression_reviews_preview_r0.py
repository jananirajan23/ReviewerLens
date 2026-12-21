"""
Regression snapshot — /api/reviews/preview at R0 (Phase 1B).

R0 contract:
- Agent 1 is applicable; runs with mocked LLM.
- Agent 2 AV and MA are NOT_APPLICABLE (hard-coded policy).
- No scores appear in the response (score-redacted preview).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.review import orchestrator as orchestrator_mod
from app.review.concurrency import reset_semaphore_for_tests


FIXTURES = Path(__file__).parent.parent / "fixtures"
SNAPSHOT = Path(__file__).parent / "reviews_preview__r0.json"


# Deterministic mocked LLM responses for each prompt type Agent 1 issues.
# Keyed by a short substring found in the system prompt.
_MOCK_LLM_RESPONSES = {
    "relevance": {
        "support_level": "moderate",
        "reasoning": "Deterministic mock response.",
        "evidence": [],
        "confidence": "medium",
    },
    "recency": {
        "category": "recent",
        "year": 2022,
        "reasoning": "Mocked recency.",
    },
    "contribution": {
        "contribution": "Mocked contribution.",
        "limitation": "Mocked limitation.",
        "relevance_to_project": "Mocked relevance.",
        "is_inferred": True,
    },
    "topic": {
        "identified_topics": ["topic-a", "topic-b"],
        "coverage": [
            {"topic": "topic-a", "coverage_level": "moderate",
             "supporting_references": [1], "reasoning": "mock", "evidence": []},
            {"topic": "topic-b", "coverage_level": "weak",
             "supporting_references": [], "reasoning": "mock", "evidence": []},
        ],
        "well_covered_topics": [],
        "weakly_covered_topics": ["topic-b"],
        "missing_topics": [],
    },
    "objective": {
        "alignments": [
            {"objective_index": 1, "objective_text": "obj",
             "support_level": "moderate", "supporting_references": [1],
             "reasoning": "mock", "evidence": []},
        ],
    },
    "gap": {
        "claimed_gap_assessment": None,
        "derived_gaps": [],
    },
    "recommendation": {
        "recommendations": [],
    },
}


def _mocked_chat_json(system_prompt, user_prompt):
    sp = (system_prompt or "").lower()
    if "relevan" in sp:
        return dict(_MOCK_LLM_RESPONSES["relevance"])
    if "recency" in sp:
        return dict(_MOCK_LLM_RESPONSES["recency"])
    if "contribution" in sp:
        return dict(_MOCK_LLM_RESPONSES["contribution"])
    if "topic" in sp:
        return dict(_MOCK_LLM_RESPONSES["topic"])
    if "objective" in sp or "alignment" in sp:
        return dict(_MOCK_LLM_RESPONSES["objective"])
    if "gap" in sp:
        return dict(_MOCK_LLM_RESPONSES["gap"])
    if "recommend" in sp:
        return dict(_MOCK_LLM_RESPONSES["recommendation"])
    # Default — a safe empty structure.
    return {}


@pytest.fixture(autouse=True)
def _reset():
    reset_semaphore_for_tests(4)
    orchestrator_mod._active_review_tasks.clear()
    yield
    orchestrator_mod._active_review_tasks.clear()


def _normalise(payload: dict) -> dict:
    """Drop fields that vary per-run or per-environment."""
    # We keep status / section_registry_summary structure stable, but strip
    # any dynamic fields such as "detection_notes" lists or image data.
    # The R0 run doesn't produce diagram analyses, so the response is small.
    return payload


def test_reviews_preview_r0_matches_snapshot():
    pdf = FIXTURES / "literature_survey_test_report.pdf"
    client = TestClient(app)

    with patch(
        "app.services.llm_client.LLMClient.chat_json",
        side_effect=_mocked_chat_json,
    ), patch(
        # Short-circuit metadata — no network in tests.
        "app.services.metadata_service.retrieve_metadata_for_references",
        return_value=[],
    ):
        with pdf.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (pdf.name, f, "application/pdf")},
                data={"stage": "R0"},
            )

    assert resp.status_code == 200, resp.text
    body = _normalise(resp.json())

    # Hard-coded R0 contract.
    assert body["stage"] == "R0"
    assert body["agent2"]["status"] == "not_applicable"
    assert body["agent2"]["av"]["status"] == "not_applicable"
    assert body["agent2"]["ma"]["status"] == "not_applicable"

    # Score-redacted preview: no "scores" key should appear in Agent 1 result.
    agent1_result = body["agent1"]["result"] or {}
    assert "scores" not in agent1_result

    # Snapshot gating — stable shape.
    minimal = {
        "stage": body["stage"],
        "filename": body["filename"],
        "agent1_status": body["agent1"]["status"],
        "agent2_status": body["agent2"]["status"],
        "av_status": body["agent2"]["av"]["status"],
        "ma_status": body["agent2"]["ma"]["status"],
        "review_aggregate_status": body["review_aggregate_status"],
        "section_kinds_summarised": sorted(
            e["kind"] for e in body["section_registry_summary"]
        ),
        "agent1_result_has_scores_field": "scores" in agent1_result,
    }

    if os.environ.get("UPDATE_SNAPSHOTS") == "1" or not SNAPSHOT.exists():
        SNAPSHOT.write_text(json.dumps(minimal, indent=2, sort_keys=True))
    else:
        expected = json.loads(SNAPSHOT.read_text())
        assert minimal == expected, (
            f"Snapshot drift. Observed: {json.dumps(minimal, indent=2)}\n"
            f"Expected: {json.dumps(expected, indent=2)}\n"
            f"Run with UPDATE_SNAPSHOTS=1 to intentionally refresh."
        )
