"""Deterministic regression snapshots for POST /api/documents/upload.

These tests freeze the live response of /api/documents/upload against the three
on-disk fixtures that already ship with the project. They are LLM-free and
OCR-free, so the comparison is byte-exact.

Set UPDATE_SNAPSHOTS=1 to regenerate the stored snapshots when a planned
behavior change lands. Re-generation must be reviewed as part of the PR that
changes the behavior.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"
SNAPSHOT_DIR = Path(__file__).resolve().parent

FIXTURES = ["single_page.pdf", "multi_page.pdf", "sparse_text.pdf"]


def _snapshot_path(fixture_name: str) -> Path:
    stem = fixture_name.rsplit(".", 1)[0]
    return SNAPSHOT_DIR / f"documents_upload__{stem}.json"


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.mark.parametrize("fixture_name", FIXTURES)
def test_documents_upload_regression(client: TestClient, fixture_name: str) -> None:
    pdf_bytes = (FIXTURES_DIR / fixture_name).read_bytes()
    fixture_sha = hashlib.sha256(pdf_bytes).hexdigest()

    response = client.post(
        "/api/documents/upload",
        files={"file": (fixture_name, pdf_bytes, "application/pdf")},
    )

    live = {
        "endpoint": "POST /api/documents/upload",
        "fixture": fixture_name,
        "fixture_sha256": fixture_sha,
        "status_code": response.status_code,
        "response": response.json(),
    }

    snap_path = _snapshot_path(fixture_name)

    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        stored = {
            **live,
            "environment_note": (
                "Captured under pymupdf 2.3 (requirements.txt pins 1.24.5 which "
                "has no Python 3.14 wheel). If future runs change pymupdf, these "
                "snapshots must be regenerated once and the change audited."
            ),
        }
        snap_path.write_text(
            json.dumps(stored, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        pytest.skip(f"Regenerated snapshot: {snap_path.name}")

    assert snap_path.exists(), f"Snapshot file missing: {snap_path}"

    stored = json.loads(snap_path.read_text(encoding="utf-8"))

    assert live["fixture_sha256"] == stored["fixture_sha256"], (
        f"Fixture bytes changed for {fixture_name}; refusing to compare response "
        "against a snapshot taken against different input."
    )
    assert live["status_code"] == stored["status_code"]
    assert live["response"] == stored["response"], (
        f"Response drift for {fixture_name}. "
        "If the change is intentional, re-run with UPDATE_SNAPSHOTS=1 and review "
        "the diff in the same PR as the behavior change."
    )
