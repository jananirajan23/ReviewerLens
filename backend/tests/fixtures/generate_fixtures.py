"""
Fixture generator for ReviewerLens Gate 1 tests.

Run this script once to produce the small PDF test files used by the test
suite.  The files are committed to the repository so tests can run offline
without regenerating them.

Usage (from backend/ directory):
    python tests/fixtures/generate_fixtures.py
"""

from pathlib import Path
import fitz  # PyMuPDF

FIXTURES_DIR = Path(__file__).parent


def _save(doc: fitz.Document, name: str) -> None:
    path = FIXTURES_DIR / name
    doc.save(str(path))
    doc.close()
    print(f"  Created: {path.name}")


def make_single_page_pdf() -> None:
    """One page, clear text content."""
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (72, 100),
        "ReviewerLens Test Document\n\nThis is a single-page PDF fixture.\n"
        "It is used by Test 1 to verify basic successful extraction.",
        fontsize=12,
    )
    _save(doc, "single_page.pdf")


def make_multi_page_pdf() -> None:
    """Four pages, each with distinct content so page separation is verifiable."""
    doc = fitz.open()
    for i in range(1, 5):
        page = doc.new_page()
        page.insert_text(
            (72, 100),
            f"Page {i} of 4\n\nThis is page {i} of the multi-page fixture.\n"
            f"Each page carries unique content so the test can verify\n"
            f"that page-level extraction preserves order and separation.",
            fontsize=12,
        )
    _save(doc, "multi_page.pdf")


def make_sparse_text_pdf() -> None:
    """
    Three pages: pages 1 and 3 have normal text; page 2 has no text at all
    (simulates a scanned image page).  Produces ExtractionStatus.PARTIAL.
    """
    doc = fitz.open()

    # Page 1 — has text
    p1 = doc.new_page()
    p1.insert_text((72, 100), "Page 1: This page contains normal extractable text.", fontsize=12)

    # Page 2 — intentionally blank (no insert_text call)
    doc.new_page()

    # Page 3 — has text
    p3 = doc.new_page()
    p3.insert_text((72, 100), "Page 3: This page also contains normal extractable text.", fontsize=12)

    _save(doc, "sparse_text.pdf")


if __name__ == "__main__":
    print("Generating PDF fixtures...")
    make_single_page_pdf()
    make_multi_page_pdf()
    make_sparse_text_pdf()
    print("Done.")
