"""
Detect connectors and associate them with components.
Phase 5-6: Connector detection and connector-to-component association.
"""
import cv2
import numpy as np
from typing import List, Tuple, Optional
from models import (
    Component, Connector, Connection, Direction, BBox
)


class ConnectorDetector:
    """Detect connectors (lines/arrows) and associate with components."""
    
    def __init__(
        self,
        min_line_length: int = 30,
        max_line_gap: int = 15,
        connection_distance_threshold: float = 30.0
    ):
        """
        Initialize connector detector.
        
        Args:
            min_line_length: Minimum line length for Hough transform
            max_line_gap: Maximum gap between line segments
            connection_distance_threshold: Max distance from line end to component
        """
        self.min_line_length = min_line_length
        self.max_line_gap = max_line_gap
        self.connection_distance_threshold = connection_distance_threshold
    
    def detect_connectors(
        self,
        image: np.ndarray,
        components: List[Component]
    ) -> List[Connector]:
        """
        Detect connectors (lines and arrows) in image.
        
        Args:
            image: Input image
            components: List of detected components
            
        Returns:
            List of Connector objects
        """
        print(f"  Connector detection: Processing image with {len(components)} components")
        
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        # Create mask to exclude component regions
        mask = self._create_component_mask(image.shape[:2], components)
        
        # Apply mask to gray image
        masked_gray = cv2.bitwise_and(gray, gray, mask=mask)
        
        # Edge detection
        edges = cv2.Canny(masked_gray, 50, 150, apertureSize=3)
        
        # Detect lines using Hough transform
        lines = cv2.HoughLinesP(
            edges,
            rho=1,
            theta=np.pi / 180,
            threshold=50,
            minLineLength=self.min_line_length,
            maxLineGap=self.max_line_gap
        )
        
        if lines is None:
            print("  Connector detection: No lines found")
            return []
        
        print(f"  Connector detection: Found {len(lines)} raw line segments")
        
        # Merge nearby line segments
        merged_lines = self._merge_line_segments(lines)
        print(f"  Connector detection: Merged into {len(merged_lines)} connectors")
        
        # Create Connector objects
        connectors = []
        for i, (start, end) in enumerate(merged_lines):
            # Detect arrowhead
            has_arrowhead, direction = self._detect_arrow_direction(
                gray, start, end
            )
            
            # Create connector
            connector = Connector(
                id=f"L{i + 1}",
                start_point=start,
                end_point=end,
                path=[start, end],  # Simplified path
                has_arrowhead=has_arrowhead,
                direction=direction,
                confidence=0.7  # Base confidence
            )
            
            connectors.append(connector)
        
        return connectors
    
    def _create_component_mask(
        self,
        image_shape: Tuple[int, int],
        components: List[Component]
    ) -> np.ndarray:
        """
        Create mask that excludes component regions.
        This helps isolate connectors from component shapes.
        """
        mask = np.ones(image_shape, dtype=np.uint8) * 255
        
        for comp in components:
            # Exclude component interior, keep a border
            bbox = comp.bbox
            padding = 5
            
            x1 = max(0, bbox.x_min + padding)
            y1 = max(0, bbox.y_min + padding)
            x2 = min(image_shape[1], bbox.x_max - padding)
            y2 = min(image_shape[0], bbox.y_max - padding)
            
            mask[y1:y2, x1:x2] = 0
        
        return mask
    
    def _merge_line_segments(
        self,
        lines: np.ndarray,
        distance_threshold: float = 20.0,
        angle_threshold: float = 15.0
    ) -> List[Tuple[Tuple[int, int], Tuple[int, int]]]:
        """
        Merge nearby line segments that appear to be part of same connector.
        
        Args:
            lines: Array of line segments from HoughLinesP
            distance_threshold: Max distance between endpoints to merge
            angle_threshold: Max angle difference (degrees) to merge
            
        Returns:
            List of merged line segments
        """
        segments = []
        for line in lines[:, 0]:
            try:
                x1, y1, x2, y2 = line
                segments.append(((int(x1), int(y1)), (int(x2), int(y2))))
            except (TypeError, ValueError) as e:
                # Skip malformed line
                continue
        
        merged = []
        used = set()
        
        for i, (start1, end1) in enumerate(segments):
            if i in used:
                continue
            
            # Start with current segment
            current_start = start1
            current_end = end1
            used.add(i)
            
            # Try to extend by merging with nearby segments
            merged_any = True
            while merged_any:
                merged_any = False
                
                for j, (start2, end2) in enumerate(segments):
                    if j in used:
                        continue
                    
                    # Check if segments can be merged
                    # Case 1: end1 connects to start2
                    dist1 = self._point_distance(current_end, start2)
                    if dist1 < distance_threshold:
                        angle_diff = self._angle_difference(
                            current_start, current_end, start2, end2
                        )
                        
                        if angle_diff < angle_threshold:
                            current_end = end2
                            used.add(j)
                            merged_any = True
                            continue
                    
                    # Case 2: end1 connects to end2
                    dist2 = self._point_distance(current_end, end2)
                    if dist2 < distance_threshold:
                        angle_diff = self._angle_difference(
                            current_start, current_end, end2, start2
                        )
                        
                        if angle_diff < angle_threshold:
                            current_end = start2
                            used.add(j)
                            merged_any = True
                            continue
            
            merged.append((current_start, current_end))
        
        return merged
    
    def _point_distance(
        self,
        p1: Tuple[int, int],
        p2: Tuple[int, int]
    ) -> float:
        """Calculate Euclidean distance between two points."""
        return ((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2) ** 0.5
    
    def _angle_difference(
        self,
        start1: Tuple[int, int],
        end1: Tuple[int, int],
        start2: Tuple[int, int],
        end2: Tuple[int, int]
    ) -> float:
        """Calculate angle difference between two line segments (degrees)."""
        # Vector for line 1
        dx1 = end1[0] - start1[0]
        dy1 = end1[1] - start1[1]
        
        # Vector for line 2
        dx2 = end2[0] - start2[0]
        dy2 = end2[1] - start2[1]
        
        # Angle for each line
        angle1 = np.arctan2(dy1, dx1)
        angle2 = np.arctan2(dy2, dx2)
        
        # Difference in radians
        diff = abs(angle1 - angle2)
        
        # Normalize to [0, pi]
        if diff > np.pi:
            diff = 2 * np.pi - diff
        
        # Convert to degrees
        return np.degrees(diff)
    
    def _detect_arrow_direction(
        self,
        gray: np.ndarray,
        start: Tuple[int, int],
        end: Tuple[int, int],
        search_radius: int = 15
    ) -> Tuple[bool, Direction]:
        """
        Detect if line has arrowhead and determine direction.
        
        Returns:
            Tuple of (has_arrowhead, direction)
        """
        # Check for arrowhead at end point
        has_end_arrow = self._has_arrowhead_at_point(gray, end, start, search_radius)
        
        # Check for arrowhead at start point (bidirectional)
        has_start_arrow = self._has_arrowhead_at_point(gray, start, end, search_radius)
        
        if has_end_arrow and has_start_arrow:
            return True, Direction.BIDIRECTIONAL
        elif has_end_arrow:
            return True, Direction.FORWARD
        elif has_start_arrow:
            return True, Direction.BACKWARD
        else:
            return False, Direction.UNKNOWN
    
    def _has_arrowhead_at_point(
        self,
        gray: np.ndarray,
        point: Tuple[int, int],
        opposite_point: Tuple[int, int],
        search_radius: int
    ) -> bool:
        """Check if there's an arrowhead at given point."""
        x, y = point
        h, w = gray.shape
        
        # Boundary check
        if x < search_radius or x >= w - search_radius:
            return False
        if y < search_radius or y >= h - search_radius:
            return False
        
        # Extract region around point
        region = gray[
            y - search_radius:y + search_radius,
            x - search_radius:x + search_radius
        ]
        
        # Threshold
        _, binary = cv2.threshold(region, 127, 255, cv2.THRESH_BINARY_INV)
        
        # Find contours
        contours, _ = cv2.findContours(
            binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        
        # Look for small triangular shapes
        for contour in contours:
            area = cv2.contourArea(contour)
            
            if 30 < area < 400:  # Reasonable arrowhead size
                epsilon = 0.04 * cv2.arcLength(contour, True)
                approx = cv2.approxPolyDP(contour, epsilon, True)
                
                # Triangle (3 vertices) or quad (4 vertices, might be arrow)
                if len(approx) in [3, 4]:
                    return True
        
        return False
    
    def associate_connectors_with_components(
        self,
        connectors: List[Connector],
        components: List[Component]
    ) -> List[Connection]:
        """
        Associate connectors with components to form connections.
        
        Args:
            connectors: List of detected connectors
            components: List of detected components
            
        Returns:
            List of Connection objects
        """
        print(f"  Connection association: {len(connectors)} connectors, "
              f"{len(components)} components")
        
        connections = []
        
        for connector in connectors:
            # Find source component (near start point)
            source = self._find_nearest_component(
                connector.start_point, components
            )
            
            # Find target component (near end point)
            target = self._find_nearest_component(
                connector.end_point, components
            )
            
            if source and target and source != target:
                # Determine direction
                direction = connector.direction
                
                # If direction is unknown but we have arrowhead, assume forward
                if direction == Direction.UNKNOWN and connector.has_arrowhead:
                    direction = Direction.FORWARD
                
                # Calculate connection confidence
                confidence = self._calculate_connection_confidence(
                    connector, source, target
                )
                
                connection = Connection(
                    source_id=source.id,
                    target_id=target.id,
                    connector_id=connector.id,
                    direction=direction,
                    confidence=confidence
                )
                
                connections.append(connection)
        
        print(f"  Connection association: Created {len(connections)} connections")
        
        return connections
    
    def _find_nearest_component(
        self,
        point: Tuple[int, int],
        components: List[Component]
    ) -> Optional[Component]:
        """Find component nearest to given point."""
        min_distance = float('inf')
        nearest = None
        
        for comp in components:
            distance = comp.bbox.distance_to_point(*point)
            
            if distance < min_distance:
                min_distance = distance
                nearest = comp
        
        # Only return if within threshold
        if min_distance < self.connection_distance_threshold:
            return nearest
        
        return None
    
    def _calculate_connection_confidence(
        self,
        connector: Connector,
        source: Component,
        target: Component
    ) -> float:
        """Calculate confidence score for connection."""
        # Start with connector confidence
        confidence = connector.confidence
        
        # Factor in distance from connector endpoints to components
        start_dist = source.bbox.distance_to_point(*connector.start_point)
        end_dist = target.bbox.distance_to_point(*connector.end_point)
        
        # Normalize distances (closer = higher confidence)
        start_conf = max(0.0, 1.0 - (start_dist / self.connection_distance_threshold))
        end_conf = max(0.0, 1.0 - (end_dist / self.connection_distance_threshold))
        
        # Average all factors
        confidence = (confidence + start_conf + end_conf) / 3.0
        
        return confidence


def test_connector_detector():
    """Test connector detection."""
    # Create test image
    img = np.ones((400, 600, 3), dtype=np.uint8) * 255
    
    # Draw two components
    cv2.rectangle(img, (50, 150), (150, 250), (0, 0, 0), 2)
    cv2.rectangle(img, (450, 150), (550, 250), (0, 0, 0), 2)
    
    # Draw connector
    cv2.line(img, (150, 200), (450, 200), (0, 0, 0), 2)
    # Draw arrowhead
    cv2.arrowedLine(img, (150, 200), (450, 200), (0, 0, 0), 2, tipLength=0.05)
    
    # Create mock components
    from models import Component, VisualShape, ShapeType, BBox
    comp1 = Component(
        "C1", "Source", BBox(50, 150, 150, 250),
        VisualShape(ShapeType.RECTANGLE, BBox(50, 150, 150, 250), 0.9)
    )
    comp2 = Component(
        "C2", "Target", BBox(450, 150, 550, 250),
        VisualShape(ShapeType.RECTANGLE, BBox(450, 150, 550, 250), 0.9)
    )
    
    detector = ConnectorDetector()
    connectors = detector.detect_connectors(img, [comp1, comp2])
    
    print(f"\nDetected {len(connectors)} connectors")
    
    connections = detector.associate_connectors_with_components(
        connectors, [comp1, comp2]
    )
    
    print(f"Created {len(connections)} connections")
    for conn in connections:
        print(f"  {conn.source_id} → {conn.target_id} "
              f"(dir={conn.direction.value}, conf={conn.confidence:.2f})")


if __name__ == "__main__":
    test_connector_detector()
