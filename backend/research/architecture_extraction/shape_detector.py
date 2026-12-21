"""
Visual shape detection using OpenCV.
Phase 3: Detect rectangles, circles, lines, and arrows.
"""
import cv2
import numpy as np
from typing import List, Tuple, Optional
from models import VisualShape, BBox, ShapeType


class ShapeDetector:
    """Detect visual shapes in architecture diagrams."""
    
    def __init__(
        self,
        min_area: int = 500,
        max_area_ratio: float = 0.5,
        min_aspect_ratio: float = 0.1,
        max_aspect_ratio: float = 10.0
    ):
        """
        Initialize shape detector.
        
        Args:
            min_area: Minimum area for valid shapes
            max_area_ratio: Maximum ratio of shape area to image area
            min_aspect_ratio: Minimum width/height ratio
            max_aspect_ratio: Maximum width/height ratio
        """
        self.min_area = min_area
        self.max_area_ratio = max_area_ratio
        self.min_aspect_ratio = min_aspect_ratio
        self.max_aspect_ratio = max_aspect_ratio
    
    def detect_shapes(self, image: np.ndarray) -> List[VisualShape]:
        """
        Detect all shapes in image.
        
        Args:
            image: Input image (RGB)
            
        Returns:
            List of detected VisualShape objects
        """
        print(f"  Shape detection: Processing {image.shape[1]}x{image.shape[0]} image")
        
        # Convert to grayscale
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        # Apply adaptive thresholding
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, 11, 2
        )
        
        # Find contours
        contours, _ = cv2.findContours(
            binary, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE
        )
        
        print(f"  Shape detection: Found {len(contours)} raw contours")
        
        shapes = []
        image_area = image.shape[0] * image.shape[1]
        
        for contour in contours:
            # Filter by area
            area = cv2.contourArea(contour)
            if area < self.min_area:
                continue
            
            if area > image_area * self.max_area_ratio:
                continue  # Too large, probably background
            
            # Get bounding rectangle
            x, y, w, h = cv2.boundingRect(contour)
            
            # Filter by aspect ratio
            aspect_ratio = w / h if h > 0 else 0
            if aspect_ratio < self.min_aspect_ratio or aspect_ratio > self.max_aspect_ratio:
                continue
            
            # Classify shape type
            shape_type, confidence = self._classify_shape(contour, area)
            
            if shape_type == ShapeType.UNKNOWN:
                continue
            
            bbox = BBox(x, y, x + w, y + h)
            
            # Check if filled
            is_filled = self._is_filled(binary, contour)
            
            shape = VisualShape(
                shape_type=shape_type,
                bbox=bbox,
                confidence=confidence,
                contour=contour.tolist(),
                is_filled=is_filled
            )
            
            shapes.append(shape)
        
        print(f"  Shape detection: Classified {len(shapes)} valid shapes")
        
        return shapes
    
    def _classify_shape(self, contour: np.ndarray, area: float) -> Tuple[ShapeType, float]:
        """
        Classify contour into shape type.
        
        Returns:
            Tuple of (ShapeType, confidence)
        """
        # Approximate contour to polygon
        epsilon = 0.02 * cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, epsilon, True)
        
        num_vertices = len(approx)
        
        # Rectangle or rounded rectangle
        if num_vertices == 4:
            # Check if corners are roughly 90 degrees
            x, y, w, h = cv2.boundingRect(contour)
            contour_area = cv2.contourArea(contour)
            rect_area = w * h
            
            if rect_area > 0:
                extent = contour_area / rect_area
                
                if extent > 0.9:
                    return ShapeType.RECTANGLE, 0.9
                elif extent > 0.75:
                    return ShapeType.ROUNDED_RECTANGLE, 0.8
        
        # Circle or ellipse
        elif num_vertices > 6:
            # Fit ellipse (requires at least 5 points)
            if len(contour) >= 5:
                try:
                    ellipse = cv2.fitEllipse(contour)
                    (center, axes, angle) = ellipse
                    major_axis = max(axes)
                    minor_axis = min(axes)
                    
                    if major_axis > 0:
                        circularity = minor_axis / major_axis
                        
                        if circularity > 0.9:
                            return ShapeType.CIRCLE, 0.85
                        elif circularity > 0.6:
                            return ShapeType.ELLIPSE, 0.75
                except:
                    pass
        
        # Container (large, low vertex count, but not quite rectangular)
        x, y, w, h = cv2.boundingRect(contour)
        if w > 200 and h > 200:  # Large shapes might be containers
            return ShapeType.CONTAINER, 0.6
        
        return ShapeType.UNKNOWN, 0.0
    
    def _is_filled(self, binary: np.ndarray, contour: np.ndarray) -> bool:
        """Check if contour is filled or just an outline."""
        # Create mask
        mask = np.zeros_like(binary)
        cv2.drawContours(mask, [contour], -1, 255, -1)
        
        # Get pixels inside contour
        inside_pixels = binary[mask == 255]
        
        if len(inside_pixels) == 0:
            return False
        
        # Check fill ratio
        fill_ratio = np.sum(inside_pixels > 0) / len(inside_pixels)
        
        return fill_ratio > 0.5
    
    def detect_lines(self, image: np.ndarray) -> List[Tuple[Tuple[int, int], Tuple[int, int]]]:
        """
        Detect lines using Hough Line Transform.
        
        Args:
            image: Input image
            
        Returns:
            List of line segments as ((x1, y1), (x2, y2))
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
        
        line_segments = []
        
        if lines is not None:
            for line in lines:
                x1, y1, x2, y2 = line[0]
                line_segments.append(((x1, y1), (x2, y2)))
        
        print(f"  Line detection: Found {len(line_segments)} line segments")
        
        return line_segments
    
    def detect_arrows(self, image: np.ndarray) -> List[Tuple[Tuple[int, int], Tuple[int, int], bool]]:
        """
        Detect arrows in image.
        
        Args:
            image: Input image
            
        Returns:
            List of (start_point, end_point, has_arrowhead)
        """
        # Detect lines first
        lines = self.detect_lines(image)
        
        # Convert to grayscale for arrowhead detection
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        
        arrows = []
        
        for (x1, y1), (x2, y2) in lines:
            # Check for arrowhead at end point
            has_arrowhead = self._detect_arrowhead(gray, (x2, y2), (x1, y1))
            
            arrows.append(((x1, y1), (x2, y2), has_arrowhead))
        
        return arrows
    
    def _detect_arrowhead(
        self,
        gray: np.ndarray,
        end_point: Tuple[int, int],
        start_point: Tuple[int, int],
        search_radius: int = 15
    ) -> bool:
        """
        Check if there's an arrowhead near the end point.
        Simple heuristic: look for triangular region near endpoint.
        """
        x, y = end_point
        h, w = gray.shape
        
        # Boundary check
        if x < search_radius or x >= w - search_radius:
            return False
        if y < search_radius or y >= h - search_radius:
            return False
        
        # Extract region around endpoint
        region = gray[
            y - search_radius:y + search_radius,
            x - search_radius:x + search_radius
        ]
        
        # Apply threshold
        _, binary = cv2.threshold(region, 127, 255, cv2.THRESH_BINARY_INV)
        
        # Look for small triangular contours
        contours, _ = cv2.findContours(
            binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        
        for contour in contours:
            area = cv2.contourArea(contour)
            
            # Small triangular regions (50-300 pixels)
            if 50 < area < 300:
                epsilon = 0.04 * cv2.arcLength(contour, True)
                approx = cv2.approxPolyDP(contour, epsilon, True)
                
                # Triangle has 3 vertices
                if len(approx) == 3:
                    return True
        
        return False


def test_shape_detector():
    """Test shape detection."""
    # Create test image
    img = np.ones((600, 800, 3), dtype=np.uint8) * 255
    
    # Draw rectangle
    cv2.rectangle(img, (50, 50), (200, 150), (0, 0, 0), 2)
    
    # Draw rounded rectangle (approximate)
    cv2.rectangle(img, (250, 50), (400, 150), (0, 0, 0), 2)
    
    # Draw circle
    cv2.circle(img, (500, 100), 50, (0, 0, 0), 2)
    
    # Draw line
    cv2.line(img, (200, 100), (250, 100), (0, 0, 0), 2)
    
    detector = ShapeDetector()
    shapes = detector.detect_shapes(img)
    
    print(f"\nDetected {len(shapes)} shapes:")
    for shape in shapes:
        print(f"  {shape.shape_type.value} at {shape.bbox.to_list()} "
              f"(conf={shape.confidence:.2f})")


if __name__ == "__main__":
    test_shape_detector()
