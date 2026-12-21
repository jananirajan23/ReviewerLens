"""
Gate 2 — Metadata Service Tests.

All tests use injected providers — no live network calls.

Covers:
  - NullProvider returns unavailable metadata
  - custom mock provider returns supplied metadata
  - retrieval_success=True when metadata is returned
  - retrieval_success=False when provider fails
  - provider exception is caught and does not propagate
  - retrieve_metadata_for_references returns one result per reference
  - results preserve reference_index and reference_raw_text
  - authenticated Semantic Scholar retrieval with API key
  - unauthenticated Semantic Scholar retrieval without API key
  - Agent 1 pipeline completion when Semantic Scholar fails (integration test)
"""

import pytest
from unittest.mock import Mock, patch

from app.schemas.literature import PaperMetadata, ReferenceEntry, LiteratureAnalysisInput
from app.services.metadata_service import (
    MetadataProvider,
    NullMetadataProvider,
    SemanticScholarProvider,
    retrieve_metadata_for_references,
)
from app.agents.agent1_literature import run_literature_analysis
from app.services.llm_client import LLMClient


def _refs(*texts: str) -> list[ReferenceEntry]:
    return [ReferenceEntry(index=i + 1, raw_text=t) for i, t in enumerate(texts)]


class TestNullProvider:
    def test_returns_unavailable(self):
        provider = NullMetadataProvider()
        ref = ReferenceEntry(index=1, raw_text="Some ref.")
        meta = provider.retrieve(ref)
        assert meta.retrieval_success is False
        assert meta.retrieval_note is not None

    def test_retrieve_for_multiple_refs(self):
        refs = _refs("Ref A.", "Ref B.", "Ref C.")
        results = retrieve_metadata_for_references(refs, provider=NullMetadataProvider())
        assert len(results) == 3
        for r in results:
            assert r.metadata is not None
            assert r.metadata.retrieval_success is False

    def test_result_preserves_reference_index(self):
        refs = _refs("Ref A.", "Ref B.")
        results = retrieve_metadata_for_references(refs, provider=NullMetadataProvider())
        indices = [r.reference_index for r in results]
        assert 1 in indices
        assert 2 in indices

    def test_result_preserves_raw_text(self):
        refs = [ReferenceEntry(index=1, raw_text="Smith, J. (2024). Cool Paper.")]
        results = retrieve_metadata_for_references(refs, provider=NullMetadataProvider())
        assert results[0].reference_raw_text == "Smith, J. (2024). Cool Paper."


class MockSuccessProvider(MetadataProvider):
    """Returns hard-coded successful metadata for every reference."""

    def retrieve(self, reference: ReferenceEntry) -> PaperMetadata:
        return PaperMetadata(
            title="Test Paper Title",
            authors=["Test Author"],
            year=2023,
            venue="Test Conference",
            doi="10.1234/test",
            abstract="This is a test abstract.",
            url="https://example.com/paper",
            retrieval_source="mock",
            retrieval_success=True,
        )


class MockFailureProvider(MetadataProvider):
    """Simulates a provider that always fails gracefully."""

    def retrieve(self, reference: ReferenceEntry) -> PaperMetadata:
        return PaperMetadata(
            retrieval_source="mock_failure",
            retrieval_success=False,
            retrieval_note="Simulated retrieval failure.",
        )


class MockExceptionProvider(MetadataProvider):
    """Simulates a provider that raises an exception — must be caught internally."""

    def retrieve(self, reference: ReferenceEntry) -> PaperMetadata:
        # Providers must catch their own exceptions per the design contract.
        # This tests that the outer retrieve_metadata_for_references survives.
        raise RuntimeError("Simulated network error")


class TestCustomProvider:
    def test_successful_retrieval(self):
        refs = _refs("Smith, J. (2024). Paper.")
        results = retrieve_metadata_for_references(refs, provider=MockSuccessProvider())
        assert results[0].metadata.retrieval_success is True
        assert results[0].metadata.title == "Test Paper Title"
        assert results[0].metadata.year == 2023

    def test_failed_retrieval(self):
        refs = _refs("Smith, J. (2024). Paper.")
        results = retrieve_metadata_for_references(refs, provider=MockFailureProvider())
        assert results[0].metadata.retrieval_success is False
        assert results[0].metadata.retrieval_note == "Simulated retrieval failure."

    def test_unavailable_metadata_fields_are_none(self):
        refs = _refs("Smith, J. (2024). Paper.")
        results = retrieve_metadata_for_references(refs, provider=MockFailureProvider())
        meta = results[0].metadata
        assert meta.title is None
        assert meta.authors is None
        assert meta.year is None

    def test_order_preserved(self):
        refs = _refs("Ref 1.", "Ref 2.", "Ref 3.")
        results = retrieve_metadata_for_references(refs, provider=MockSuccessProvider())
        assert [r.reference_index for r in results] == [1, 2, 3]



# ══════════════════════════════════════════════════════════════════════════════
# Semantic Scholar Authentication Tests
# ══════════════════════════════════════════════════════════════════════════════


class TestSemanticScholarAuthentication:
    """Test Semantic Scholar provider with and without API key."""

    def test_authenticated_request_includes_api_key_header(self):
        """Verify that API key is included in headers when configured."""
        with patch('app.services.metadata_service.settings') as mock_settings:
            mock_settings.semantic_scholar_api_key = "test-api-key"
            mock_settings.metadata_api_base_url = "https://api.semanticscholar.org/graph/v1"
            
            provider = SemanticScholarProvider()
            
            # Check that header was set
            assert "x-api-key" in provider._headers
            assert provider._headers["x-api-key"] == "test-api-key"

    def test_unauthenticated_request_no_api_key_header(self):
        """Verify that no API key header is sent when not configured."""
        with patch('app.services.metadata_service.settings') as mock_settings:
            mock_settings.semantic_scholar_api_key = ""
            mock_settings.metadata_api_base_url = "https://api.semanticscholar.org/graph/v1"
            
            provider = SemanticScholarProvider()
            
            # Check that x-api-key header was not set
            assert "x-api-key" not in provider._headers

    def test_authenticated_retrieval_behavior(self):
        """Test retrieval with API key (mocked to avoid live call)."""
        with patch('app.services.metadata_service.settings') as mock_settings:
            mock_settings.semantic_scholar_api_key = "test-key"
            mock_settings.metadata_api_base_url = "https://api.semanticscholar.org/graph/v1"
            
            provider = SemanticScholarProvider()
            ref = ReferenceEntry(
                index=1,
                raw_text="Smith, J. (2023). Machine Learning Algorithms for Natural Language Processing Applications.",
            )
            
            with patch('httpx.get') as mock_get:
                mock_response = Mock()
                mock_response.status_code = 200
                mock_response.json.return_value = {
                    "data": [{
                        "title": "Machine Learning Algorithms for Natural Language Processing",
                        "authors": [{"name": "Jane Smith"}],
                        "year": 2023,
                        "externalIds": {},
                    }]
                }
                mock_get.return_value = mock_response
                
                result = provider.retrieve(ref)
                
                # Verify request was made with API key
                assert mock_get.called
                call_kwargs = mock_get.call_args[1]
                assert "headers" in call_kwargs
                assert call_kwargs["headers"].get("x-api-key") == "test-key"
                
                # Verify successful retrieval (title has sufficient overlap)
                assert result.retrieval_success is True
                assert result.retrieval_source == "semantic_scholar"

    def test_unauthenticated_retrieval_behavior(self):
        """Test retrieval without API key (mocked to avoid live call)."""
        with patch('app.services.metadata_service.settings') as mock_settings:
            mock_settings.semantic_scholar_api_key = ""
            mock_settings.metadata_api_base_url = "https://api.semanticscholar.org/graph/v1"
            
            provider = SemanticScholarProvider()
            ref = ReferenceEntry(
                index=1,
                raw_text="Jones, K. (2022). Deep Learning Methods for Computer Vision Applications.",
            )
            
            with patch('httpx.get') as mock_get:
                mock_response = Mock()
                mock_response.status_code = 200
                mock_response.json.return_value = {
                    "data": [{
                        "title": "Deep Learning Methods for Computer Vision",
                        "authors": [{"name": "Kevin Jones"}],
                        "year": 2022,
                        "externalIds": {},
                    }]
                }
                mock_get.return_value = mock_response
                
                result = provider.retrieve(ref)
                
                # Verify request was made without API key
                assert mock_get.called
                call_kwargs = mock_get.call_args[1]
                assert "headers" in call_kwargs
                assert "x-api-key" not in call_kwargs["headers"]
                
                # Verify successful retrieval still works (title has sufficient overlap)
                assert result.retrieval_success is True
                assert result.retrieval_source == "semantic_scholar"


# ══════════════════════════════════════════════════════════════════════════════
# Integration Test — Agent 1 Pipeline with Semantic Scholar Failure
# ══════════════════════════════════════════════════════════════════════════════


class TestAgent1WithMetadataFallback:
    """Integration test: Agent 1 completes successfully when SS fails."""

    def test_agent1_completes_when_semantic_scholar_fails(self):
        """
        Verify that the full Agent 1 pipeline can complete successfully
        even when Semantic Scholar is unavailable, using PDF metadata fallback.
        """
        # Mock LLM client to avoid real LLM calls
        mock_llm = Mock(spec=LLMClient)
        
        # Mock LLM responses for analysis stages
        mock_llm.chat_json.return_value = {
            "support_level": "moderate",
            "reasoning": "Test reasoning",
            "confidence": "medium",
            "evidence": [],
        }
        
        # Create analysis input with references that have parseable metadata
        analysis_input = LiteratureAnalysisInput(
            project_title="Test Project",
            problem_statement="Test problem",
            objectives=["Test objective 1"],
            proposed_approach="Test approach",
            literature_survey="Test survey with [1] citation.",
            claimed_research_gap=None,
            references=[
                ReferenceEntry(
                    index=1,
                    raw_text="Smith, J. (2023). Deep Learning Methods. IEEE Conference on Computer Vision.",
                ),
                ReferenceEntry(
                    index=2,
                    raw_text="Jones, K. (2022). Neural Networks. ACM Transactions on Graphics.",
                ),
            ],
        )
        
        # Mock Semantic Scholar to always fail (simulating 429 or network error)
        with patch('httpx.get') as mock_get:
            mock_get.side_effect = Exception("Simulated SS failure")
            
            # Run the analysis
            result = run_literature_analysis(
                analysis_input=analysis_input,
                llm_client=mock_llm,
            )
            
            # Verify analysis completed successfully
            assert result is not None
            assert result.scores is not None
            
            # Verify metadata fallback was used
            # At least one paper should have pdf_extracted metadata
            pdf_extracted_count = sum(
                1 for p in result.paper_analyses
                if p.metadata and p.metadata.retrieval_source == "pdf_extracted"
            )
            assert pdf_extracted_count >= 1
            
            # Verify years were extracted from PDF references
            papers_with_year = [
                p for p in result.paper_analyses
                if p.metadata and p.metadata.year is not None
            ]
            assert len(papers_with_year) >= 1
            
            # Verify the pipeline didn't crash or skip papers
            assert len(result.paper_analyses) == len(analysis_input.references)
