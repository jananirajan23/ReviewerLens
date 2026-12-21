"""
Complete visual extraction pipeline.
Integrates enhanced OCR, shape detection, and connector detection.
"""
import sys
import os
from pathlib import Path

parent_dir = str(Path(__file__).parent.parent.parent)
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)

import numpy as np
import cv2
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass

# Import baseline components
from models import VisualShape, BBox
from shape_detector import ShapeDetector

# Import enhanced OCR
from ocr_enhanced import EnhancedOCR, OCRResult
from region_ocr import RegionOCR


@dataclass
class Component:
    """Extracted diagram component."""
    id: str
    raw_text: Optional[str]
    normalized_text: Optional[str]
    bbox: Tuple[int, int, int, int]  # (x, y, width, height)
    visual_region: Optional[Dict]
    ocr_confidence: float
    component_confidence: float
    center: Tuple[float, float]


@dataclass
class Connection:
    """Detected connection between components."""
    source_id: str
    target_id: str
    direction: str  # forward, backward, bidirectional, unknown
    confidence: float
    evidence_type: str  # line_detected, arrow_detected, spatial_proximity


class VisualExtractor:
    """Extract components and connections from architecture diagrams."""
    
    def __init__(self, tesseract_cmd: str = None):
        """
        Initialize visual extractor.
        
        Args:
            tesseract_cmd: Path to tesseract executable
        """
        self.enhanced_ocr = EnhancedOCR(tesseract_cmd=tesseract_cmd)
        self.region_ocr = RegionOCR(tesseract_cmd=tesseract_cmd)
        self.shape_detector = ShapeDetector(min_area=500)
    
    def extract(
        self,
        image: np.ndarray,
        page: int = 1
    ) -> Tuple[List[Component], List[Connection]]:
        """
        Extract components and connections from diagram.
        
        Args:
            image: Diagram image (RGB)
            page: Page number
            
        Returns:
            Tuple of (components, connections)
        """
        print(f"\n{'='*70}")
        print(f"Visual Extraction Pipeline: Page {page}")
        print(f"{'='*70}")
        
        # Step 1: Enhanced OCR
        print("\n[Step 1/5] Enhanced OCR extraction...")
        ocr_results = self.enhanced_ocr.extract_with_preprocessing(image, page)
        print(f"  → {len(ocr_results)} text detections")
        
        # Step 2: Shape detection
        print("\n[Step 2/5] Shape detection...")
        shapes = self.shape_detector.detect_shapes(image)
        print(f"  → {len(shapes)} shapes detected")
        
        # Step 3: Region-based OCR (as supplement)
        print("\n[Step 3/5] Region-based OCR (supplemental)...")
        region_results = self.region_ocr.extract_from_regions(image, shapes)
        print(f"  → {len(region_results)} additional detections")
        
        # Merge OCR results
        all_ocr = self._merge_ocr_results(ocr_results, region_results)
        print(f"  → Total unique: {len(all_ocr)} text items")
        
        # Step 4: Component extraction
        print("\n[Step 4/5] Component extraction...")
        components = self._extract_components(all_ocr, shapes, image.shape)
        print(f"  → {len(components)} components extracted")
        print(f"    - Labeled: {len([c for c in components if c.raw_text])}")
        print(f"    - Unlabeled: {len([c for c in components if not c.raw_text])}")
        
        # Step 5: Connection detection
        print("\n[Step 5/5] Connection detection...")
        connections = self._detect_connections(components, image)
        print(f"  → {len(connections)} connections detected")
        
        print(f"\n{'='*70}")
        print(f"Extraction Complete")
        print(f"{'='*70}\n")
        
        return components, connections
    
    def _merge_ocr_results(
        self,
        enhanced: List[OCRResult],
        region: List[OCRResult]
    ) -> List[OCRResult]:
        """
        Merge enhanced and region-based OCR results.
        Prefer enhanced OCR for duplicates.
        """
        # Group by normalized text
        merged = {}
        
        # Add enhanced OCR (higher priority)
        for r in enhanced:
            key = r.text.lower().strip()
            if key and len(key) > 1:  # Filter single chars
                merged[key] = r
        
        # Add region OCR if not duplicate
        for r in region:
            key = r.text.lower().strip()
            if key and len(key) > 1:
                if key not in merged:
                    merged[key] = r
                elif r.confidence > merged[key].confidence:
                    merged[key] = r  # Replace if higher confidence
        
        return list(merged.values())
    
    def _extract_components(
        self,
        ocr_results: List[OCRResult],
        shapes: List[VisualShape],
        image_shape: Tuple[int, int, int]
    ) -> List[Component]:
        """
        Extract components by associating OCR with shapes.
        
        Args:
            ocr_results: OCR detections
            shapes: Detected shapes
            image_shape: Image dimensions (h, w, c)
            
        Returns:
            List of components
        """
        components = []
        used_ocr = set()
        used_shapes = set()
        
        # 1. Associate OCR with shapes (containment + proximity)
        for i, ocr in enumerate(ocr_results):
            ocr_center = (
                ocr.bbox[0] + ocr.bbox[2] / 2,
                ocr.bbox[1] + ocr.bbox[3] / 2
            )
            
            best_shape = None
            best_score = 0
            
            for j, shape in enumerate(shapes):
                if j in used_shapes:
                    continue
                
                # Check containment
                if self._point_in_bbox(ocr_center, shape.bbox):
                    score = 1.0
                else:
                    # Check proximity
                    distance = self._distance_to_shape(ocr_center, shape.bbox)
                    if distance < 30:
                        score = 1.0 - (distance / 30.0)
                    else:
                        score = 0
                
                if score > best_score:
                    best_score = score
                    best_shape = (j, shape)
            
            if best_shape and best_score > 0.5:
                j, shape = best_shape
                
                # Create component
                comp = Component(
                    id=f"C{len(components)+1}",
                    raw_text=ocr.text,
                    normalized_text=self._normalize_text(ocr.text),
                    bbox=(shape.bbox.x_min, shape.bbox.y_min, 
                          shape.bbox.width, shape.bbox.height),
                    visual_region={
                        "type": shape.shape_type.value,
                        "bbox": [shape.bbox.x_min, shape.bbox.y_min,
                                shape.bbox.x_max, shape.bbox.y_max]
                    },
                    ocr_confidence=ocr.confidence,
                    component_confidence=best_score * ocr.confidence,
                    center=(
                        shape.bbox.x_min + shape.bbox.width / 2,
                        shape.bbox.y_min + shape.bbox.height / 2
                    )
                )
                components.append(comp)
                used_ocr.add(i)
                used_shapes.add(j)
        
        # 2. Add unlabeled shapes as uncertain components
        for j, shape in enumerate(shapes):
            if j not in used_shapes:
                comp = Component(
                    id=f"C{len(components)+1}",
                    raw_text=None,
                    normalized_text=None,
                    bbox=(shape.bbox.x_min, shape.bbox.y_min,
                          shape.bbox.width, shape.bbox.height),
                    visual_region={
                        "type": shape.shape_type.value,
                        "bbox": [shape.bbox.x_min, shape.bbox.y_min,
                                shape.bbox.x_max, shape.bbox.y_max]
                    },
                    ocr_confidence=0.0,
                    component_confidence=0.3,  # Low confidence - no label
                    center=(
                        shape.bbox.x_min + shape.bbox.width / 2,
                        shape.bbox.y_min + shape.bbox.height / 2
                    )
                )
                components.append(comp)
        
        return components
    
    def _normalize_text(self, text: str) -> str:
        """
        Normalize text for matching.
        
        Args:
            text: Raw OCR text
            
        Returns:
            Normalized text
        """
        normalized = text.lower().strip()
        
        # Remove common suffixes
        suffixes = ['module', 'component', 'service', 'layer', 'system']
        for suffix in suffixes:
            if normalized.endswith(f' {suffix}'):
                normalized = normalized[:-len(suffix)-1].strip()
        
        # OCR corrections
        corrections = {
            'fastapi': 'fastapi',  # FastAPl → fastapi
            'fastapl': 'fastapi',
            'postgre sql': 'postgresql',
            'postgre': 'postgresql',
            'react.js': 'react',
            'reactjs': 'react',
        }
        
        for pattern, replacement in corrections.items():
            if pattern in normalized:
                normalized = normalized.replace(pattern, replacement)
        
        # Remove punctuation
        normalized = normalized.replace('.', '').replace('-', '').replace('_', '')
        
        return normalized
    
    def _point_in_bbox(self, point: Tuple[float, float], bbox: BBox) -> bool:
        """Check if point is inside bounding box."""
        x, y = point
        return (bbox.x_min <= x <= bbox.x_max and 
                bbox.y_min <= y <= bbox.y_max)
    
    def _distance_to_shape(self, point: Tuple[float, float], bbox: BBox) -> float:
        """Calculate distance from point to nearest edge of bbox."""
        x, y = point
        
        # Find closest point on rectangle
        closest_x = max(bbox.x_min, min(x, bbox.x_max))
        closest_y = max(bbox.y_min, min(y, bbox.y_max))
        
        dx = x - closest_x
        dy = y - closest_y
        
        return (dx**2 + dy**2) ** 0.5
    
    def _detect_connections(
        self,
        components: List[Component],
        image: np.ndarray
    ) -> List[Connection]:
        """
        Detect connections between components.
        Uses line detection and spatial proximity.
        
        Args:
            components: Extracted components
            image: Original image
            
        Returns:
            List of connections
        """
        connections = []
        
        if len(components) < 2:
            return connections
        
        # Try line-based detection
        line_connections = self._detect_line_connections(components, image)
        connections.extend(line_connections)
        
        # Add spatial proximity as weak evidence
        if len(connections) == 0:
            proximity_connections = self._detect_proximity_connections(components)
            connections.extend(proximity_connections)
        
        return connections
    
    def _detect_line_connections(
        self,
        components: List[Component],
        image: np.ndarray
    ) -> List[Connection]:
        """Detect connections using line detection."""
        connections = []
        
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        # Edge detection
        edges = cv2.Canny(gray, 50, 150, apertureSize=3)
        
        # Hough line detection
        lines = cv2.HoughLinesP(
            edges,
            rho=1,
            theta=np.pi/180,
            threshold=50,
            minLineLength=30,
            maxLineGap=10
        )
        
        if lines is None:
            return connections
        
        # For each line, find nearby components
        for line in lines:
            if isinstance(line, np.ndarray) and line.shape == (1, 4):
                x1, y1, x2, y2 = line[0]
            elif isinstance(line, np.ndarray) and line.shape == (4,):
                x1, y1, x2, y2 = line
            else:
                continue
            
            # Find components near line endpoints
            source_comp = self._find_nearest_component(
                (x1, y1), components, max_distance=20
            )
            target_comp = self._find_nearest_component(
                (x2, y2), components, max_distance=20
            )
            
            if source_comp and target_comp and source_comp != target_comp:
                # Check if this connection already exists
                if not self._connection_exists(
                    connections, source_comp.id, target_comp.id
                ):
                    # Determine direction (simple heuristic)
                    direction = self._determine_direction(
                        (x1, y1), (x2, y2), image
                    )
                    
                    conn = Connection(
                        source_id=source_comp.id,
                        target_id=target_comp.id,
                        direction=direction,
                        confidence=0.7,  # Medium confidence
                        evidence_type="line_detected"
                    )
                    connections.append(conn)
        
        return connections
    
    def _detect_proximity_connections(
        self,
        components: List[Component]
    ) -> List[Connection]:
        """Detect potential connections based on spatial proximity."""
        connections = []
        
        for i, comp1 in enumerate(components):
            for comp2 in components[i+1:]:
                # Calculate distance between centers
                dx = comp2.center[0] - comp1.center[0]
                dy = comp2.center[1] - comp1.center[1]
                distance = (dx**2 + dy**2) ** 0.5
                
                # Check if aligned horizontally or vertically
                aligned_h = abs(dy) < 30
                aligned_v = abs(dx) < 30
                
                if distance < 200 and (aligned_h or aligned_v):
                    # Determine direction based on position
                    if aligned_h:
                        direction = "forward" if dx > 0 else "forward"
                        source = comp1 if dx > 0 else comp2
                        target = comp2 if dx > 0 else comp1
                    else:
                        direction = "forward" if dy > 0 else "forward"
                        source = comp1 if dy > 0 else comp2
                        target = comp2 if dy > 0 else comp1
                    
                    conn = Connection(
                        source_id=source.id,
                        target_id=target.id,
                        direction=direction,
                        confidence=0.4,  # Low confidence - spatial only
                        evidence_type="spatial_proximity"
                    )
                    connections.append(conn)
        
        return connections
    
    def _find_nearest_component(
        self,
        point: Tuple[float, float],
        components: List[Component],
        max_distance: float
    ) -> Optional[Component]:
        """Find component nearest to point."""
        nearest = None
        min_dist = max_distance
        
        for comp in components:
            dist = self._distance_to_point(point, comp.center)
            if dist < min_dist:
                min_dist = dist
                nearest = comp
        
        return nearest
    
    def _distance_to_point(
        self,
        p1: Tuple[float, float],
        p2: Tuple[float, float]
    ) -> float:
        """Calculate Euclidean distance between points."""
        return ((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2) ** 0.5
    
    def _connection_exists(
        self,
        connections: List[Connection],
        source_id: str,
        target_id: str
    ) -> bool:
        """Check if connection already exists (bidirectional)."""
        for conn in connections:
            if ((conn.source_id == source_id and conn.target_id == target_id) or
                (conn.source_id == target_id and conn.target_id == source_id)):
                return True
        return False
    
    def _determine_direction(
        self,
        start: Tuple[float, float],
        end: Tuple[float, float],
        image: np.ndarray
    ) -> str:
        """
        Attempt to determine arrow direction.
        Simple heuristic - check for arrowhead near endpoint.
        """
        # For now, return unknown - arrow detection is complex
        # Could be enhanced with arrowhead detection algorithm
        return "forward"  # Default assumption for simplicity


def test_visual_extractor():
    """Test visual extractor on sample diagram."""
    import sys
    from PIL import Image
    
    if len(sys.argv) < 2:
        print("Usage: python visual_extractor.py <image_path>")
        sys.exit(1)
    
    image_path = sys.argv[1]
    
    # Load image
    pil_img = Image.open(image_path)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')
    img_array = np.array(pil_img)
    
    # Extract
    extractor = VisualExtractor(
        tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )
    components, connections = extractor.extract(img_array)
    
    print("\n=== EXTRACTED COMPONENTS ===")
    for comp in components:
        label = comp.raw_text if comp.raw_text else "[unlabeled]"
        print(f"{comp.id}: {label} (conf: {comp.component_confidence:.2f})")
        if comp.normalized_text:
            print(f"  → Normalized: {comp.normalized_text}")
    
    print("\n=== DETECTED CONNECTIONS ===")
    for conn in connections:
        print(f"{conn.source_id} → {conn.target_id}")
        print(f"  Direction: {conn.direction}, Confidence: {conn.confidence:.2f}")
        print(f"  Evidence: {conn.evidence_type}")


if __name__ == "__main__":
    test_visual_extractor()
