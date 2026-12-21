"""
Test component grouping by shape containment.

Tests that OCR detections inside the same shape are grouped into
a single logical component, reducing component count significantly.
"""
import pytest
import numpy as np
import cv2
from unittest.mock import Mock

from app.services.architecture_extraction import ArchitectureExtractor


class MockOCR:
    """Mock OCR result."""
    def __init__(self, text: str, bbox: tuple, confidence: float):
        self.text = text
        self.bbox = bbox  # (x, y, w, h)
        self.confidence = confidence


@pytest.fixture
def extractor():
    """Create extractor instance."""
    return ArchitectureExtractor(tesseract_cmd="mock")


class TestComponentGrouping:
    """Test OCR grouping by shape containment."""
    
    def test_single_shape_multiple_text(self, extractor):
        """Multiple OCR detections inside one shape should become one component."""
        # Mock OCR: "Query" and "Tokenizer" inside same box
        ocr_results = [
            MockOCR("Query", (100, 100, 50, 20), 95.0),
            MockOCR("Tokenizer", (100, 125, 80, 20), 93.0),
        ]
        
        # Mock shape contour containing both texts
        shape_contour = np.array([[90, 90], [200, 90], [200, 160], [90, 160]])
        shape_contours = [shape_contour]
        
        # Group OCR
        groups = extractor._group_nearby_ocr(ocr_results, shape_contours)
        
        # Should have 1 group with 2 OCR items
        assert len(groups) == 1
        assert len(groups[0]) == 2
        assert groups[0][0].text == "Query"
        assert groups[0][1].text == "Tokenizer"
    
    def test_multiple_shapes_separate_groups(self, extractor):
        """OCR in different shapes should be separate components."""
        ocr_results = [
            MockOCR("Component A", (100, 100, 80, 20), 95.0),
            MockOCR("Component B", (300, 100, 80, 20), 93.0),
        ]
        
        # Two separate shape contours
        shape1 = np.array([[90, 90], [200, 90], [200, 130], [90, 130]])
        shape2 = np.array([[290, 90], [400, 90], [400, 130], [290, 130]])
        shape_contours = [shape1, shape2]
        
        groups = extractor._group_nearby_ocr(ocr_results, shape_contours)
        
        # Should have 2 groups, each with 1 OCR
        assert len(groups) == 2
        assert len(groups[0]) == 1
        assert len(groups[1]) == 1
    
    def test_ocr_outside_shapes_individual(self, extractor):
        """OCR not in any shape becomes individual component."""
        ocr_results = [
            MockOCR("Inside Shape", (100, 100, 50, 20), 95.0),
            MockOCR("Outside Shape", (500, 500, 60, 20), 93.0),
        ]
        
        # Only one shape
        shape = np.array([[90, 90], [200, 90], [200, 130], [90, 130]])
        shape_contours = [shape]
        
        groups = extractor._group_nearby_ocr(ocr_results, shape_contours)
        
        # Should have 2 groups: one for shape (1 OCR), one for outside (1 OCR)
        assert len(groups) == 2
    
    def test_multi_line_text_in_shape(self, extractor):
        """Multi-line text in shape should be combined in reading order."""
        # Simulate "STAGE 1" on line 1, "BM25 Retrieval" on line 2
        ocr_results = [
            MockOCR("STAGE 1", (100, 100, 60, 15), 95.0),
            MockOCR("BM25 Retrieval", (100, 120, 100, 15), 94.0),
            MockOCR("Module", (100, 140, 50, 15), 93.0),
        ]
        
        shape = np.array([[90, 90], [220, 90], [220, 160], [90, 160]])
        shape_contours = [shape]
        
        groups = extractor._group_nearby_ocr(ocr_results, shape_contours)
        
        # Should have 1 group with 3 OCR items (will be combined as "STAGE 1 BM25 Retrieval Module")
        assert len(groups) == 1
        assert len(groups[0]) == 3
        
        # Verify sorting order (top to bottom)
        assert groups[0][0].text == "STAGE 1"
        assert groups[0][1].text == "BM25 Retrieval"
        assert groups[0][2].text == "Module"
    
    def test_calculate_group_bbox(self, extractor):
        """Group bounding box should contain all OCR."""
        ocr_group = [
            MockOCR("Text1", (100, 100, 50, 20), 95.0),  # bbox: 100,100 to 150,120
            MockOCR("Text2", (110, 125, 80, 20), 93.0),  # bbox: 110,125 to 190,145
        ]
        
        bbox = extractor._calculate_group_bbox(ocr_group)
        
        # Should be (100, 100, 190, 145) - contains both
        assert bbox == (100, 100, 190, 145)
    
    def test_combined_text_generation(self, extractor):
        """Test that grouped OCR text is properly combined."""
        ocr_results = [
            MockOCR("Query", (100, 100, 50, 20), 95.0),
            MockOCR("Tokenizer", (100, 125, 80, 20), 93.0),
        ]
        
        shape = np.array([[90, 90], [200, 90], [200, 160], [90, 160]])
        shape_contours = [shape]
        
        image_shape = (600, 800, 3)
        
        # This should create components with grouped text
        components = extractor._build_components(ocr_results, shape_contours, image_shape)
        
        # Should have 1 component with combined text
        assert len(components) == 1
        assert components[0].raw_text == "Query Tokenizer"
        assert "query" in components[0].normalized_text.lower()
        assert "tokenizer" in components[0].normalized_text.lower()


class TestRealWorldScenario:
    """Test with diagram similar to user's image."""
    
    def test_complex_diagram_reduction(self, extractor):
        """208 components should reduce to ~20-30 after grouping."""
        # Simulate a diagram with:
        # - 10 boxes/shapes
        # - Each box has 3-5 text labels inside
        # - 20 additional labels outside boxes
        # Total OCR: 10*4 + 20 = 60 detections
        # After grouping: 10 + 20 = 30 components
        
        ocr_results = []
        shape_contours = []
        
        # Create 10 boxes with text inside
        for i in range(10):
            box_x = 100 + i * 80
            box_y = 100
            
            # Shape contour
            shape = np.array([
                [box_x, box_y],
                [box_x + 70, box_y],
                [box_x + 70, box_y + 80],
                [box_x, box_y + 80]
            ])
            shape_contours.append(shape)
            
            # 4 text labels inside this box
            ocr_results.append(MockOCR(f"Label{i}_1", (box_x + 5, box_y + 5, 60, 15), 95.0))
            ocr_results.append(MockOCR(f"Label{i}_2", (box_x + 5, box_y + 25, 60, 15), 94.0))
            ocr_results.append(MockOCR(f"Label{i}_3", (box_x + 5, box_y + 45, 60, 15), 93.0))
            ocr_results.append(MockOCR(f"Label{i}_4", (box_x + 5, box_y + 65, 60, 15), 92.0))
        
        # Add 20 labels outside boxes (connectors, stage labels, etc.)
        for i in range(20):
            ocr_results.append(MockOCR(f"Outside{i}", (50, 200 + i * 20, 40, 15), 90.0))
        
        # Total OCR: 40 + 20 = 60
        assert len(ocr_results) == 60
        
        # Group them
        groups = extractor._group_nearby_ocr(ocr_results, shape_contours)
        
        # Should have 10 groups (from boxes) + 20 individual (outside) = 30 groups
        assert len(groups) == 30
        
        # Verify boxes have multiple OCR
        grouped_count = sum(1 for g in groups if len(g) > 1)
        assert grouped_count == 10  # 10 boxes with multiple text each
        
        # Verify outside labels are individual
        individual_count = sum(1 for g in groups if len(g) == 1)
        assert individual_count == 20
