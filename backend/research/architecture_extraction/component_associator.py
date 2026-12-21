"""
Associate OCR labels with visual shapes to form components.
Phase 4: OCR-to-component association.
"""
from typing import List, Tuple, Optional
from models import (
    OCRDetection, VisualShape, Component, BBox, ShapeType
)


class ComponentAssociator:
    """Associate OCR text with visual shapes to identify components."""
    
    def __init__(
        self,
        containment_iou_threshold: float = 0.3,
        proximity_threshold: float = 50.0,
        min_association_confidence: float = 0.4
    ):
        """
        Initialize component associator.
        
        Args:
            containment_iou_threshold: Min IoU for containment-based association
            proximity_threshold: Max distance for proximity-based association
            min_association_confidence: Minimum confidence to create association
        """
        self.containment_iou_threshold = containment_iou_threshold
        self.proximity_threshold = proximity_threshold
        self.min_association_confidence = min_association_confidence
    
    def associate(
        self,
        ocr_detections: List[OCRDetection],
        shapes: List[VisualShape]
    ) -> Tuple[List[Component], List[OCRDetection], List[VisualShape]]:
        """
        Associate OCR detections with visual shapes to create components.
        
        Args:
            ocr_detections: List of OCR text detections
            shapes: List of visual shapes
            
        Returns:
            Tuple of:
            - List of Component objects
            - Unassociated OCR detections
            - Unassociated shapes
        """
        print(f"  Association: {len(ocr_detections)} OCR items, {len(shapes)} shapes")
        
        components = []
        used_ocr = set()
        used_shapes = set()
        
        # Strategy 1: Containment-based association
        # OCR text inside shape bounding box
        for i, ocr in enumerate(ocr_detections):
            best_shape_idx = None
            best_score = 0.0
            
            for j, shape in enumerate(shapes):
                if j in used_shapes:
                    continue
                
                # Check if OCR is contained in shape
                if shape.bbox.contains_bbox(ocr.bbox):
                    # Calculate IoU
                    iou = shape.bbox.intersection_over_union(ocr.bbox)
                    
                    # Score based on IoU and shape confidence
                    score = (iou + shape.confidence) / 2.0
                    
                    if score > best_score and score > self.min_association_confidence:
                        best_score = score
                        best_shape_idx = j
            
            if best_shape_idx is not None:
                # Create component
                shape = shapes[best_shape_idx]
                
                # Determine if container
                is_container = self._is_likely_container(shape, ocr_detections)
                
                component = Component(
                    id=f"C{len(components) + 1}",
                    label=ocr.text,
                    bbox=shape.bbox,
                    shape=shape,
                    ocr_confidence=ocr.confidence,
                    shape_confidence=shape.confidence,
                    is_container=is_container
                )
                
                components.append(component)
                used_ocr.add(i)
                used_shapes.add(best_shape_idx)
        
        print(f"  Association: Containment-based → {len(components)} components")
        
        # Strategy 2: Proximity-based association
        # OCR text near shape but not inside
        remaining_ocr = [ocr for i, ocr in enumerate(ocr_detections) if i not in used_ocr]
        remaining_shapes = [shape for i, shape in enumerate(shapes) if i not in used_shapes]
        
        for ocr in remaining_ocr:
            best_shape = None
            best_distance = float('inf')
            
            for shape in remaining_shapes:
                # Calculate distance from OCR center to shape
                distance = shape.bbox.distance_to_point(*ocr.bbox.center)
                
                if distance < best_distance and distance < self.proximity_threshold:
                    best_distance = distance
                    best_shape = shape
            
            if best_shape is not None:
                # Calculate confidence based on distance
                proximity_conf = max(0.0, 1.0 - (best_distance / self.proximity_threshold))
                assoc_conf = (proximity_conf + best_shape.confidence + ocr.confidence) / 3.0
                
                if assoc_conf > self.min_association_confidence:
                    is_container = self._is_likely_container(best_shape, ocr_detections)
                    
                    component = Component(
                        id=f"C{len(components) + 1}",
                        label=ocr.text,
                        bbox=best_shape.bbox,
                        shape=best_shape,
                        ocr_confidence=ocr.confidence,
                        shape_confidence=best_shape.confidence,
                        is_container=is_container
                    )
                    
                    components.append(component)
                    used_ocr.add(ocr_detections.index(ocr))
                    remaining_shapes.remove(best_shape)
        
        print(f"  Association: Proximity-based → {len(components)} total components")
        
        # Strategy 3: Create components for shapes without labels
        # These might be visual elements like databases, actors, etc.
        for i, shape in enumerate(shapes):
            if i not in used_shapes:
                # Only create component if shape is substantial
                if shape.bbox.area > 1000:
                    component = Component(
                        id=f"C{len(components) + 1}",
                        label=None,  # No label
                        bbox=shape.bbox,
                        shape=shape,
                        ocr_confidence=None,
                        shape_confidence=shape.confidence,
                        is_container=shape.shape_type == ShapeType.CONTAINER
                    )
                    
                    components.append(component)
                    used_shapes.add(i)
        
        print(f"  Association: Added unlabeled shapes → {len(components)} total components")
        
        # Identify unassociated items
        unassociated_ocr = [ocr for i, ocr in enumerate(ocr_detections) if i not in used_ocr]
        unassociated_shapes = [shape for i, shape in enumerate(shapes) if i not in used_shapes]
        
        print(f"  Association: Unassociated → {len(unassociated_ocr)} OCR, "
              f"{len(unassociated_shapes)} shapes")
        
        return components, unassociated_ocr, unassociated_shapes
    
    def _is_likely_container(
        self,
        shape: VisualShape,
        all_ocr: List[OCRDetection]
    ) -> bool:
        """
        Determine if a shape is likely a container.
        
        Heuristics:
        - Large area
        - Contains multiple OCR items
        - Explicitly marked as container type
        """
        # Explicit container type
        if shape.shape_type == ShapeType.CONTAINER:
            return True
        
        # Large shapes might be containers
        if shape.bbox.area > 50000:
            # Count OCR items inside
            contained_count = sum(
                1 for ocr in all_ocr
                if shape.bbox.contains_bbox(ocr.bbox)
            )
            
            # If contains multiple items, likely a container
            return contained_count > 2
        
        return False
    
    def filter_nested_components(self, components: List[Component]) -> List[Component]:
        """
        Filter out components that are completely nested inside others.
        Keep the container, remove the nested component.
        
        Args:
            components: List of components
            
        Returns:
            Filtered list with nested components removed
        """
        filtered = []
        
        for i, comp_i in enumerate(components):
            is_nested = False
            
            for j, comp_j in enumerate(components):
                if i == j:
                    continue
                
                # Check if comp_i is nested inside comp_j
                if comp_j.bbox.contains_bbox(comp_i.bbox):
                    # comp_i is nested inside comp_j
                    # Only mark as nested if comp_j is significantly larger
                    area_ratio = comp_j.bbox.area / comp_i.bbox.area
                    
                    if area_ratio > 2.0:  # At least 2x larger
                        is_nested = True
                        comp_j.is_container = True  # Mark outer as container
                        break
            
            if not is_nested:
                filtered.append(comp_i)
        
        if len(filtered) < len(components):
            print(f"  Association: Filtered {len(components) - len(filtered)} nested components")
        
        return filtered


def test_component_associator():
    """Test component association."""
    from models import BBox, OCRDetection, VisualShape, ShapeType
    
    # Create test data
    ocr1 = OCRDetection("FastAPI", BBox(110, 60, 190, 90), 0.95, 1)
    ocr2 = OCRDetection("React", BBox(310, 60, 390, 90), 0.92, 1)
    
    shape1 = VisualShape(ShapeType.RECTANGLE, BBox(100, 50, 200, 100), 0.9)
    shape2 = VisualShape(ShapeType.RECTANGLE, BBox(300, 50, 400, 100), 0.85)
    
    associator = ComponentAssociator()
    components, unassoc_ocr, unassoc_shapes = associator.associate(
        [ocr1, ocr2], [shape1, shape2]
    )
    
    print(f"\nCreated {len(components)} components:")
    for comp in components:
        print(f"  {comp.id}: {comp.label} at {comp.bbox.to_list()}")


if __name__ == "__main__":
    test_component_associator()
