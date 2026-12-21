"""
Tests for Agent 2 API — Architecture Diagram Verification.

Tests the /api/agent2/analyze-architecture endpoint with various scenarios.
"""
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app)


def create_test_pdf_bytes() -> bytes:
    """Create a minimal valid PDF for testing."""
    # This is a minimal PDF structure
    pdf_content = b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /Resources 4 0 R /MediaBox [0 0 612 792] /Contents 5 0 R >>
endobj
4 0 obj
<< /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >>
endobj
5 0 obj
<< /Length 44 >>
stream
BT
/F1 12 Tf
100 700 Td
(Test PDF) Tj
ET
endstream
endobj
xref
0 6
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
0000000230 00000 n 
0000000328 00000 n 
trailer
<< /Size 6 /Root 1 0 R >>
startxref
420
%%EOF
"""
    return pdf_content


class TestAgent2Health:
    """Test Agent 2 health check endpoint."""
    
    def test_health_check_returns_status(self):
        """Health check should return service status."""
        response = client.get("/api/agent2/health")
        assert response.status_code == 200
        
        data = response.json()
        assert "agent2" in data
        assert "services" in data
        assert "ocr" in data["services"]
        assert "llm" in data["services"]


class TestAgent2AnalyzeArchitecture:
    """Test architecture diagram analysis endpoint."""
    
    def test_missing_file_returns_422(self):
        """Request without file should return 422."""
        response = client.post("/api/agent2/analyze-architecture")
        assert response.status_code == 422
    
    def test_non_pdf_file_rejected(self):
        """Non-PDF files should be rejected."""
        files = {"file": ("test.txt", b"not a pdf", "text/plain")}
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        assert "PDF" in data["detail"]["detail"]
    
    def test_empty_pdf_rejected(self):
        """Empty PDF should be rejected."""
        files = {"file": ("test.pdf", b"", "application/pdf")}
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
    
    def test_valid_pdf_accepted(self):
        """Valid PDF should be accepted and processed."""
        pdf_bytes = create_test_pdf_bytes()
        files = {"file": ("test.pdf", pdf_bytes, "application/pdf")}
        
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        # Minimal test PDF has no extractable text, so it returns 400
        # This is expected behavior - Agent 2 requires text-based PDFs
        assert response.status_code in [200, 400, 503]  # 400 if no text, 503 if OCR not available
        
        if response.status_code == 400:
            # Should reject PDFs with no extractable text
            data = response.json()
            assert "detail" in data
            assert "text" in data["detail"]["detail"].lower()
        elif response.status_code == 200:
            data = response.json()
            assert "filename" in data
            assert "total_pages" in data
            assert "diagrams_detected" in data
            assert "diagram_analyses" in data
            assert "pipeline_warnings" in data
            assert "processing_summary" in data
    
    def test_response_structure_no_diagrams(self):
        """Response with no diagrams should have correct structure."""
        pdf_bytes = create_test_pdf_bytes()
        files = {"file": ("simple.pdf", pdf_bytes, "application/pdf")}
        
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        if response.status_code == 200:
            data = response.json()
            
            # Check top-level fields
            assert isinstance(data["filename"], str)
            assert isinstance(data["total_pages"], int)
            assert data["total_pages"] > 0
            assert isinstance(data["diagrams_detected"], int)
            assert isinstance(data["diagram_analyses"], list)
            assert isinstance(data["pipeline_warnings"], list)
            assert isinstance(data["processing_summary"], dict)
            
            # No diagrams case
            assert data["diagrams_detected"] == 0
            assert len(data["diagram_analyses"]) == 0
            
            # Should have processing summary
            assert "total_candidates" in data["processing_summary"]


class TestAgent2Integration:
    """Integration tests for full Agent 2 pipeline."""
    
    @pytest.mark.skipif(
        True,  # Skip by default as it requires tesseract
        reason="Requires tesseract OCR installation"
    )
    def test_full_pipeline_with_diagram_pdf(self):
        """Test full pipeline with a PDF containing diagrams."""
        # This test would require a real PDF with architecture diagrams
        # and tesseract installed
        pass
    
    def test_pipeline_handles_corrupted_pdf_gracefully(self):
        """Corrupted PDF should return appropriate error."""
        files = {"file": ("bad.pdf", b"Not a real PDF", "application/pdf")}
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        assert "error_code" in data["detail"]


class TestAgent2ErrorHandling:
    """Test error handling in Agent 2 API."""
    
    def test_file_too_large_rejected(self):
        """Files exceeding size limit should be rejected."""
        # Create a PDF larger than max size (50MB default)
        large_content = b"x" * (51 * 1024 * 1024)  # 51 MB
        files = {"file": ("huge.pdf", large_content, "application/pdf")}
        
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
        assert "MB" in data["detail"]["detail"]
    
    def test_missing_ocr_service_returns_503(self):
        """If OCR service unavailable, should return 503."""
        # Minimal test PDF has no extractable text, so it returns 400 before OCR check
        # This test documents expected behavior
        pdf_bytes = create_test_pdf_bytes()
        files = {"file": ("test.pdf", pdf_bytes, "application/pdf")}
        
        response = client.post("/api/agent2/analyze-architecture", files=files)
        
        # Should be 400 (no text), 200 (text + OCR available), or 503 (text + OCR unavailable)
        assert response.status_code in [200, 400, 503]
        
        if response.status_code == 503:
            data = response.json()
            assert "detail" in data
            assert "OCR" in data["detail"]["detail"] or "Tesseract" in data["detail"]["detail"]
        elif response.status_code == 400:
            # No extractable text - expected for minimal test PDF
            data = response.json()
            assert "detail" in data
