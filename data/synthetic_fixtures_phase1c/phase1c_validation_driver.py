"""
Phase 1C Validation Driver — runs the four fixtures through the Phase 1B
orchestrator via the FastAPI TestClient.

NOT a pytest test. Does not touch any file under backend/. Writes its
observed outputs to results.json beside this file so the Phase 1C report
can quote them.

LLM scope
─────────
All LLM paths (Agent 1 + Agent 2 verifier) are MOCKED via patch on
`LLMClient.chat_json`. Metadata lookups are short-circuited. The
ArchitectureExtractor's OCR path is bypassed by patching
`ArchitectureExtractor.extract` — tesseract is not installed on this
machine, and the point of validation is to confirm the AV pipeline is
INVOKED end-to-end, not to assess real-OCR accuracy. See the Phase 1C
report for the "mocked vs. real" column.

Nothing here claims real-LLM correctness.
"""
from __future__ import annotations

import json
import sys
import io
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.main import app                                            # noqa: E402
from app.review import orchestrator as orchestrator_mod             # noqa: E402
from app.review.concurrency import (                                # noqa: E402
    reset_semaphore_for_tests, clear_shutdown_for_tests,
)
from app.services.architecture_extraction import (                  # noqa: E402
    Component, Connection,
)


HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results.json"
FIXTURES = {
    "r0_complete":    HERE / "synthetic_r0_complete_v2.pdf",
    "r1_complete":    HERE / "synthetic_r1_complete_v2.pdf",
    "incomplete":     HERE / "synthetic_incomplete.pdf",
    "image_only":     HERE / "synthetic_image_only.pdf",
}


# ──────────────────────────────────────────────────────────────────────────
# Mock LLM responses
# ──────────────────────────────────────────────────────────────────────────

_AGENT1_MOCKS = {
    "relevance":     {"support_level": "moderate", "reasoning": "mock",
                      "evidence": [], "confidence": "medium"},
    "recency":       {"category": "recent", "year": 2023,
                      "reasoning": "mock"},
    "contribution":  {"contribution": "mock", "limitation": "mock",
                      "relevance_to_project": "mock", "is_inferred": True},
    "topic":         {"identified_topics": ["edge-ai", "monitoring"],
                      "coverage": [], "well_covered_topics": [],
                      "weakly_covered_topics": [], "missing_topics": []},
    "objective":     {"alignments": [
                        {"objective_index": i + 1, "objective_text": f"mock-obj-{i+1}",
                         "support_level": "moderate", "supporting_references": [1],
                         "reasoning": "mock", "evidence": []}
                        for i in range(5)
                     ]},
    "gap":           {"claimed_gap_assessment": None, "derived_gaps": []},
    "recommendation":{"recommendations": []},
}

_AV_VERIFIER_MOCK = {
    "status": "verified",
    "confidence": "medium",
    "components_identified": 7,
    "connections_identified": 6,
    "concerns": [],
    "reasoning": "Mocked verifier response.",
    "overall_assessment": "Mocked architecture appears consistent.",
}

_MA_MOCK = {
    "alignments": [
        {"module_index": i, "module_name": f"M{i}",
         "objective_index": i, "support_level": "moderate",
         "reasoning": "mock", "evidence": []}
        for i in range(1, 7)
    ],
    "unmatched_modules": [],
}


def _mocked_chat_json(system_prompt=None, user_prompt=None, *args, **kwargs):
    # Accept both positional and keyword calls; Agent 1 uses positional,
    # Agent 2 AV verifier and MA parser use keyword arguments.
    if system_prompt is None and args:
        system_prompt = args[0]
    sp = (system_prompt or "").lower()
    if "architecture" in sp and ("verif" in sp or "evidence" in sp):
        return dict(_AV_VERIFIER_MOCK)
    if "module" in sp and "alignment" in sp:
        return dict(_MA_MOCK)
    if "relevan" in sp:
        return dict(_AGENT1_MOCKS["relevance"])
    if "recency" in sp:
        return dict(_AGENT1_MOCKS["recency"])
    if "contribution" in sp:
        return dict(_AGENT1_MOCKS["contribution"])
    if "topic" in sp:
        return dict(_AGENT1_MOCKS["topic"])
    if "objective" in sp or "alignment" in sp:
        return dict(_AGENT1_MOCKS["objective"])
    if "gap" in sp:
        return dict(_AGENT1_MOCKS["gap"])
    if "recommend" in sp:
        return dict(_AGENT1_MOCKS["recommendation"])
    return {}


def _mocked_arch_extract(self, image, page=1):
    """Replace OCR/CV with seven mock components matching the fixture's
    architecture, so the AV pipeline runs without a tesseract binary."""
    names = [
        "Wearable Sensor Node", "Gateway Hub", "Edge Compute Node",
        "Alert Dispatcher", "Cloud Sync Service", "Clinician Dashboard",
        "Audit Logger",
    ]
    comps = [
        Component(
            id=f"c{i}",
            raw_text=label,
            normalized_text=label.lower(),
            bbox=(10 + i * 30, 10, 40 + i * 30, 30),
            center=(25.0 + i * 30, 20.0),
            visual_region="center",
            ocr_confidence=0.9,
            component_confidence=0.9,
        )
        for i, label in enumerate(names)
    ]
    conns = [
        Connection(
            source_id=f"c{i}",
            target_id=f"c{i+1}",
            direction="forward",
            confidence=0.85,
            evidence_type="arrow",
        )
        for i in range(6)
    ]
    return comps, conns


def _mocked_extract_image(self, pdf_bytes, page):
    """Return PNG bytes so agent2_runner's PIL open succeeds. Signature
    matches DiagramDetector.extract_diagram_image(pdf_bytes, page)."""
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (200, 200), "white").save(buf, format="PNG")
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────────────────
# Fixture runner
# ──────────────────────────────────────────────────────────────────────────

def _call_runners_called(name: str) -> dict:
    # Tracks whether each key mocked surface was invoked.
    return {
        "chat_json_calls": 0,
        "arch_extractor_called": False,
        "arch_extract_image_called": False,
        "metadata_calls": 0,
    }


def run_fixture(key: str, pdf_path: Path, stage: str) -> dict:
    reset_semaphore_for_tests(4)
    clear_shutdown_for_tests()
    orchestrator_mod._active_review_tasks.clear()

    counters = _call_runners_called(key)

    def counted_chat_json(system_prompt, user_prompt):
        counters["chat_json_calls"] += 1
        return _mocked_chat_json(system_prompt, user_prompt)

    def counted_arch_extract(self, image, page=1):
        counters["arch_extractor_called"] = True
        return _mocked_arch_extract(self, image, page)

    def counted_extract_image(self, pdf_bytes, page):
        counters["arch_extract_image_called"] = True
        return _mocked_extract_image(self, pdf_bytes, page)

    def counted_metadata(*args, **kwargs):
        counters["metadata_calls"] += 1
        return []

    # The ArchitectureExtractor constructor fails on this machine (no
    # tesseract binary). Patch __init__ to a no-op so the AV pipeline can
    # be exercised end-to-end with the mock extract() above.
    def _noop_init(self, *args, **kwargs):
        # Leave self without an .ocr attribute — not referenced by mock
        # extract().
        return None

    patches = [
        patch("app.services.llm_client.LLMClient.chat_json",
              side_effect=counted_chat_json),
        # Patch the IMPORTED reference in literature_agent (actual call site)
        # as well as the source module.
        patch("app.agents.literature_agent.retrieve_metadata_for_references",
              side_effect=counted_metadata),
        patch("app.services.metadata_service.retrieve_metadata_for_references",
              side_effect=counted_metadata),
        patch("app.review.agent2_runner.ArchitectureExtractor.__init__",
              new=_noop_init),
        patch("app.review.agent2_runner.ArchitectureExtractor.extract",
              new=counted_arch_extract),
        patch("app.services.diagram_detection.DiagramDetector.extract_diagram_image",
              new=counted_extract_image),
    ]
    for p in patches:
        p.start()

    try:
        client = TestClient(app)
        with pdf_path.open("rb") as f:
            resp = client.post(
                "/api/reviews/preview",
                files={"file": (pdf_path.name, f, "application/pdf")},
                data={"stage": stage},
            )
    finally:
        for p in reversed(patches):
            p.stop()

    try:
        body = resp.json()
    except Exception:
        body = {"_raw_text": resp.text}

    # Summarise.
    summary: dict = {
        "fixture_key":  key,
        "pdf":          pdf_path.name,
        "stage":        stage,
        "status_code":  resp.status_code,
        "counters":     counters,
    }
    if resp.status_code == 200 and "stage" in body:
        summary["body_stage"] = body["stage"]
        summary["filename"] = body.get("filename")
        summary["agent1_status"] = body["agent1"]["status"]
        summary["agent1_reason"] = body["agent1"].get("reason")
        summary["agent2_status"] = body["agent2"]["status"]
        summary["agent2_av_status"] = body["agent2"]["av"]["status"]
        summary["agent2_av_reason"] = body["agent2"]["av"].get("reason")
        summary["agent2_ma_status"] = body["agent2"]["ma"]["status"]
        summary["agent2_ma_reason"] = body["agent2"]["ma"].get("reason")
        summary["review_aggregate_status"] = body.get("review_aggregate_status")
        summary["processing_warnings"] = body.get("processing_warnings", [])
        summary["section_registry_summary"] = [
            {"kind": e["kind"],
             "identification_status": e["identification_status"],
             "content_status": e["content_status"]}
            for e in body.get("section_registry_summary", [])
        ]
        agent1_result = body["agent1"].get("result") or {}
        summary["agent1_result_has_scores_field"] = "scores" in agent1_result
        # Count AV diagram analyses if present.
        av_result = (body["agent2"]["av"] or {}).get("av_result")
        summary["av_diagrams_detected"] = (
            (av_result or {}).get("diagrams_detected") if av_result else 0
        )
        # MA alignment count.
        ma_result = (body["agent2"]["ma"] or {}).get("ma_result")
        summary["ma_alignment_count"] = (
            len((ma_result or {}).get("alignments", [])) if ma_result else 0
        )
    else:
        summary["raw_body"] = body
    return summary


# ──────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────

CASES = [
    ("r0_complete",  FIXTURES["r0_complete"],  "R0"),
    ("r1_complete",  FIXTURES["r1_complete"],  "R1"),
    ("incomplete",   FIXTURES["incomplete"],   "R1"),
    ("image_only",   FIXTURES["image_only"],   "R1"),
]


def main() -> None:
    results = []
    for key, path, stage in CASES:
        print(f">>> running {key} ({stage}) …", flush=True)
        results.append(run_fixture(key, path, stage))

    RESULTS.write_text(json.dumps(results, indent=2, sort_keys=False))
    # Print a concise per-case line.
    print()
    for r in results:
        print(f"{r['fixture_key']:14s}  stage={r['stage']}  "
              f"http={r['status_code']}  "
              f"agent1={r.get('agent1_status','—')}  "
              f"av={r.get('agent2_av_status','—')}  "
              f"ma={r.get('agent2_ma_status','—')}  "
              f"aggregate={r.get('review_aggregate_status','—')}  "
              f"av_diagrams={r.get('av_diagrams_detected','—')}  "
              f"ma_count={r.get('ma_alignment_count','—')}  "
              f"warnings={len(r.get('processing_warnings', []))}")


if __name__ == "__main__":
    main()
