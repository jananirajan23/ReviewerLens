"""
Extract components and relationships from diagrams for verification.
Reuses existing OCR and CV code from baseline experiment.
"""
import sys
import os
from pathlib import Path

# Add parent directory to path to import from baseline
parent_dir = str(Path(__file__).parent.parent.parent)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

import numpy as np
import cv2
from typing import List, Tuple, Optional

# Import from baseline experiment
from ocr_extractor import OCRExtractor
from shape_detector import ShapeDetector
from component_associator import ComponentAssociator

from verification_models import DiagramComponent, DiagramRelationship
from text_normalizer import TextNormalizer


class DiagramExtractor:
    """Extract components and relationships from diagrams."""
    
    def __init__(self, tesseract_cmd: str = None):
        """
        Initialize diagram extractor.
        
        Args:
            tesseract_cmd: Path to tesseract executable
        """
        # Reuse baseline extractors
        self.ocr_extractor = OCRExtractor(
            tesseract_cmd=tesseract_cmd,
            min_confidence=30.0
        )
        self.shape_detector = ShapeDetector(min_area=500)
        self.component_associator = ComponentAssociator()
        self.normalizer = TextNormalizer()
    
    def extract(
        self,
        image: np.ndarray,
        page: int = 1
    ) -> Tuple[List[DiagramComponent], List[DiagramRelationship]]:
        """
        Extract components and relationships from diagram.
        
        Args:
            image: Diagram image (RGB)
            page: Page number
            
        Returns:
            Tuple of (components, relationships)
        """
        print(f"\n[Diagram Extraction - Page {page}]")
        
        # Phase 1: OCR Extraction
        print("  [1/4] OCR extraction...")
        ocr_detections = self.ocr_extractor.extract_with_grouping(image, page)
        print(f"    Found {len(ocr_detections)} text items")
        
        # Phase 2: Shape Detection
        print("  [2/4] Shape detection...")
        shapes = self.shape_detector.detect_shapes(image)
        print(f"    Found {len(shapes)} shapes")
        
        # Phase 3: Component Association
        print("  [3/4] Component association...")
        components_raw, unassoc_ocr, unassoc_shapes = \
            self.component_associator.associate(ocr_detections, shapes)
        
        # Filter nested
        components_raw = self.component_associator.filter_nested_components(components_raw)
        print(f"    Associated {len(components_raw)} components")
        print(f"    Unassociated: {len(unassoc_ocr)} OCR, {len(unassoc_shapes)} shapes")
        
        # Convert to verification components
        diagram_components = self._convert_to_diagram_components(components_raw)
        
        # Phase 4: Relationship Detection
        print("  [4/4] Relationship detection...")
        relationships = self._detect_relationships_simple(
            diagram_components, image
        )
        print(f"    Detected {len(relationships)} potential relationships")
        
        return diagram_components, relationships
    
    def _convert_to_diagram_components(
        self,
        components_raw: list
    ) -> List[DiagramComponent]:
        """Convert baseline components to verification components."""
        diagram_components = []
        
        for comp in components_raw:
            # Skip unlabeled components for verification
            # (they're hard to match to paper descriptions)
            if not comp.label:
                continue
            
            diagram_comp = DiagramComponent(
                label=comp.label,
                normalized_label=self.normalizer.normalize(comp.label),
                bbox={
                    "x": comp.bbox.x_min,
                    "y": comp.bbox.y_min,
                    "width": comp.bbox.width,
                    "height": comp.bbox.height
                },
                ocr_confidence=comp.ocr_confidence if comp.ocr_confidence else 0.0,
                visual_confidence=comp.shape_confidence,
                component_type="bounded_region"  # Don't claim specific types
            )
            diagram_components.append(diagram_comp)
        
        return diagram_components
    
    def _detect_relationships_simple(
        self,
        components: List[DiagramComponent],
        image: np.ndarray
    ) -> List[DiagramRelationship]:
        """
        Detect relationships using simplified approach.
        Focus on proximity and spatial arrangement rather than perfect connector detection.
        """
        relationships = []
        
        if len(components) < 2:
            return relationships
        
        # Simple proximity-based relationship detection
        # If components are horizontally or vertically aligned and close,
        # they might be related
        
        for i, comp1 in enumerate(components):
            for comp2 in components[i+1:]:
                relationship = self._check_spatial_relationship(comp1, comp2)
                if relationship:
                    relationships.append(relationship)
        
        return relationships
    
    def _check_spatial_relationship(
        self,
        comp1: DiagramComponent,
        comp2: DiagramComponent,
        proximity_threshold: float = 200.0
    ) -> Optional[DiagramRelationship]:
        """
        Check if two components have a spatial relationship.
        
        Returns relationship if they're close and aligned, None otherwise.
        """
        # Calculate centers
        c1_x = comp1.bbox["x"] + comp1.bbox["width"] / 2
        c1_y = comp1.bbox["y"] + comp1.bbox["height"] / 2
        
        c2_x = comp2.bbox["x"] + comp2.bbox["width"] / 2
        c2_y = comp2.bbox["y"] + comp2.bbox["height"] / 2
        
        # Calculate distance
        distance = ((c1_x - c2_x) ** 2 + (c1_y - c2_y) ** 2) ** 0.5
        
        if distance > proximity_threshold:
            return None  # Too far apart
        
        # Check alignment
        horizontal_diff = abs(c1_y - c2_y)
        vertical_diff = abs(c1_x - c2_x)
        
        # Horizontally aligned (flow left-right or right-left)
        if horizontal_diff < 50:
            if c1_x < c2_x:
                direction = "forward"
                source, target = comp1.label, comp2.label
            else:
                direction = "forward"
                source, target = comp2.label, comp1.label
            
            return DiagramRelationship(
                source=source,
                target=target,
                confidence=0.4,  # Low confidence - just spatial proximity
                evidence_type="spatial_proximity",
                direction=direction
            )
        
        # Vertically aligned (flow top-bottom or bottom-top)
        elif vertical_diff < 50:
            if c1_y < c2_y:
                direction = "forward"
                source, target = comp1.label, comp2.label
            else:
                direction = "forward"
                source, target = comp2.label, comp1.label
            
            return DiagramRelationship(
                source=source,
                target=target,
                confidence=0.3,  # Even lower - vertical flow is less common
                evidence_type="spatial_proximity",
                direction=direction
            )
        
        return None


def test_diagram_extractor():
    """Test diagram extractor."""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python diagram_extractor.py <image_path>")
        sys.exit(1)
    
    image_path = sys.argv[1]
    
    # Load image
    from PIL import Image
    pil_img = Image.open(image_path)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')
    img_array = np.array(pil_img)
    
    # Extract
    extractor = DiagramExtractor(tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    components, relationships = extractor.extract(img_array)
    
    print(f"\nExtraction Results:")
    print(f"  Components: {len(components)}")
    for comp in components:
        print(f"    - {comp.label} (OCR conf: {comp.ocr_confidence:.2f})")
    
    print(f"\n  Relationships: {len(relationships)}")
    for rel in relationships:
        print(f"    - {rel.source} -> {rel.target} (conf: {rel.confidence:.2f})")


if __name__ == "__main__":
    test_diagram_extractor()
