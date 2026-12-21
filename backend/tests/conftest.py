"""
Pytest configuration and shared fixtures for ReviewerLens Gate 1 tests.

Fixtures defined here are available to every test module automatically.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

# Absolute path to the fixtures directory so every test can locate test PDFs.
FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def client() -> TestClient:
    """
    A FastAPI TestClient that is created once per test session and reused.
    Using scope="session" avoids repeated app startup overhead.
    """
    return TestClient(app)


@pytest.fixture(scope="session")
def single_page_pdf_bytes() -> bytes:
    """Raw bytes of the single-page PDF fixture."""
    return (FIXTURES_DIR / "single_page.pdf").read_bytes()


@pytest.fixture(scope="session")
def multi_page_pdf_bytes() -> bytes:
    """Raw bytes of the four-page PDF fixture."""
    return (FIXTURES_DIR / "multi_page.pdf").read_bytes()


@pytest.fixture(scope="session")
def sparse_text_pdf_bytes() -> bytes:
    """
    Raw bytes of the three-page fixture where page 2 has no text.
    Used to test PARTIAL extraction status.
    """
    return (FIXTURES_DIR / "sparse_text.pdf").read_bytes()


@pytest.fixture(scope="session")
def sample_literature_pdf_bytes() -> bytes:
    """
    Raw bytes of a real, five-page student project report PDF used to
    reproduce and regression-test the objective/reference extraction bugs
    reported against Agent 1 (wrapped-line objectives, bracket-numbered
    reference splitting). Sourced from the user-provided sample report.
    """
    return (FIXTURES_DIR / "literature_survey_test_report.pdf").read_bytes()
