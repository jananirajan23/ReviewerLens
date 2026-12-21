"""
Visual debugging output with annotated diagrams.
Phase 8: Generate annotated images showing detected structures.
"""
import cv2
import numpy as np
from pathlib import Path
from typing import List, Tuple
from models import (
    ArchitectureGraph, Component, Connector, Connection,
    OCRDetection, VisualShape, BBox
)


class Visualizer:
    """Create annotated visualizations of extraction results."""
    
    # Color scheme (BGR format for OpenCV)
    COLOR_COMPONENT = (0, 255, 0)        # Green
    COLOR_CONTAINER = (255, 165, 0)       # Orange
    COLOR_OCR = (255, 0, 0)               # Blue
    COLOR_CONNECTOR = (0, 0, 255)         # Red
    COLOR_UNASSOCIATED_OCR = (128, 128, 128)  # Gray
    COLOR_UNASSOCIATED_SHAPE = (200, 200, 0)  # Cyan
    COLOR_TEXT = (0, 0, 0)                # Black
    COLOR_ARROW = (255, 0, 255)           # Magenta
    
    def __init__(self, font_scale: float = 0.5, thickness: int = 2):
        """
        Initialize visualizer.
        
        Args:
            font_scale: Font scale for text annotations
            thickness: Line thickness for bounding boxes
        """
        self.font_scale = font_scale
        self.thickness = thickness
        self.font = cv2.FONT_HERSHEY_SIMPLEX
    
    def annotate_image(
        self,
        image: np.ndarray,
        graph: ArchitectureGraph
    ) -> np.ndarray:
        """
        Create annotated version of image with all detected structures.
        
        Args:
            image: Original image
            graph: Extracted architecture graph
            
        Returns:
            Annotated image
        """
        # Create copy of image
        annotated = image.copy()
        
        # Draw in layers (bottom to top)
        
        # Layer 1: Unassociated shapes (background)
        for shape in graph.unassociated_shapes:
            self._draw_bbox(
                annotated, shape.bbox,
                self.COLOR_UNASSOCIATED_SHAPE, 1, dashed=True
            )
        
        # Layer 2: Containers
        for container in graph.containers:
            self._draw_component(annotated, container, is_container=True)
        
        # Layer 3: Components
        for component in graph.components:
            self._draw_component(annotated, component, is_container=False)
        
        # Layer 4: Connectors
        for connector in graph.connectors:
            self._draw_connector(annotated, connector)
        
        # Layer 5: Unassociated OCR
        for ocr in graph.unassociated_ocr:
            self._draw_bbox(
                annotated, ocr.bbox,
                self.COLOR_UNASSOCIATED_OCR, 1, dashed=True
            )
            self._draw_text(
                annotated, f"?{ocr.text}",
                (ocr.bbox.x_min, ocr.bbox.y_min - 5),
                self.COLOR_UNASSOCIATED_OCR, 0.4
            )
        
        # Layer 6: Add legend
        self._draw_legend(annotated)
        
        return annotated
    
    def _draw_component(
        self,
        image: np.ndarray,
        component: Component,
        is_container: bool
    ):
        """Draw component with bounding box and label."""
        color = self.COLOR_CONTAINER if is_container else self.COLOR_COMPONENT
        
        # Draw bounding box
        self._draw_bbox(image, component.bbox, color, self.thickness)
        
        # Draw component ID
        id_text = f"{component.id}"
        if component.label:
            id_text += f": {component.label}"
        
        # Position text above bounding box
        text_pos = (component.bbox.x_min, component.bbox.y_min - 5)
        self._draw_text(image, id_text, text_pos, color, self.font_scale)
        
        # Draw confidence if available
        if component.shape_confidence:
            conf_text = f"{component.shape_confidence:.2f}"
            conf_pos = (component.bbox.x_max - 40, component.bbox.y_min - 5)
            self._draw_text(image, conf_text, conf_pos, color, 0.4)
    
    def _draw_connector(self, image: np.ndarray, connector: Connector):
        """Draw connector line with direction indicator."""
        start = connector.start_point
        end = connector.end_point
        
        # Draw line
        cv2.line(
            image, start, end,
            self.COLOR_CONNECTOR, self.thickness
        )
        
        # Draw arrowhead if present
        if connector.has_arrowhead:
            # Determine arrow position based on direction
            if connector.direction.value in ['forward', 'unknown']:
                self._draw_arrowhead(image, start, end)
            elif connector.direction.value == 'backward':
                self._draw_arrowhead(image, end, start)
            elif connector.direction.value == 'bidirectional':
                self._draw_arrowhead(image, start, end)
                self._draw_arrowhead(image, end, start)
        
        # Draw connector ID at midpoint
        mid_x = (start[0] + end[0]) // 2
        mid_y = (start[1] + end[1]) // 2
        self._draw_text(
            image, connector.id,
            (mid_x, mid_y - 10),
            self.COLOR_CONNECTOR, 0.4
        )
    
    def _draw_arrowhead(
        self,
        image: np.ndarray,
        start: Tuple[int, int],
        end: Tuple[int, int],
        size: int = 15
    ):
        """Draw arrowhead at end point."""
        # Calculate angle
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        angle = np.arctan2(dy, dx)
        
        # Arrow points
        arrow_angle = np.pi / 6  # 30 degrees
        
        p1 = (
            int(end[0] - size * np.cos(angle - arrow_angle)),
            int(end[1] - size * np.sin(angle - arrow_angle))
        )
        p2 = (
            int(end[0] - size * np.cos(angle + arrow_angle)),
            int(end[1] - size * np.sin(angle + arrow_angle))
        )
        
        # Draw arrow
        cv2.line(image, end, p1, self.COLOR_ARROW, self.thickness)
        cv2.line(image, end, p2, self.COLOR_ARROW, self.thickness)
    
    def _draw_bbox(
        self,
        image: np.ndarray,
        bbox: BBox,
        color: Tuple[int, int, int],
        thickness: int,
        dashed: bool = False
    ):
        """Draw bounding box."""
        if dashed:
            # Draw dashed rectangle
            self._draw_dashed_rectangle(
                image,
                (bbox.x_min, bbox.y_min),
                (bbox.x_max, bbox.y_max),
                color, thickness
            )
        else:
            cv2.rectangle(
                image,
                (bbox.x_min, bbox.y_min),
                (bbox.x_max, bbox.y_max),
                color, thickness
            )
    
    def _draw_dashed_rectangle(
        self,
        image: np.ndarray,
        pt1: Tuple[int, int],
        pt2: Tuple[int, int],
        color: Tuple[int, int, int],
        thickness: int,
        dash_length: int = 10
    ):
        """Draw dashed rectangle."""
        x1, y1 = pt1
        x2, y2 = pt2
        
        # Top edge
        self._draw_dashed_line(image, (x1, y1), (x2, y1), color, thickness, dash_length)
        # Bottom edge
        self._draw_dashed_line(image, (x1, y2), (x2, y2), color, thickness, dash_length)
        # Left edge
        self._draw_dashed_line(image, (x1, y1), (x1, y2), color, thickness, dash_length)
        # Right edge
        self._draw_dashed_line(image, (x2, y1), (x2, y2), color, thickness, dash_length)
    
    def _draw_dashed_line(
        self,
        image: np.ndarray,
        pt1: Tuple[int, int],
        pt2: Tuple[int, int],
        color: Tuple[int, int, int],
        thickness: int,
        dash_length: int
    ):
        """Draw dashed line."""
        dist = np.sqrt((pt2[0] - pt1[0])**2 + (pt2[1] - pt1[1])**2)
        dashes = int(dist / dash_length)
        
        for i in range(dashes):
            if i % 2 == 0:  # Draw every other dash
                start = (
                    int(pt1[0] + (pt2[0] - pt1[0]) * i / dashes),
                    int(pt1[1] + (pt2[1] - pt1[1]) * i / dashes)
                )
                end = (
                    int(pt1[0] + (pt2[0] - pt1[0]) * (i + 1) / dashes),
                    int(pt1[1] + (pt2[1] - pt1[1]) * (i + 1) / dashes)
                )
                cv2.line(image, start, end, color, thickness)
    
    def _draw_text(
        self,
        image: np.ndarray,
        text: str,
        position: Tuple[int, int],
        color: Tuple[int, int, int],
        font_scale: float
    ):
        """Draw text with background for readability."""
        # Get text size
        (text_width, text_height), baseline = cv2.getTextSize(
            text, self.font, font_scale, 1
        )
        
        # Draw background rectangle
        cv2.rectangle(
            image,
            (position[0], position[1] - text_height - baseline),
            (position[0] + text_width, position[1] + baseline),
            (255, 255, 255),
            -1
        )
        
        # Draw text
        cv2.putText(
            image, text, position,
            self.font, font_scale, color, 1, cv2.LINE_AA
        )
    
    def _draw_legend(self, image: np.ndarray):
        """Draw legend explaining color codes."""
        legend_items = [
            ("Components", self.COLOR_COMPONENT),
            ("Containers", self.COLOR_CONTAINER),
            ("Connectors", self.COLOR_CONNECTOR),
            ("Arrows", self.COLOR_ARROW),
            ("Unassoc. OCR", self.COLOR_UNASSOCIATED_OCR),
            ("Unassoc. Shape", self.COLOR_UNASSOCIATED_SHAPE)
        ]
        
        # Legend position (top-right corner)
        start_x = image.shape[1] - 200
        start_y = 30
        
        # Background
        cv2.rectangle(
            image,
            (start_x - 10, start_y - 20),
            (start_x + 190, start_y + len(legend_items) * 25 + 10),
            (255, 255, 255),
            -1
        )
        cv2.rectangle(
            image,
            (start_x - 10, start_y - 20),
            (start_x + 190, start_y + len(legend_items) * 25 + 10),
            (0, 0, 0),
            1
        )
        
        # Legend items
        for i, (label, color) in enumerate(legend_items):
            y = start_y + i * 25
            
            # Color box
            cv2.rectangle(
                image,
                (start_x, y - 10),
                (start_x + 20, y + 5),
                color, -1
            )
            
            # Label
            cv2.putText(
                image, label,
                (start_x + 30, y),
                self.font, 0.4, self.COLOR_TEXT, 1, cv2.LINE_AA
            )
    
    def save_annotated_image(
        self,
        annotated_image: np.ndarray,
        output_path: str
    ):
        """
        Save annotated image to file.
        
        Args:
            annotated_image: Annotated image
            output_path: Output file path
        """
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        # Convert RGB to BGR for saving
        bgr_image = cv2.cvtColor(annotated_image, cv2.COLOR_RGB2BGR)
        
        cv2.imwrite(str(output_file), bgr_image)
        print(f"  Saved annotated image to: {output_path}")
    
    def create_comparison_view(
        self,
        original: np.ndarray,
        annotated: np.ndarray
    ) -> np.ndarray:
        """
        Create side-by-side comparison of original and annotated images.
        
        Args:
            original: Original image
            annotated: Annotated image
            
        Returns:
            Combined comparison image
        """
        # Resize if images are too large
        max_width = 1920
        if original.shape[1] > max_width // 2:
            scale = (max_width // 2) / original.shape[1]
            new_width = int(original.shape[1] * scale)
            new_height = int(original.shape[0] * scale)
            
            original = cv2.resize(original, (new_width, new_height))
            annotated = cv2.resize(annotated, (new_width, new_height))
        
        # Create side-by-side view
        comparison = np.hstack([original, annotated])
        
        # Add labels
        cv2.putText(
            comparison, "ORIGINAL",
            (20, 40),
            self.font, 1.0, (0, 0, 0), 2, cv2.LINE_AA
        )
        
        cv2.putText(
            comparison, "DETECTED STRUCTURE",
            (original.shape[1] + 20, 40),
            self.font, 1.0, (0, 0, 0), 2, cv2.LINE_AA
        )
        
        return comparison


def test_visualizer():
    """Test visualizer."""
    from models import Component, Connector, BBox, Direction, VisualShape, ShapeType
    from graph_builder import GraphBuilder
    
    # Create test image
    img = np.ones((400, 600, 3), dtype=np.uint8) * 255
    
    # Create test components
    comp1 = Component(
        "C1", "API", BBox(50, 100, 150, 180),
        VisualShape(ShapeType.RECTANGLE, BBox(50, 100, 150, 180), 0.9),
        0.95, 0.9
    )
    comp2 = Component(
        "C2", "DB", BBox(450, 100, 550, 180),
        VisualShape(ShapeType.CIRCLE, BBox(450, 100, 550, 180), 0.85),
        0.92, 0.85
    )
    
    connector = Connector(
        "L1", (150, 140), (450, 140),
        [(150, 140), (450, 140)],
        True, Direction.FORWARD, 0.8
    )
    
    # Build graph
    builder = GraphBuilder()
    graph = builder.build_graph(
        "test_diagram.png", 1,
        [comp1, comp2], [connector], [], [], []
    )
    
    # Visualize
    visualizer = Visualizer()
    annotated = visualizer.annotate_image(img, graph)
    
    # Save
    visualizer.save_annotated_image(annotated, "test_output/test_annotated.png")
    
    print("Test visualization complete")


if __name__ == "__main__":
    test_visualizer()
