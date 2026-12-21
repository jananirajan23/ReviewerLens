"""
Metadata Fallback Tests — DOI extraction and PDF metadata parsing.

Tests cover:
- DOI extraction from various reference formats
- PDF metadata parsing (author, year, title, venue)
- Fallback behavior when Semantic Scholar fails
- Distinction between semantic_scholar, pdf_extracted, and unavailable sources
"""

import pytest
from unittest.mock import Mock, patch
import httpx

from app.schemas.literature import ReferenceEntry
from app.services.metadata_service import (
    SemanticScholarProvider,
    _parse_metadata_from_reference_text,
)
from app.api.agent1 import _extract_doi_from_text


# ══════════════════════════════════════════════════════════════════════════════
# DOI Extraction Tests
# ══════════════════════════════════════════════════════════════════════════════


class TestDOIExtraction:
    """Test DOI extraction from reference text."""

    def test_doi_with_doi_prefix(self):
        text = "Smith, J. (2023). Paper Title. Journal Name. doi:10.1234/example.567"
        doi = _extract_doi_from_text(text)
        assert doi == "10.1234/example.567"

    def test_doi_with_DOI_prefix_uppercase(self):
        text = "Author, A. (2022). Title. DOI: 10.5678/test.abc"
        doi = _extract_doi_from_text(text)
        assert doi == "10.5678/test.abc"

    def test_doi_with_url(self):
        text = "Jones, K. (2021). Work. https://doi.org/10.9999/paper.123"
        doi = _extract_doi_from_text(text)
        assert doi == "10.9999/paper.123"

    def test_doi_with_http_url(self):
        text = "Brown, B. Paper. http://doi.org/10.1111/article"
        doi = _extract_doi_from_text(text)
        assert doi == "10.1111/article"

    def test_doi_without_prefix(self):
        text = "Reference with 10.1234/journal.2023.456 embedded"
        doi = _extract_doi_from_text(text)
        assert doi == "10.1234/journal.2023.456"

    def test_doi_with_trailing_punctuation(self):
        text = "Paper Title. doi:10.1234/example.567."
        doi = _extract_doi_from_text(text)
        assert doi == "10.1234/example.567"

    def test_no_doi_in_text(self):
        text = "Smith, J. (2023). No DOI here."
        doi = _extract_doi_from_text(text)
        assert doi is None

    def test_doi_with_complex_suffix(self):
        text = "doi:10.1038/s41586-020-2649-2"
        doi = _extract_doi_from_text(text)
        assert doi == "10.1038/s41586-020-2649-2"


# ══════════════════════════════════════════════════════════════════════════════
# PDF Metadata Parsing Tests
# ══════════════════════════════════════════════════════════════════════════════


class TestPDFMetadataParsing:
    """Test extraction of metadata from reference raw text."""

    def test_parse_standard_format_with_all_fields(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Smith, J., & Jones, K. (2023). Deep Learning for Computer Vision. "
                     "IEEE Conference on Computer Vision and Pattern Recognition.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.retrieval_success is True
        assert meta.retrieval_source == "pdf_extracted"
        assert meta.year == 2023
        assert meta.authors is not None
        assert len(meta.authors) >= 1
        assert "Smith" in meta.authors[0]
        assert meta.title is not None
        assert "Deep Learning" in meta.title
        assert meta.venue is not None
        assert "IEEE" in meta.venue

    def test_parse_year_only(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Anonymous. Some work from 2020 with minimal structure.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.retrieval_success is True
        assert meta.year == 2020

    def test_parse_author_and_year(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Johnson, A. B. (2019). Title not clearly delimited.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.retrieval_success is True
        assert meta.year == 2019
        assert meta.authors is not None
        assert "Johnson" in meta.authors[0]

    def test_parse_with_ieee_venue(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Author, X. (2022). Paper Title. IEEE Transactions on Pattern Analysis and Machine Intelligence.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.venue is not None
        # Venue regex captures the IEEE publication name
        assert "IEEE" in meta.venue or "Pattern Analysis" in meta.venue

    def test_parse_with_acm_venue(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Writer, Y. (2021). Work. ACM Conference on Human Factors in Computing Systems.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.venue is not None
        # Venue regex captures ACM publication name
        assert "ACM" in meta.venue or "Human Factors" in meta.venue

    def test_parse_with_proceedings_venue(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Lee, S. (2020). Title. In Proceedings of the International Conference on Machine Learning.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.venue is not None
        assert "Proceedings" in meta.venue or "International Conference" in meta.venue

    def test_parse_preserves_doi(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Smith, J. (2023). Title.",
            doi="10.1234/test",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.doi == "10.1234/test"

    def test_parse_no_abstract_or_url(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Author, A. (2023). Title. Venue.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        # These fields are never available from reference text
        assert meta.abstract is None
        assert meta.url is None

    def test_parse_minimal_reference_fails_gracefully(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Too short.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.retrieval_success is False
        assert meta.retrieval_source == "pdf_extracted"
        assert meta.retrieval_note is not None

    def test_parse_no_year_extracts_other_fields(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Author, B. Title of Paper. Journal of Something.",
        )
        meta = _parse_metadata_from_reference_text(ref)
        
        # Should succeed if it extracts author or venue
        if meta.retrieval_success:
            assert meta.year is None
            assert meta.authors is not None or meta.venue is not None


# ══════════════════════════════════════════════════════════════════════════════
# Semantic Scholar Fallback Tests
# ══════════════════════════════════════════════════════════════════════════════


class TestSemanticScholarFallback:
    """Test that SemanticScholarProvider falls back to PDF extraction on failure."""

    def test_fallback_on_429_rate_limit(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Smith, J. (2023). Test Paper. IEEE Conference.",
        )
        
        with patch('httpx.get') as mock_get:
            mock_get.side_effect = httpx.HTTPStatusError(
                "429",
                request=Mock(),
                response=Mock(status_code=429),
            )
            
            result = provider.retrieve(ref)
            
            # Should fall back to PDF extraction
            assert result.retrieval_source == "pdf_extracted"
            assert result.year == 2023

    def test_fallback_on_timeout(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Author, K. (2022). Paper Title.",
        )
        
        with patch('httpx.get') as mock_get:
            mock_get.side_effect = httpx.TimeoutException("Request timeout")
            
            result = provider.retrieve(ref)
            
            assert result.retrieval_source == "pdf_extracted"
            assert result.year == 2022

    def test_fallback_on_network_error(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Lee, M. (2021). Network Test.",
        )
        
        with patch('httpx.get') as mock_get:
            mock_get.side_effect = httpx.NetworkError("Connection failed")
            
            result = provider.retrieve(ref)
            
            assert result.retrieval_source == "pdf_extracted"
            assert result.year == 2021

    def test_fallback_on_404_not_found(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Jones, P. (2020). Obscure Paper.",
            doi="10.9999/nonexistent",
        )
        
        with patch('httpx.get') as mock_get:
            mock_response = Mock()
            mock_response.status_code = 404
            mock_get.return_value = mock_response
            
            result = provider.retrieve(ref)
            
            assert result.retrieval_source == "pdf_extracted"
            assert result.year == 2020

    def test_fallback_on_unsuccessful_title_match(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Brown, T. (2019). Actual Title Here. Conference.",
        )
        
        with patch('httpx.get') as mock_get:
            # Mock a search response with non-matching title
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "data": [{
                    "title": "Completely Different Paper",
                    "authors": [],
                    "year": 2019,
                }]
            }
            mock_get.return_value = mock_response
            
            result = provider.retrieve(ref)
            
            # Should fall back because title doesn't match
            assert result.retrieval_source == "pdf_extracted"

    def test_no_fallback_on_successful_retrieval(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Smith, J. (2023). Deep Learning Methods for Computer Vision Applications. IEEE CVPR.",
        )
        
        with patch('httpx.get') as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "data": [{
                    "title": "Deep Learning Methods for Computer Vision",
                    "authors": [{"name": "Jane Smith"}],
                    "year": 2023,
                    "venue": "IEEE CVPR",
                    "externalIds": {},
                    "url": "https://example.com",
                }]
            }
            mock_get.return_value = mock_response
            
            result = provider.retrieve(ref)
            
            # Should use Semantic Scholar data (title has enough overlapping words)
            assert result.retrieval_source == "semantic_scholar"
            assert result.retrieval_success is True


# ══════════════════════════════════════════════════════════════════════════════
# Unavailable Metadata Test
# ══════════════════════════════════════════════════════════════════════════════


class TestUnavailableMetadata:
    """Test that metadata is marked unavailable when both sources fail."""

    def test_unavailable_when_pdf_parsing_fails(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="x",  # Too short to extract anything
        )
        
        meta = _parse_metadata_from_reference_text(ref)
        
        assert meta.retrieval_success is False
        assert meta.retrieval_source == "pdf_extracted"
        assert meta.year is None
        assert meta.authors is None
        assert meta.title is None


# ══════════════════════════════════════════════════════════════════════════════
# Metadata Source Distinction Test
# ══════════════════════════════════════════════════════════════════════════════


class TestMetadataSourceDistinction:
    """Verify clear distinction between metadata sources."""

    def test_semantic_scholar_source_on_success(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(
            index=1,
            raw_text="Author, A. (2023). Testing Machine Learning Algorithms for Natural Language Processing."
        )
        
        with patch('httpx.get') as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "data": [{
                    "title": "Testing Machine Learning Algorithms for Natural Language Processing",
                    "authors": [{"name": "Author"}],
                    "year": 2023,
                    "externalIds": {},
                }]
            }
            mock_get.return_value = mock_response
            
            result = provider.retrieve(ref)
            # Title has sufficient overlap (Testing, Machine, Learning, Algorithms, Natural, Language, Processing)
            assert result.retrieval_source == "semantic_scholar"

    def test_pdf_extracted_source_on_fallback(self):
        provider = SemanticScholarProvider()
        ref = ReferenceEntry(index=1, raw_text="Test (2023)")
        
        with patch('httpx.get') as mock_get:
            mock_get.side_effect = Exception("Network error")
            
            result = provider.retrieve(ref)
            assert result.retrieval_source == "pdf_extracted"

    def test_pdf_extracted_never_claims_external_verification(self):
        ref = ReferenceEntry(
            index=1,
            raw_text="Smith, J. (2023). Title. Venue.",
        )
        
        meta = _parse_metadata_from_reference_text(ref)
        
        # PDF-extracted metadata must never be marked as semantic_scholar
        assert meta.retrieval_source == "pdf_extracted"
        assert meta.retrieval_source != "semantic_scholar"
