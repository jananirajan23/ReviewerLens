"""
Data models for architecture diagram extraction.
Research prototype - not production code.
"""
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
from enum import Enum


class Direction(str, Enum):
    """Connection direction."""
    FORWARD = "forward"
    BACKWARD = "backward"
    BIDIRECTIONAL = "bidirectional"
    UNKNOWN = "unknown"


class ShapeType(str, Enum):
    """Detected shape types."""
    RECTANGLE = "rectangle"
    ROUNDED_RECTANGLE = "rounded_rectangle"
    CIRCLE = "circle"
    ELLIPSE = "ellipse"
    CONTAINER = "container"
    LINE = "line"
    ARROW = "arrow"
    UNKNOWN = "unknown"


@dataclass
class BBox:
    """Bounding box representation [x_min, y_min, x_max, y_max]."""
    x_min: int
    y_min: int
    x_max: int
    y_max: int
    
    @property
    def center(self) -> Tuple[int, int]:
        """Return center point of bounding box."""
        return ((self.x_min + self.x_max) // 2, (self.y_min + self.y_max) // 2)
    
    @property
    def width(self) -> int:
        """Return width of bounding box."""
        return self.x_max - self.x_min
    
    @property
    def height(self) -> int:
        """Return height of bounding box."""
        return self.y_max - self.y_min
    
    @property
    def area(self) -> int:
        """Return area of bounding box."""
        return self.width * self.height
    
    def contains_point(self, x: int, y: int) -> bool:
        """Check if point is inside bounding box."""
        return self.x_min <= x <= self.x_max and self.y_min <= y <= self.y_max
    
    def contains_bbox(self, other: 'BBox') -> bool:
        """Check if another bbox is completely inside this one."""
        return (self.x_min <= other.x_min and 
                self.y_min <= other.y_min and
                self.x_max >= other.x_max and 
                self.y_max >= other.y_max)
    
    def overlaps(self, other: 'BBox') -> bool:
        """Check if this bbox overlaps with another."""
        return not (self.x_max < other.x_min or 
                   self.x_min > other.x_max or
                   self.y_max < other.y_min or 
                   self.y_min > other.y_max)
    
    def intersection_over_union(self, other: 'BBox') -> float:
        """Calculate IoU with another bbox."""
        if not self.overlaps(other):
            return 0.0
        
        # Calculate intersection
        x_min = max(self.x_min, other.x_min)
        y_min = max(self.y_min, other.y_min)
        x_max = min(self.x_max, other.x_max)
        y_max = min(self.y_max, other.y_max)
        
        intersection = (x_max - x_min) * (y_max - y_min)
        union = self.area + other.area - intersection
        
        return intersection / union if union > 0 else 0.0
    
    def distance_to_point(self, x: int, y: int) -> float:
        """Calculate minimum distance from point to bbox."""
        if self.contains_point(x, y):
            return 0.0
        
        # Find closest point on bbox
        closest_x = max(self.x_min, min(x, self.x_max))
        closest_y = max(self.y_min, min(y, self.y_max))
        
        return ((x - closest_x) ** 2 + (y - closest_y) ** 2) ** 0.5
    
    def to_list(self) -> List[int]:
        """Convert to list format."""
        return [self.x_min, self.y_min, self.x_max, self.y_max]
    
    def to_dict(self) -> Dict[str, int]:
        """Convert to dictionary format."""
        return {
            "x_min": self.x_min,
            "y_min": self.y_min,
            "x_max": self.x_max,
            "y_max": self.y_max,
            "width": self.width,
            "height": self.height
        }


@dataclass
class OCRDetection:
    """OCR text detection with bounding box."""
    text: str
    bbox: BBox
    confidence: float
    page: int = 1
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "confidence": round(self.confidence, 3),
            "page": self.page
        }


@dataclass
class VisualShape:
    """Detected visual shape."""
    shape_type: ShapeType
    bbox: BBox
    confidence: float
    contour: Optional[List[Tuple[int, int]]] = None
    is_filled: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "type": self.shape_type.value,
            "bbox": self.bbox.to_dict(),
            "confidence": round(self.confidence, 3),
            "is_filled": self.is_filled
        }


@dataclass
class Component:
    """Architectural component with label and shape."""
    id: str
    label: Optional[str]
    bbox: BBox
    shape: Optional[VisualShape]
    ocr_confidence: Optional[float] = None
    shape_confidence: Optional[float] = None
    is_container: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "label": self.label,
            "bbox": self.bbox.to_dict(),
            "shape_type": self.shape.shape_type.value if self.shape else None,
            "ocr_confidence": round(self.ocr_confidence, 3) if self.ocr_confidence else None,
            "shape_confidence": round(self.shape_confidence, 3) if self.shape_confidence else None,
            "is_container": self.is_container
        }


@dataclass
class Connector:
    """Visual connector between components."""
    id: str
    start_point: Tuple[int, int]
    end_point: Tuple[int, int]
    path: List[Tuple[int, int]]
    has_arrowhead: bool
    direction: Direction
    confidence: float
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "start_point": list(self.start_point),
            "end_point": list(self.end_point),
            "path_length": len(self.path),
            "has_arrowhead": self.has_arrowhead,
            "direction": self.direction.value,
            "confidence": round(self.confidence, 3)
        }


@dataclass
class Connection:
    """Connection between two components."""
    source_id: str
    target_id: str
    connector_id: str
    direction: Direction
    confidence: float
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "source": self.source_id,
            "target": self.target_id,
            "connector_id": self.connector_id,
            "direction": self.direction.value,
            "confidence": round(self.confidence, 3)
        }


@dataclass
class ArchitectureGraph:
    """Complete extracted architecture graph."""
    image_name: str
    page: int
    components: List[Component] = field(default_factory=list)
    containers: List[Component] = field(default_factory=list)
    connectors: List[Connector] = field(default_factory=list)
    connections: List[Connection] = field(default_factory=list)
    unassociated_ocr: List[OCRDetection] = field(default_factory=list)
    unassociated_shapes: List[VisualShape] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "image_name": self.image_name,
            "page": self.page,
            "components": [c.to_dict() for c in self.components],
            "containers": [c.to_dict() for c in self.containers],
            "connectors": [c.to_dict() for c in self.connectors],
            "connections": [c.to_dict() for c in self.connections],
            "unassociated_ocr": [o.to_dict() for o in self.unassociated_ocr],
            "unassociated_shapes": [s.to_dict() for s in self.unassociated_shapes],
            "statistics": {
                "total_components": len(self.components),
                "total_containers": len(self.containers),
                "total_connectors": len(self.connectors),
                "total_connections": len(self.connections),
                "unassociated_ocr_count": len(self.unassociated_ocr),
                "unassociated_shapes_count": len(self.unassociated_shapes)
            }
        }
