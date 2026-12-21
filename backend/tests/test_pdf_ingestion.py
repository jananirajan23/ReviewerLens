"""
Gate 1 — PDF ingestion tests.

Test coverage
─────────────
Test 1  valid_pdf_extraction          — single-page PDF, happy path.
Test 2  invalid_file_type_rejected    — non-PDF extension rejected at API level.
Test 3  empty_bytes_rejected          — zero-byte upload rejected gracefully.
Test 4  multi_page_pdf_extraction     — four-page PDF, page separation verified.
Test 5  sparse_text_pdf_partial_status — page with no text produces PARTIAL status
                                         without crashing.

Each test exercises both layers:
  • The ingestion service directly (unit-level).
  • The HTTP endpoint via TestClient (integration-level).
"""

import io

import pytest
from fastapi.testclient import TestClient

from app.schemas.document import ExtractionStatus
from app.services.pdf_ingestion import DocumentIngestionError, extract_document

UPLOAD_URL = "/api/documents/upload"


# ══════════════════════════════════════════════════════════════════════════════
# Test 1 — Valid single-page PDF
# ══════════════════════════════════════════════════════════════════════════════


class TestValidPdfExtraction:
    """A well-formed single-page PDF should be extracted cleanly."""

    def test_service_returns_extracted_document(self, single_page_pdf_bytes: bytes) -> None:
        doc = extract_document(single_page_pdf_bytes, "single_page.pdf")

        assert doc.filename == "single_page.pdf"
        assert doc.page_count == 1
        assert len(doc.pages) == 1

    def test_service_extracts_text(self, single_page_pdf_bytes: bytes) -> None:
        doc = extract_document(single_page_pdf_bytes, "single_page.pdf")

        assert doc.extracted_text.strip() != ""
        assert doc.pages[0].text.strip() != ""

    def test_service_status_is_success(self, single_page_pdf_bytes: bytes) -> None:
        doc = extract_document(single_page_pdf_bytes, "single_page.pdf")

        assert doc.extraction_metadata.extraction_status == ExtractionStatus.SUCCESS

    def test_service_page_has_text_flag(self, single_page_pdf_bytes: bytes) -> None:
        doc = extract_document(single_page_pdf_bytes, "single_page.pdf")

        assert doc.pages[0].has_text is True
        assert doc.pages[0].char_count > 0

    def test_service_metadata_counts(self, single_page_pdf_bytes: bytes) -> None:
        doc = extract_document(single_page_pdf_bytes, "single_page.pdf")
        meta = doc.extraction_metadata

        assert meta.total_pages == 1
        assert meta.pages_with_text == 1
        assert meta.pages_without_text == 0
        assert meta.total_char_count > 0

    def test_api_returns_200(self, client: TestClient, single_page_pdf_bytes: bytes) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("single_page.pdf", io.BytesIO(single_page_pdf_bytes), "application/pdf")},
        )
        assert response.status_code == 200

    def test_api_response_shape(self, client: TestClient, single_page_pdf_bytes: bytes) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("single_page.pdf", io.BytesIO(single_page_pdf_bytes), "application/pdf")},
        )
        body = response.json()
        assert body["filename"] == "single_page.pdf"
        assert body["page_count"] == 1
        assert isinstance(body["pages"], list)
        assert len(body["pages"]) == 1
        assert body["extraction_metadata"]["extraction_status"] == "success"


# ══════════════════════════════════════════════════════════════════════════════
# Test 2 — Invalid file type
# ══════════════════════════════════════════════════════════════════════════════


class TestInvalidFileTypeRejected:
    """Files with a non-PDF extension must be rejected before any extraction."""

    def test_txt_extension_rejected(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("document.txt", io.BytesIO(b"not a pdf"), "text/plain")},
        )
        assert response.status_code == 400

    def test_txt_extension_error_code(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("document.txt", io.BytesIO(b"not a pdf"), "text/plain")},
        )
        body = response.json()
        # FastAPI wraps our dict in {"detail": ...}
        assert body["detail"]["error_code"] == "INVALID_EXTENSION"

    def test_docx_extension_rejected(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("report.docx", io.BytesIO(b"fake docx content"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert response.status_code == 400

    def test_no_extension_rejected(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("noextension", io.BytesIO(b"%PDF-fake"), "application/octet-stream")},
        )
        assert response.status_code == 400

    def test_pdf_extension_but_corrupt_content_gives_different_error(
        self, client: TestClient
    ) -> None:
        """A .pdf extension with garbage bytes should fail with INVALID_PDF, not INVALID_EXTENSION."""
        response = client.post(
            UPLOAD_URL,
            files={"file": ("corrupt.pdf", io.BytesIO(b"this is not a real pdf"), "application/pdf")},
        )
        assert response.status_code == 400
        body = response.json()
        assert body["detail"]["error_code"] == "INVALID_PDF"


# ══════════════════════════════════════════════════════════════════════════════
# Test 3 — Empty / corrupt PDF
# ══════════════════════════════════════════════════════════════════════════════


class TestEmptyAndCorruptPdfHandledGracefully:
    """Zero-byte files and corrupt content must be rejected with clear errors."""

    def test_service_raises_on_empty_bytes(self) -> None:
        with pytest.raises(DocumentIngestionError) as exc_info:
            extract_document(b"", "empty.pdf")
        assert exc_info.value.error_code == "EMPTY_PDF"

    def test_service_raises_on_corrupt_bytes(self) -> None:
        with pytest.raises(DocumentIngestionError) as exc_info:
            extract_document(b"definitely not a pdf", "corrupt.pdf")
        assert exc_info.value.error_code == "INVALID_PDF"

    def test_api_rejects_empty_file(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("empty.pdf", io.BytesIO(b""), "application/pdf")},
        )
        assert response.status_code == 400
        body = response.json()
        assert body["detail"]["error_code"] == "EMPTY_PDF"

    def test_api_rejects_corrupt_pdf(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("corrupt.pdf", io.BytesIO(b"garbage bytes 12345"), "application/pdf")},
        )
        assert response.status_code == 400
        body = response.json()
        assert body["detail"]["error_code"] == "INVALID_PDF"

    def test_error_response_has_detail_field(self, client: TestClient) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("empty.pdf", io.BytesIO(b""), "application/pdf")},
        )
        body = response.json()
        assert "detail" in body["detail"]
        assert isinstance(body["detail"]["detail"], str)
        assert len(body["detail"]["detail"]) > 0


# ══════════════════════════════════════════════════════════════════════════════
# Test 4 — Multi-page PDF
# ══════════════════════════════════════════════════════════════════════════════


class TestMultiPagePdfExtraction:
    """Every page of a multi-page PDF must be represented separately."""

    def test_service_correct_page_count(self, multi_page_pdf_bytes: bytes) -> None:
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        assert doc.page_count == 4
        assert len(doc.pages) == 4

    def test_service_pages_are_ordered(self, multi_page_pdf_bytes: bytes) -> None:
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        for expected_number, page in enumerate(doc.pages, start=1):
            assert page.page_number == expected_number

    def test_service_each_page_has_text(self, multi_page_pdf_bytes: bytes) -> None:
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        for page in doc.pages:
            assert page.has_text is True, f"Page {page.page_number} unexpectedly has no text"
            assert page.char_count > 0

    def test_service_pages_have_distinct_content(self, multi_page_pdf_bytes: bytes) -> None:
        """Each page should mention its own page number, confirming content separation."""
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        for page in doc.pages:
            assert str(page.page_number) in page.text, (
                f"Page {page.page_number} text does not reference its own page number"
            )

    def test_service_full_text_contains_all_pages(self, multi_page_pdf_bytes: bytes) -> None:
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        for i in range(1, 5):
            assert str(i) in doc.extracted_text

    def test_service_status_is_success(self, multi_page_pdf_bytes: bytes) -> None:
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        assert doc.extraction_metadata.extraction_status == ExtractionStatus.SUCCESS

    def test_service_metadata_counts(self, multi_page_pdf_bytes: bytes) -> None:
        doc = extract_document(multi_page_pdf_bytes, "multi_page.pdf")
        meta = doc.extraction_metadata
        assert meta.total_pages == 4
        assert meta.pages_with_text == 4
        assert meta.pages_without_text == 0

    def test_api_returns_correct_page_count(
        self, client: TestClient, multi_page_pdf_bytes: bytes
    ) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("multi_page.pdf", io.BytesIO(multi_page_pdf_bytes), "application/pdf")},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["page_count"] == 4
        assert len(body["pages"]) == 4

    def test_api_page_numbers_in_response(
        self, client: TestClient, multi_page_pdf_bytes: bytes
    ) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("multi_page.pdf", io.BytesIO(multi_page_pdf_bytes), "application/pdf")},
        )
        body = response.json()
        page_numbers = [p["page_number"] for p in body["pages"]]
        assert page_numbers == [1, 2, 3, 4]


# ══════════════════════════════════════════════════════════════════════════════
# Test 5 — PDF with a page containing little/no text
# ══════════════════════════════════════════════════════════════════════════════


class TestSparseTextPdfExtractionQuality:
    """
    A PDF where some pages have no text must not crash.
    The extraction quality metadata must accurately reflect the situation.
    """

    def test_service_does_not_crash(self, sparse_text_pdf_bytes: bytes) -> None:
        # Should complete without raising any exception.
        doc = extract_document(sparse_text_pdf_bytes, "sparse_text.pdf")
        assert doc is not None

    def test_service_correct_page_count(self, sparse_text_pdf_bytes: bytes) -> None:
        doc = extract_document(sparse_text_pdf_bytes, "sparse_text.pdf")
        assert doc.page_count == 3
        assert len(doc.pages) == 3

    def test_service_status_is_partial(self, sparse_text_pdf_bytes: bytes) -> None:
        doc = extract_document(sparse_text_pdf_bytes, "sparse_text.pdf")
        assert doc.extraction_metadata.extraction_status == ExtractionStatus.PARTIAL

    def test_service_pages_with_and_without_text_counted(
        self, sparse_text_pdf_bytes: bytes
    ) -> None:
        doc = extract_document(sparse_text_pdf_bytes, "sparse_text.pdf")
        meta = doc.extraction_metadata
        # Fixture: page 1 has text, page 2 is blank, page 3 has text.
        assert meta.pages_with_text == 2
        assert meta.pages_without_text == 1

    def test_service_blank_page_has_text_false(self, sparse_text_pdf_bytes: bytes) -> None:
        doc = extract_document(sparse_text_pdf_bytes, "sparse_text.pdf")
        blank_page = doc.pages[1]  # page 2 (0-based index 1)
        assert blank_page.page_number == 2
        assert blank_page.has_text is False

    def test_service_text_pages_have_text_true(self, sparse_text_pdf_bytes: bytes) -> None:
        doc = extract_document(sparse_text_pdf_bytes, "sparse_text.pdf")
        assert doc.pages[0].has_text is True   # page 1
        assert doc.pages[2].has_text is True   # page 3

    def test_api_returns_200_not_error(
        self, client: TestClient, sparse_text_pdf_bytes: bytes
    ) -> None:
        """PARTIAL extraction is not an error — the endpoint must return 200."""
        response = client.post(
            UPLOAD_URL,
            files={"file": ("sparse_text.pdf", io.BytesIO(sparse_text_pdf_bytes), "application/pdf")},
        )
        assert response.status_code == 200

    def test_api_reports_partial_status(
        self, client: TestClient, sparse_text_pdf_bytes: bytes
    ) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("sparse_text.pdf", io.BytesIO(sparse_text_pdf_bytes), "application/pdf")},
        )
        body = response.json()
        assert body["extraction_metadata"]["extraction_status"] == "partial"

    def test_api_blank_page_has_text_false(
        self, client: TestClient, sparse_text_pdf_bytes: bytes
    ) -> None:
        response = client.post(
            UPLOAD_URL,
            files={"file": ("sparse_text.pdf", io.BytesIO(sparse_text_pdf_bytes), "application/pdf")},
        )
        body = response.json()
        blank_page = body["pages"][1]
        assert blank_page["has_text"] is False
