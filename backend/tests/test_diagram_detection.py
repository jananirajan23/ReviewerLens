"""
Tests for diagram detection service.

Tests the logic for identifying architecture diagrams in PDFs.
"""
import pytest

from app.schemas.architecture import DiagramDetectionStatus
from app.services.diagram_detection import DiagramDetector


class TestDiagramClassification:
    """Test diagram classification logic."""
    
    def test_architecture_keywords_detected(self):
        """Diagrams with architecture keywords should be classified as architecture."""
        detector = DiagramDetector()
        
        # Test with strong architecture keywords
        result = detector._classify_diagram(
            caption="Figure 1: System Architecture Overview",
            context="The proposed system architecture consists of three main components...",
            image_area=50000
        )
        
        assert result["status"] == DiagramDetectionStatus.ARCHITECTURE
        assert result["confidence"] > 0.5
    
    def test_multiple_architecture_keywords_high_confidence(self):
        """Multiple architecture keywords should increase confidence."""
        detector = DiagramDetector()
        
        result = detector._classify_diagram(
            caption="Figure 2: Microservice Architecture with API Gateway",
            context="The system architecture includes multiple microservices, a database layer, and frontend components...",
            image_area=75000
        )
        
        assert result["status"] == DiagramDetectionStatus.ARCHITECTURE
        assert result["confidence"] >= 0.7
    
    def test_exclusion_keywords_reduce_classification(self):
        """Exclusion keywords (chart, graph) should reduce architecture classification."""
        detector = DiagramDetector()
        
        result = detector._classify_diagram(
            caption="Figure 3: Performance Bar Chart",
            context="The bar chart shows the accuracy comparison...",
            image_area=40000
        )
        
        # Should be uncertain due to exclusion keywords
        assert result["status"] == DiagramDetectionStatus.UNCERTAIN
        assert result["confidence"] < 0.5
    
    def test_no_text_context_uncertain(self):
        """Diagrams without caption or context should be uncertain."""
        detector = DiagramDetector()
        
        result = detector._classify_diagram(
            caption=None,
            context=None,
            image_area=50000
        )
        
        assert result["status"] == DiagramDetectionStatus.UNCERTAIN
        assert result["confidence"] <= 0.4
        assert "No caption or context" in result["notes"][0]
    
    def test_small_image_reduces_confidence(self):
        """Very small images should have reduced confidence."""
        detector = DiagramDetector()
        
        result = detector._classify_diagram(
            caption="Figure 1: Architecture",
            context="System architecture",
            image_area=5000  # Very small
        )
        
        # Confidence should be reduced for small images
        assert result["confidence"] < 0.7
        assert any("small" in note.lower() for note in result["notes"])
    
    def test_single_architecture_keyword_moderate_confidence(self):
        """Single architecture keyword should give moderate confidence."""
        detector = DiagramDetector()
        
        result = detector._classify_diagram(
            caption="Figure 1: Database Schema",
            context="The database contains user information",
            image_area=50000
        )
        
        assert result["status"] == DiagramDetectionStatus.ARCHITECTURE
        assert 0.5 <= result["confidence"] < 0.7


class TestDiagramFiltering:
    """Test diagram candidate filtering logic."""
    
    def test_low_confidence_candidates_filtered(self):
        """Candidates with very low confidence should be filtered out."""
        from app.schemas.architecture import DiagramCandidate
        
        detector = DiagramDetector()
        
        candidates = [
            DiagramCandidate(
                diagram_id="d1",
                page=1,
                detection_status=DiagramDetectionStatus.ARCHITECTURE,
                confidence=0.8,
                caption=None,
                context=None,
                detection_notes=[]
            ),
            DiagramCandidate(
                diagram_id="d2",
                page=2,
                detection_status=DiagramDetectionStatus.UNCERTAIN,
                confidence=0.2,  # Very low
                caption=None,
                context=None,
                detection_notes=[]
            ),
            DiagramCandidate(
                diagram_id="d3",
                page=3,
                detection_status=DiagramDetectionStatus.ARCHITECTURE,
                confidence=0.65,
                caption=None,
                context=None,
                detection_notes=[]
            ),
        ]
        
        filtered = detector._filter_and_rank_candidates(candidates)
        
        # Only candidates with confidence >= 0.3 should remain
        assert len(filtered) == 2
        assert filtered[0].confidence == 0.8  # Sorted by confidence
        assert filtered[1].confidence == 0.65
    
    def test_candidates_sorted_by_confidence(self):
        """Filtered candidates should be sorted by confidence descending."""
        from app.schemas.architecture import DiagramCandidate
        
        detector = DiagramDetector()
        
        candidates = [
            DiagramCandidate(
                diagram_id="d1",
                page=3,
                detection_status=DiagramDetectionStatus.ARCHITECTURE,
                confidence=0.5,
                caption=None,
                context=None,
                detection_notes=[]
            ),
            DiagramCandidate(
                diagram_id="d2",
                page=1,
                detection_status=DiagramDetectionStatus.ARCHITECTURE,
                confidence=0.9,
                caption=None,
                context=None,
                detection_notes=[]
            ),
            DiagramCandidate(
                diagram_id="d3",
                page=2,
                detection_status=DiagramDetectionStatus.ARCHITECTURE,
                confidence=0.7,
                caption=None,
                context=None,
                detection_notes=[]
            ),
        ]
        
        filtered = detector._filter_and_rank_candidates(candidates)
        
        assert len(filtered) == 3
        assert filtered[0].confidence == 0.9
        assert filtered[1].confidence == 0.7
        assert filtered[2].confidence == 0.5
