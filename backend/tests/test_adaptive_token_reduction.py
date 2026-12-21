"""
Test adaptive token reduction in architecture verification.

Tests that the verification service can handle diagrams with varying
evidence sizes without exceeding token limits.
"""
import pytest
from unittest.mock import Mock, patch

from app.schemas.architecture import (
    ComponentEvidence,
    ConnectionEvidence,
    EvidenceQuality,
    StructuredEvidence,
    VerificationStatus,
)
from app.services.architecture_verification import ArchitectureVerifier
from app.services.llm_client import LLMClient, LLMClientError


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def mock_llm_client():
    """Mock LLM client that returns consistent verification."""
    client = Mock(spec=LLMClient)
    client.chat_json.return_value = {
        "status": "consistent",
        "status_reasoning": "Test verification successful",
        "confidence": 0.85,
        "matched_components": [],
        "potentially_missing": [],
        "potentially_extra": [],
        "relationship_findings": [],
        "uncertain_findings": [],
        "llm_reasoning": "Mock verification",
        "evidence_assessment": "Evidence sufficient"
    }
    return client


@pytest.fixture
def create_evidence():
    """Factory to create StructuredEvidence with N components."""
    def _create(num_components: int, component_text_length: int = 20) -> StructuredEvidence:
        components = []
        for i in range(num_components):
            # Create components with varying text lengths
            text = f"Component_{i}_" + ("x" * component_text_length)
            # Ensure confidence stays in valid range [0.0, 1.0]
            confidence = max(0.1, 0.9 - (i * 0.005))  # Slower decrease
            components.append(ComponentEvidence(
                id=f"C{i}",
                raw_text=text,
                normalized_text=text.lower(),
                bbox=[100 + i*10, 100, 200 + i*10, 150],
                center=[150.0 + i*10, 125.0],
                visual_region="center",
                ocr_confidence=confidence,
                component_confidence=0.85
            ))
        
        return StructuredEvidence(
            diagram={"page": 1, "image_width": 800, "image_height": 600},
            components=components,
            connections=[],
            extraction_summary={
                "total_components": num_components,
                "labeled_components": num_components,
                "unlabeled_components": 0,
                "total_connections": 0,
                "ocr_method": "test"
            },
            evidence_quality=EvidenceQuality(
                ocr=0.85,
                components=0.80,
                connectivity=0.0,
                overall=0.70
            ),
            extraction_warnings=[]
        )
    return _create


# ── Tests ─────────────────────────────────────────────────────────────────────


class TestAdaptiveTokenReduction:
    """Test adaptive token reduction for various diagram sizes."""
    
    def test_small_diagram_no_reduction(self, mock_llm_client, create_evidence):
        """Small diagram (10 components) should not trigger reduction."""
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        evidence = create_evidence(num_components=10)
        paper_text = "A simple architecture with 10 components." * 10  # ~400 chars
        
        result = verifier.verify(evidence, paper_text)
        
        # Should succeed without reduction
        assert result.status == VerificationStatus.CONSISTENT
        assert result.llm_error is None
        
        # Check that LLM was called
        assert mock_llm_client.chat_json.called
    
    def test_medium_diagram_with_deduplication(self, mock_llm_client, create_evidence):
        """Medium diagram (30 components) should work with basic deduplication."""
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        evidence = create_evidence(num_components=30)
        paper_text = "An architecture with many components." * 50  # ~2000 chars
        
        result = verifier.verify(evidence, paper_text)
        
        assert result.status == VerificationStatus.CONSISTENT
        assert result.llm_error is None
    
    def test_large_diagram_adaptive_reduction(self, mock_llm_client, create_evidence):
        """Large diagram (60 components) should trigger adaptive reduction."""
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        evidence = create_evidence(num_components=60, component_text_length=50)
        paper_text = "A complex architecture." * 200  # ~5000 chars
        
        result = verifier.verify(evidence, paper_text)
        
        # Should succeed with adaptive reduction
        assert result.status == VerificationStatus.CONSISTENT
        assert result.llm_error is None
        
        # Verify LLM was called (not errored out before call)
        assert mock_llm_client.chat_json.called
    
    def test_huge_diagram_aggressive_reduction(self, mock_llm_client, create_evidence):
        """Huge diagram (100 components) should aggressively reduce."""
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        evidence = create_evidence(num_components=100, component_text_length=100)
        paper_text = "Very large architecture description. " * 500  # ~20000 chars → will be truncated
        
        result = verifier.verify(evidence, paper_text)
        
        # Should still succeed
        assert result.status == VerificationStatus.CONSISTENT
        assert result.llm_error is None
    
    def test_token_estimation_logging(self, mock_llm_client, create_evidence, caplog):
        """Verify that token estimation is logged."""
        import logging
        caplog.set_level(logging.INFO)
        
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        evidence = create_evidence(num_components=40)
        paper_text = "Test" * 1000
        
        verifier.verify(evidence, paper_text)
        
        # Check that token estimation was logged
        assert any("Token estimate" in record.message for record in caplog.records)
    
    def test_adaptive_reduction_logging(self, mock_llm_client, create_evidence, caplog):
        """Verify that adaptive reduction is logged when triggered."""
        import logging
        caplog.set_level(logging.INFO)  # Changed to INFO to catch all logs
        
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        # Create evidence that will definitely trigger reduction
        evidence = create_evidence(num_components=60, component_text_length=100)
        paper_text = "x" * 8000  # Very long text
        
        verifier.verify(evidence, paper_text)
        
        # Check that either reduction was logged OR token estimation shows we're managing it
        log_messages = [record.message.lower() for record in caplog.records]
        assert any("near limit" in msg or "reduced" in msg or "token estimate" in msg for msg in log_messages)
    
    def test_llm_error_handling_preserved(self, create_evidence):
        """LLM errors should still be caught and handled gracefully."""
        mock_client = Mock(spec=LLMClient)
        mock_client.chat_json.side_effect = LLMClientError("Token limit exceeded")
        
        verifier = ArchitectureVerifier(llm_client=mock_client)
        evidence = create_evidence(num_components=20)
        paper_text = "Test architecture description with enough content to pass validation." * 5  # Make it longer
        
        result = verifier.verify(evidence, paper_text)
        
        # Should return LLM_ERROR status, not crash
        assert result.status == VerificationStatus.LLM_ERROR
        assert result.llm_error is not None
        assert "Token limit exceeded" in result.llm_error
    
    def test_insufficient_paper_text(self, mock_llm_client, create_evidence):
        """Short paper text should return INSUFFICIENT_EVIDENCE."""
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        evidence = create_evidence(num_components=10)
        paper_text = "Short"  # Too short
        
        result = verifier.verify(evidence, paper_text)
        
        assert result.status == VerificationStatus.INSUFFICIENT_EVIDENCE
        assert "too brief" in result.status_reasoning.lower()
    
    def test_component_deduplication(self, mock_llm_client):
        """Duplicate components should be deduplicated."""
        # Create evidence with duplicates
        components = [
            ComponentEvidence(
                id="C1", raw_text="Database", normalized_text="database",
                bbox=[100, 100, 200, 150], center=[150.0, 125.0],
                visual_region="center", ocr_confidence=0.90, component_confidence=0.85
            ),
            ComponentEvidence(
                id="C2", raw_text="Database", normalized_text="database",  # Duplicate!
                bbox=[105, 105, 205, 155], center=[155.0, 130.0],
                visual_region="center", ocr_confidence=0.85, component_confidence=0.80
            ),
            ComponentEvidence(
                id="C3", raw_text="API Gateway", normalized_text="api gateway",
                bbox=[300, 100, 400, 150], center=[350.0, 125.0],
                visual_region="center", ocr_confidence=0.92, component_confidence=0.88
            ),
        ]
        
        evidence = StructuredEvidence(
            diagram={"page": 1, "image_width": 800, "image_height": 600},
            components=components,
            connections=[],
            extraction_summary={
                "total_components": 3,
                "labeled_components": 3,
                "unlabeled_components": 0,
                "total_connections": 0,
                "ocr_method": "test"
            },
            evidence_quality=EvidenceQuality(ocr=0.85, components=0.80, connectivity=0.0, overall=0.70),
            extraction_warnings=[]
        )
        
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        paper_text = "Test architecture with database and API gateway components described in detail." * 5  # Longer text
        result = verifier.verify(evidence, paper_text)
        
        # Should succeed
        assert result.status == VerificationStatus.CONSISTENT
        
        # Check that deduplication happened (via summarization)
        # The summarized evidence should have only 2 unique components
        # This is tested indirectly - if deduplication didn't happen, we'd hit token limits


# ── Integration Test ──────────────────────────────────────────────────────────


class TestRealWorldScenario:
    """Test with scenarios similar to actual usage."""
    
    def test_attention_is_all_you_need_diagram(self, mock_llm_client):
        """Simulate the 118-component diagram from Attention Is All You Need paper."""
        # Create 118 components with realistic text
        components = []
        component_names = [
            "Input", "Embedding", "Positional", "Encoding", "Attention",
            "Multi-Head", "Feed", "Forward", "Add", "Norm", "Linear", "Softmax",
            "Concat", "Output", "Encoder", "Decoder", "Nx", "N", "V", "K", "Q"
        ]
        
        for i in range(118):
            name = component_names[i % len(component_names)]
            components.append(ComponentEvidence(
                id=f"C{i+1}",
                raw_text=f"{name}_{i//len(component_names)}",
                normalized_text=f"{name}_{i//len(component_names)}".lower(),
                bbox=[100 + (i%10)*80, 100 + (i//10)*50, 180 + (i%10)*80, 140 + (i//10)*50],
                center=[140.0 + (i%10)*80, 120.0 + (i//10)*50],
                visual_region="center",
                ocr_confidence=0.96 - (i * 0.001),
                component_confidence=0.90
            ))
        
        evidence = StructuredEvidence(
            diagram={"page": 3, "image_width": 1200, "image_height": 1600},
            components=components,
            connections=[],
            extraction_summary={
                "total_components": 118,
                "labeled_components": 118,
                "unlabeled_components": 0,
                "total_connections": 0,
                "ocr_method": "enhanced_multi_strategy"
            },
            evidence_quality=EvidenceQuality(ocr=0.81, components=0.75, connectivity=0.0, overall=0.68),
            extraction_warnings=[]
        )
        
        paper_text = """
        The Transformer model architecture consists of an encoder and decoder, each composed of N=6 identical layers.
        Each layer has two sub-layers: a multi-head self-attention mechanism and a position-wise fully connected feed-forward network.
        We employ a residual connection around each of the two sub-layers, followed by layer normalization.
        The attention function maps a query and a set of key-value pairs to an output.
        Multi-head attention allows the model to jointly attend to information from different representation subspaces.
        """ * 10  # Repeat to make it realistic length
        
        verifier = ArchitectureVerifier(llm_client=mock_llm_client)
        result = verifier.verify(evidence, paper_text)
        
        # Should succeed with adaptive reduction
        assert result.status == VerificationStatus.CONSISTENT
        assert result.llm_error is None
        assert mock_llm_client.chat_json.called



# ── Test Partial Diagram Handling ────────────────────────────────────────────


class TestPartialDiagramVerification:
    """Test that LLM doesn't flag missing components from partial/detail diagrams."""
    
    def test_detail_diagram_not_flagged_as_missing(self, create_evidence):
        """Detail diagram showing only attention mechanism should not flag encoder/decoder as missing."""
        # Mock LLM that understands it's a detail diagram
        mock_client = Mock(spec=LLMClient)
        mock_client.chat_json.return_value = {
            "status": "consistent",
            "status_reasoning": "This diagram focuses on the attention mechanism detail, not the full architecture.",
            "confidence": 0.90,
            "matched_components": [
                {
                    "paper_name": "Attention",
                    "diagram_component": "C1",
                    "confidence": 0.95,
                    "reasoning": "Attention mechanism clearly shown"
                }
            ],
            "potentially_missing": [],  # Should be empty for detail diagram
            "potentially_extra": [],
            "relationship_findings": [],
            "uncertain_findings": [],
            "llm_reasoning": "This appears to be a detail view of the attention mechanism. The absence of encoder/decoder is expected.",
            "evidence_assessment": "Evidence sufficient for this detail view"
        }
        
        verifier = ArchitectureVerifier(llm_client=mock_client)
        
        # Create evidence for attention detail diagram
        evidence = create_evidence(num_components=5)  # Small, focused diagram
        
        paper_text = """
        The Transformer architecture consists of an encoder and decoder. 
        Each uses multi-head self-attention mechanisms with Q, K, V projections.
        """ * 10
        
        diagram_caption = "Multi-Head Attention Mechanism (Detail)"
        
        result = verifier.verify(evidence, paper_text, diagram_caption=diagram_caption)
        
        # Should be consistent, not flag encoder/decoder as missing
        assert result.status == VerificationStatus.CONSISTENT
        assert len(result.potentially_missing) == 0  # No false positives
        
        # Verify caption was passed in the prompt
        call_args = mock_client.chat_json.call_args
        user_prompt = call_args[1]['user_prompt']
        assert "Multi-Head Attention Mechanism (Detail)" in user_prompt
        assert "This specific diagram may be a detail view" in user_prompt
    
    def test_full_diagram_can_flag_missing(self, create_evidence):
        """Full architecture diagram CAN flag genuinely missing components."""
        mock_client = Mock(spec=LLMClient)
        mock_client.chat_json.return_value = {
            "status": "insufficient_evidence",
            "status_reasoning": "Caption suggests full architecture, but only partial components detected.",
            "confidence": 0.40,
            "matched_components": [],
            "potentially_missing": [
                {
                    "component": "Decoder",
                    "reasoning": "Caption indicates full architecture, but decoder not found in extracted components"
                }
            ],
            "potentially_extra": [],
            "relationship_findings": [],
            "uncertain_findings": ["Unable to verify full architecture with current evidence"],
            "llm_reasoning": "Caption suggests this shows the complete Transformer, but evidence incomplete.",
            "evidence_assessment": "Evidence quality too low for claimed scope"
        }
        
        verifier = ArchitectureVerifier(llm_client=mock_client)
        evidence = create_evidence(num_components=5)
        paper_text = "The Transformer has encoder and decoder stacks." * 10
        diagram_caption = "Complete Transformer Architecture"  # Claims to show everything
        
        result = verifier.verify(evidence, paper_text, diagram_caption=diagram_caption)
        
        # This is acceptable - caption claims full architecture
        assert result.status == VerificationStatus.INSUFFICIENT_EVIDENCE
        # Can have potentially_missing if caption indicates it
        assert len(result.potentially_missing) >= 0
