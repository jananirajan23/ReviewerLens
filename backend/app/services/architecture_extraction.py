"""
Visual Architecture Extraction Service — Agent 2.

Combines enhanced OCR, shape detection, and connector detection to extract
structured component and connection evidence from architecture diagrams.

Refactored from Experiment 3 research implementation.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from app.services.architecture_ocr import ArchitectureOCR, OCRResult

logger = logging.getLogger(__name__)


@dataclass
class Component:
    """Detected architecture component with label and position."""
    id: str
    raw_text: str  # Exact OCR text
    normalized_text: str  # Cleaned/normalized for matching
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    center: tuple[float, float]  # (cx, cy)
    visual_region: str  # e.g., "top-left", "center"
    ocr_confidence: float  # 0-1
    component_confidence: float  # 0-1


@dataclass
class Connection:
    """Detected connection between components."""
    source_id: str
    target_id: str
    direction: str  # "forward", "bidirectional", "unknown"
    confidence: float  # 0-1
    evidence_type: str  # "arrow", "line", "proximity"


class ArchitectureExtractor:
    """
    Extract components and connections from architecture diagrams.
    
    Pipeline:
    1. Enhanced multi-strategy OCR
    2. Shape/component detection
    3. Connector detection (arrows, lines)
    4. Component-connection association
    
    Usage:
        extractor = ArchitectureExtractor(tesseract_cmd="/path/to/tesseract")
        components, connections = extractor.extract(diagram_image, page=1)
    """
    
    def __init__(self, tesseract_cmd: Optional[str] = None):
        """
        Initialize architecture extractor.
        
        Args:
            tesseract_cmd: Path to tesseract executable
        """
        self.ocr = ArchitectureOCR(tesseract_cmd=tesseract_cmd)
    
    def extract(
        self,
        image: np.ndarray,
        page: int = 1
    ) -> tuple[list[Component], list[Connection]]:
        """
        Extract components and connections from diagram.
        
        Args:
            image: Diagram image (RGB numpy array)
            page: Page number for logging
            
        Returns:
            (components, connections) tuple
        """
        logger.info(f"Starting architecture extraction (page {page})")
        
        # Step 1: Enhanced OCR
        ocr_results = self.ocr.extract_text(image, page=page)
        logger.info(f"OCR extracted {len(ocr_results)} text regions")
        
        # Step 2: Detect shapes/components using CV
        shape_contours = self._detect_shapes(image)
        logger.info(f"Detected {len(shape_contours)} shape candidates")
        
        # Step 3: Extract components (merge OCR + shapes)
        components = self._extract_components(ocr_results, shape_contours, image.shape)
        logger.info(f"Extracted {len(components)} components")
        
        # Step 4: Detect connections
        connections = self._detect_connections(image, components)
        logger.info(f"Detected {len(connections)} connections")
        
        return components, connections
    
    def _detect_shapes(self, image: np.ndarray) -> list[np.ndarray]:
        """
        Detect rectangular shapes (boxes) that likely represent components.
        
        Args:
            image: RGB image
            
        Returns:
            List of contour arrays
        """
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        # Edge detection
        edges = cv2.Canny(gray, threshold1=50, threshold2=150, apertureSize=3)
        
        # Find contours
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Filter for rectangular-ish shapes
        shape_candidates = []
        for contour in contours:
            area = cv2.contourArea(contour)
            
            # Filter by size (must be visible but not whole image)
            if area < 500 or area > (image.shape[0] * image.shape[1] * 0.5):
                continue
            
            # Check if roughly rectangular
            peri = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.04 * peri, True)
            
            # Accept 4-8 sided polygons as component candidates
            if 4 <= len(approx) <= 8:
                shape_candidates.append(contour)
        
        return shape_candidates
    
    def _extract_components(
        self,
        ocr_results: list[OCRResult],
        shape_contours: list[np.ndarray],
        image_shape: tuple[int, int, int]
    ) -> list[Component]:
        """
        Extract component candidates from OCR and shapes.
        
        Strategy:
        - Group nearby OCR detections that belong to same shape/component
        - Each shape becomes one logical component with combined text
        - Generate stable IDs
        
        Args:
            ocr_results: OCR detections
            shape_contours: Shape contours from CV
            image_shape: (height, width, channels)
            
        Returns:
            List of Component objects (grouped)
        """
        img_height, img_width = image_shape[:2]
        
        # Step 1: Group OCR results by spatial proximity (clustering)
        grouped_ocr = self._group_nearby_ocr(ocr_results, shape_contours)
        logger.info(f"Grouped {len(ocr_results)} OCR results into {len(grouped_ocr)} component groups")
        
        # Step 2: Create components from groups
        components: list[Component] = []
        for idx, ocr_group in enumerate(grouped_ocr, start=1):
            # Combine text from all OCR in group
            combined_text = " ".join([ocr.text for ocr in ocr_group])
            
            # Calculate bounding box that contains all text in group
            group_bbox = self._calculate_group_bbox(ocr_group)
            x1, y1, x2, y2 = group_bbox
            
            # Calculate center
            cx = float((x1 + x2) / 2)
            cy = float((y1 + y2) / 2)
            center = (cx, cy)
            
            # Determine visual region
            region = self._get_visual_region(cx, cy, img_width, img_height)
            
            # Normalize text
            normalized = self._normalize_text(combined_text)
            
            # Average confidence across group
            avg_confidence = sum(ocr.confidence for ocr in ocr_group) / len(ocr_group)
            comp_confidence = avg_confidence / 100.0  # Convert from 0-100 to 0-1
            
            component = Component(
                id=f"C{idx}",
                raw_text=combined_text,
                normalized_text=normalized,
                bbox=group_bbox,
                center=center,
                visual_region=region,
                ocr_confidence=comp_confidence,
                component_confidence=comp_confidence
            )
            
            components.append(component)
        
        return components
    
    def _normalize_text(self, text: str) -> str:
        """
        Normalize OCR text for semantic matching.
        
        Handles common OCR errors:
        - FastAPl -> fastapi
        - React.JS -> reactjs
        
        Args:
            text: Raw OCR text
            
        Returns:
            Normalized text (lowercase, cleaned)
        """
        if not text:
            return ""
        
        # Lowercase
        normalized = text.lower()
        
        # Remove punctuation except hyphens/underscores
        normalized = re.sub(r'[^\w\s\-_]', '', normalized)
        
        # Collapse whitespace
        normalized = re.sub(r'\s+', '', normalized)
        
        # Common OCR error corrections
        corrections = {
            'fastapi': 'fastapi',
            'fastapl': 'fastapi',
            'reac': 'react',
            'postgre': 'postgresql',
            'mongo': 'mongodb',
        }
        
        for pattern, replacement in corrections.items():
            if pattern in normalized:
                normalized = normalized.replace(pattern, replacement)
        
        return normalized
    
    def _group_nearby_ocr(
        self,
        ocr_results: list,
        shape_contours: list
    ) -> list[list]:
        """
        Group nearby OCR detections that likely belong to the same component.
        
        Strategy:
        1. For each shape contour, find all OCR text inside it
        2. Group those OCR detections together
        3. For remaining OCR not in any shape, keep as individual components
        
        Args:
            ocr_results: List of OCR detections
            shape_contours: List of detected shape contours
            
        Returns:
            List of OCR groups (each group is a list of OCR detections)
        """
        groups = []
        assigned_ocr = set()
        
        logger.debug(f"Grouping: {len(ocr_results)} OCR detections with {len(shape_contours)} shapes")
        
        # Step 1: Group by shape containment
        for contour in shape_contours:
            # Get bounding rect of shape
            x, y, w, h = cv2.boundingRect(contour)
            shape_bbox = (x, y, x + w, y + h)
            
            # Find all OCR inside this shape
            ocr_in_shape = []
            for idx, ocr in enumerate(ocr_results):
                if idx in assigned_ocr:
                    continue
                
                # Check if OCR center is inside shape bbox
                ocr_x, ocr_y, ocr_w, ocr_h = ocr.bbox
                ocr_center_x = ocr_x + ocr_w / 2
                ocr_center_y = ocr_y + ocr_h / 2
                
                if (shape_bbox[0] <= ocr_center_x <= shape_bbox[2] and
                    shape_bbox[1] <= ocr_center_y <= shape_bbox[3]):
                    ocr_in_shape.append(ocr)
                    assigned_ocr.add(idx)
            
            # If shape contains OCR, create a group
            if ocr_in_shape:
                # Sort by vertical position (top to bottom), then horizontal
                ocr_in_shape.sort(key=lambda o: (o.bbox[1], o.bbox[0]))
                groups.append(ocr_in_shape)
                logger.debug(f"Shape group created with {len(ocr_in_shape)} OCR elements")
        
        # Step 2: For remaining OCR, group by spatial proximity
        unassigned = [ocr for idx, ocr in enumerate(ocr_results) if idx not in assigned_ocr]
        unassigned_count = len(unassigned)
        logger.debug(f"{unassigned_count} OCR detections not assigned to any shape")
        
        if unassigned:
            # Use simple proximity clustering
            proximity_threshold = 30  # pixels
            
            for ocr in unassigned:
                # Check if this OCR is close to any existing group
                merged = False
                for group in groups:
                    # Check distance to each member of the group
                    for group_ocr in group:
                        dist = self._calculate_ocr_distance(ocr, group_ocr)
                        if dist < proximity_threshold:
                            group.append(ocr)
                            group.sort(key=lambda o: (o.bbox[1], o.bbox[0]))
                            merged = True
                            break
                    if merged:
                        break
                
                # If not merged, create new single-item group
                if not merged:
                    groups.append([ocr])
        
        logger.debug(f"Final grouping: {len(groups)} component groups")
        return groups
    
    def _calculate_ocr_distance(self, ocr1, ocr2) -> float:
        """Calculate distance between two OCR detections (center to center)."""
        x1, y1, w1, h1 = ocr1.bbox
        x2, y2, w2, h2 = ocr2.bbox
        
        cx1, cy1 = x1 + w1 / 2, y1 + h1 / 2
        cx2, cy2 = x2 + w2 / 2, y2 + h2 / 2
        
        return ((cx1 - cx2) ** 2 + (cy1 - cy2) ** 2) ** 0.5
    
    def _calculate_group_bbox(self, ocr_group: list) -> tuple[int, int, int, int]:
        """
        Calculate bounding box that contains all OCR in a group.
        
        Args:
            ocr_group: List of OCR detections
            
        Returns:
            Tuple (x1, y1, x2, y2) - bounding box coordinates
        """
        min_x = float('inf')
        min_y = float('inf')
        max_x = float('-inf')
        max_y = float('-inf')
        
        for ocr in ocr_group:
            x, y, w, h = ocr.bbox
            min_x = min(min_x, x)
            min_y = min(min_y, y)
            max_x = max(max_x, x + w)
            max_y = max(max_y, y + h)
        
        return (int(min_x), int(min_y), int(max_x), int(max_y))
    
    def _get_visual_region(
        self,
        cx: float,
        cy: float,
        width: int,
        height: int
    ) -> str:
        """
        Determine which region of the image a point is in.
        
        Divides image into 3x3 grid:
        top-left    | top-center    | top-right
        middle-left | center        | middle-right
        bottom-left | bottom-center | bottom-right
        
        Args:
            cx, cy: Point coordinates
            width, height: Image dimensions
            
        Returns:
            Region string
        """
        # Determine horizontal region
        if cx < width / 3:
            h_region = "left"
        elif cx < 2 * width / 3:
            h_region = "center"
        else:
            h_region = "right"
        
        # Determine vertical region
        if cy < height / 3:
            v_region = "top"
        elif cy < 2 * height / 3:
            v_region = "middle"
        else:
            v_region = "bottom"
        
        # Combine
        if v_region == "middle" and h_region == "center":
            return "center"
        elif v_region == "middle":
            return f"middle-{h_region}"
        else:
            return f"{v_region}-{h_region}"
    
    def _detect_connections(
        self,
        image: np.ndarray,
        components: list[Component]
    ) -> list[Connection]:
        """
        Detect connections (arrows, lines) between components.
        
        Uses multiple strategies:
        1. Line detection (Hough transform)
        2. Arrow detection
        3. Proximity-based inference
        
        Args:
            image: RGB image
            components: Detected components
            
        Returns:
            List of Connection objects
        """
        if len(components) < 2:
            return []
        
        connections: list[Connection] = []
        
        # Strategy 1: Detect lines using Hough transform
        line_connections = self._detect_line_connections(image, components)
        connections.extend(line_connections)
        
        # Strategy 2: Proximity-based (for dense layouts)
        # Only add if line detection found few connections
        if len(line_connections) < len(components):
            proximity_connections = self._detect_proximity_connections(components, connections)
            connections.extend(proximity_connections)
        
        return connections
    
    def _detect_line_connections(
        self,
        image: np.ndarray,
        components: list[Component]
    ) -> list[Connection]:
        """
        Detect connections using line detection (Hough transform).
        
        Args:
            image: RGB image
            components: Detected components
            
        Returns:
            List of connections detected from lines
        """
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        # Edge detection
        edges = cv2.Canny(gray, 50, 150, apertureSize=3)
        
        # Probabilistic Hough Line Transform
        lines = cv2.HoughLinesP(
            edges,
            rho=1,
            theta=np.pi / 180,
            threshold=50,
            minLineLength=30,
            maxLineGap=10
        )
        
        if lines is None:
            return []
        
        connections: list[Connection] = []
        
        for line in lines:
            # Handle different OpenCV HoughLinesP return formats
            # Format can be [[x1,y1,x2,y2]] or [x1,y1,x2,y2]
            if isinstance(line[0], (list, np.ndarray)):
                x1, y1, x2, y2 = int(line[0][0]), int(line[0][1]), int(line[0][2]), int(line[0][3])
            else:
                x1, y1, x2, y2 = int(line[0]), int(line[1]), int(line[2]), int(line[3])
            
            # Find components near line endpoints
            source = self._find_nearest_component((x1, y1), components, max_distance=50)
            target = self._find_nearest_component((x2, y2), components, max_distance=50)
            
            if source and target and source.id != target.id:
                # Check if connection already exists
                if not self._connection_exists(source.id, target.id, connections):
                    # Try to determine direction (simple heuristic)
                    direction = "unknown"
                    if x2 > x1 + 20:  # Significant left-to-right
                        direction = "forward"
                    
                    connections.append(Connection(
                        source_id=source.id,
                        target_id=target.id,
                        direction=direction,
                        confidence=0.6,  # Moderate confidence for line-based
                        evidence_type="line"
                    ))
        
        return connections
    
    def _detect_proximity_connections(
        self,
        components: list[Component],
        existing_connections: list[Connection]
    ) -> list[Connection]:
        """
        Infer connections based on spatial proximity.
        
        Only creates connections for components without existing connections.
        
        Args:
            components: Detected components
            existing_connections: Connections already detected
            
        Returns:
            Additional proximity-based connections
        """
        # Find components without connections
        connected_ids = set()
        for conn in existing_connections:
            connected_ids.add(conn.source_id)
            connected_ids.add(conn.target_id)
        
        unconnected = [c for c in components if c.id not in connected_ids]
        
        connections: list[Connection] = []
        
        for comp in unconnected:
            # Find nearest neighbor
            nearest = self._find_nearest_component(
                comp.center,
                [c for c in components if c.id != comp.id],
                max_distance=300
            )
            
            if nearest and not self._connection_exists(comp.id, nearest.id, connections):
                connections.append(Connection(
                    source_id=comp.id,
                    target_id=nearest.id,
                    direction="unknown",
                    confidence=0.3,  # Low confidence for proximity-based
                    evidence_type="proximity"
                ))
        
        return connections
    
    def _find_nearest_component(
        self,
        point: tuple[float, float],
        components: list[Component],
        max_distance: float
    ) -> Optional[Component]:
        """
        Find nearest component to a point.
        
        Args:
            point: (x, y) coordinates
            components: Component list
            max_distance: Maximum distance threshold
            
        Returns:
            Nearest component or None
        """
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
        p1: tuple[float, float],
        p2: tuple[float, float]
    ) -> float:
        """Calculate Euclidean distance between two points."""
        return np.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)
    
    def _connection_exists(
        self,
        source_id: str,
        target_id: str,
        connections: list[Connection]
    ) -> bool:
        """Check if connection already exists (either direction)."""
        for conn in connections:
            if (conn.source_id == source_id and conn.target_id == target_id) or \
               (conn.source_id == target_id and conn.target_id == source_id):
                return True
        return False
