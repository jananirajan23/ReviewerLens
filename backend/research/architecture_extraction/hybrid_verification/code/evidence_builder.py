"""
Build structured evidence JSON for LLM verification.
Converts visual extraction results into machine-readable format.
"""
import json
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict

from visual_extractor import Component, Connection


class EvidenceBuilder:
    """Build structured evidence from visual extraction."""
    
    def build_evidence(
        self,
        components: List[Component],
        connections: List[Connection],
        page: int,
        image_width: int,
        image_height: int,
        paper_text: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Build structured evidence dictionary.
        
        Args:
            components: Extracted components
            connections: Detected connections
            page: Page number
            image_width: Image width
            image_height: Image height
            paper_text: Relevant paper description (optional)
            
        Returns:
            Structured evidence dictionary
        """
        # Build component evidence
        component_evidence = []
        labeled_count = 0
        unlabeled_count = 0
        
        for comp in components:
            comp_dict = {
                "id": comp.id,
                "raw_text": comp.raw_text,
                "normalized_text": comp.normalized_text,
                "bbox": list(comp.bbox),
                "center": list(comp.center),
                "visual_region": comp.visual_region,
                "ocr_confidence": round(comp.ocr_confidence, 3),
                "component_confidence": round(comp.component_confidence, 3)
            }
            component_evidence.append(comp_dict)
            
            if comp.raw_text:
                labeled_count += 1
            else:
                unlabeled_count += 1
        
        # Build connection evidence
        connection_evidence = []
        for conn in connections:
            conn_dict = {
                "source": conn.source_id,
                "target": conn.target_id,
                "direction": conn.direction,
                "confidence": round(conn.confidence, 3),
                "evidence_type": conn.evidence_type
            }
            connection_evidence.append(conn_dict)
        
        # Calculate evidence quality scores
        quality = self._calculate_quality(components, connections)
        
        # Build complete evidence structure
        evidence = {
            "diagram": {
                "page": page,
                "image_width": image_width,
                "image_height": image_height
            },
            
            "components": component_evidence,
            
            "connections": connection_evidence,
            
            "extraction_summary": {
                "total_components": len(components),
                "labeled_components": labeled_count,
                "unlabeled_components": unlabeled_count,
                "total_connections": len(connections),
                "ocr_method": "enhanced_multi_strategy + region_based"
            },
            
            "evidence_quality": {
                "ocr": round(quality["ocr"], 3),
                "components": round(quality["components"], 3),
                "connectivity": round(quality["connectivity"], 3),
                "overall": round(quality["overall"], 3)
            }
        }
        
        # Add paper text if provided
        if paper_text:
            evidence["paper_architecture_description"] = paper_text
        
        return evidence
    
    def _calculate_quality(
        self,
        components: List[Component],
        connections: List[Connection]
    ) -> Dict[str, float]:
        """
        Calculate evidence quality scores.
        
        Args:
            components: Extracted components
            connections: Detected connections
            
        Returns:
            Quality scores dict
        """
        if not components:
            return {
                "ocr": 0.0,
                "components": 0.0,
                "connectivity": 0.0,
                "overall": 0.0
            }
        
        # OCR quality: average confidence of labeled components
        labeled_comps = [c for c in components if c.raw_text]
        if labeled_comps:
            ocr_quality = sum(c.ocr_confidence for c in labeled_comps) / len(labeled_comps)
        else:
            ocr_quality = 0.0
        
        # Component quality: ratio of labeled to total
        component_quality = len(labeled_comps) / len(components)
        
        # Connectivity quality: average connection confidence
        if connections:
            connectivity_quality = sum(c.confidence for c in connections) / len(connections)
        else:
            connectivity_quality = 0.0
        
        # Overall: weighted average
        overall = (
            0.5 * ocr_quality +
            0.3 * component_quality +
            0.2 * connectivity_quality
        )
        
        return {
            "ocr": ocr_quality,
            "components": component_quality,
            "connectivity": connectivity_quality,
            "overall": overall
        }
    
    def save_evidence(
        self,
        evidence: Dict[str, Any],
        output_path: str
    ):
        """
        Save evidence to JSON file.
        
        Args:
            evidence: Evidence dictionary
            output_path: Output file path
        """
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(evidence, f, indent=2)
        
        print(f"Evidence saved to: {output_path}")
    
    def load_evidence(self, input_path: str) -> Dict[str, Any]:
        """
        Load evidence from JSON file.
        
        Args:
            input_path: Input file path
            
        Returns:
            Evidence dictionary
        """
        with open(input_path, 'r', encoding='utf-8') as f:
            evidence = json.load(f)
        
        return evidence


def test_evidence_builder():
    """Test evidence builder."""
    # Create sample components
    from visual_extractor import Component, Connection
    
    components = [
        Component(
            id="C1",
            raw_text="React",
            normalized_text="react",
            bbox=(100, 120, 120, 50),
            visual_region={"type": "rectangle", "bbox": [100, 120, 220, 170]},
            ocr_confidence=0.97,
            component_confidence=0.95,
            center=(160, 145)
        ),
        Component(
            id="C2",
            raw_text="FastAPI",
            normalized_text="fastapi",
            bbox=(300, 120, 130, 50),
            visual_region={"type": "rectangle", "bbox": [300, 120, 430, 170]},
            ocr_confidence=0.94,
            component_confidence=0.92,
            center=(365, 145)
        ),
        Component(
            id="C3",
            raw_text="PostgreSQL",
            normalized_text="postgresql",
            bbox=(500, 220, 150, 50),
            visual_region={"type": "cylinder", "bbox": [500, 220, 650, 270]},
            ocr_confidence=0.96,
            component_confidence=0.94,
            center=(575, 245)
        )
    ]
    
    connections = [
        Connection(
            source_id="C1",
            target_id="C2",
            direction="forward",
            confidence=0.88,
            evidence_type="line_detected"
        ),
        Connection(
            source_id="C2",
            target_id="C3",
            direction="forward",
            confidence=0.85,
            evidence_type="line_detected"
        )
    ]
    
    paper_text = """
    The proposed web application architecture consists of three main components:
    the Frontend user interface, the API Server which handles business logic,
    and the Database for persistent storage.
    """
    
    # Build evidence
    builder = EvidenceBuilder()
    evidence = builder.build_evidence(
        components=components,
        connections=connections,
        page=1,
        image_width=900,
        image_height=650,
        paper_text=paper_text
    )
    
    # Print evidence
    print(json.dumps(evidence, indent=2))
    
    # Save
    builder.save_evidence(evidence, "test_evidence.json")


if __name__ == "__main__":
    test_evidence_builder()
