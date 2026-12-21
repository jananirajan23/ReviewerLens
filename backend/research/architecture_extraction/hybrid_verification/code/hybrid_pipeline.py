"""
Complete hybrid verification pipeline.
OCR/CV extraction → Structured evidence → LLM verification.
"""
import json
import numpy as np
from pathlib import Path
from typing import Dict, Any, Optional

from visual_extractor import VisualExtractor
from evidence_builder import EvidenceBuilder
from llm_verifier import LLMVerifier


class HybridVerificationPipeline:
    """End-to-end hybrid verification pipeline."""
    
    def __init__(
        self,
        tesseract_cmd: str = None,
        llm_api_key: Optional[str] = None,
        llm_model: str = "gpt-4"
    ):
        """
        Initialize pipeline.
        
        Args:
            tesseract_cmd: Path to tesseract
            llm_api_key: OpenAI API key (or None for mock)
            llm_model: LLM model name
        """
        self.visual_extractor = VisualExtractor(tesseract_cmd=tesseract_cmd)
        self.evidence_builder = EvidenceBuilder()
        self.llm_verifier = LLMVerifier(api_key=llm_api_key, model=llm_model)
    
    def process(
        self,
        image: np.ndarray,
        paper_text: str,
        page: int = 1,
        diagram_name: str = "diagram"
    ) -> Dict[str, Any]:
        """
        Process diagram through complete pipeline.
        
        Args:
            image: Diagram image (RGB)
            paper_text: Paper architecture description
            page: Page number
            diagram_name: Diagram identifier
            
        Returns:
            Complete result dictionary
        """
        print(f"\n{'='*70}")
        print(f"HYBRID VERIFICATION PIPELINE: {diagram_name}")
        print(f"{'='*70}\n")
        
        # Stage 1: Visual extraction
        print("STAGE 1: Visual Extraction")
        print("-" * 70)
        components, connections = self.visual_extractor.extract(image, page)
        
        # Stage 2: Build structured evidence
        print("\nSTAGE 2: Build Structured Evidence")
        print("-" * 70)
        evidence = self.evidence_builder.build_evidence(
            components=components,
            connections=connections,
            page=page,
            image_width=image.shape[1],
            image_height=image.shape[0],
            paper_text=paper_text
        )
        print(f"Evidence quality: {evidence['evidence_quality']['overall']:.2f}")
        print(f"  - OCR: {evidence['evidence_quality']['ocr']:.2f}")
        print(f"  - Components: {evidence['evidence_quality']['components']:.2f}")
        print(f"  - Connectivity: {evidence['evidence_quality']['connectivity']:.2f}")
        
        # Stage 3: LLM verification
        print("\nSTAGE 3: LLM Semantic Verification")
        print("-" * 70)
        verification = self.llm_verifier.verify(evidence, paper_text)
        print(f"Verification status: {verification['verification']['status']}")
        print(f"Confidence: {verification['verification']['confidence']:.2f}")
        
        # Combine results
        result = {
            "diagram_name": diagram_name,
            "extraction": {
                "components": len(components),
                "labeled_components": len([c for c in components if c.raw_text]),
                "connections": len(connections)
            },
            "evidence": evidence,
            "verification": verification
        }
        
        print(f"\n{'='*70}")
        print("PIPELINE COMPLETE")
        print(f"{'='*70}\n")
        
        return result
    
    def save_result(
        self,
        result: Dict[str, Any],
        output_path: str
    ):
        """
        Save pipeline result to JSON.
        
        Args:
            result: Pipeline result
            output_path: Output file path
        """
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2)
        
        print(f"Result saved to: {output_path}")
    
    def process_with_ablation(
        self,
        image: np.ndarray,
        paper_text: str,
        page: int = 1,
        diagram_name: str = "diagram"
    ) -> Dict[str, Dict[str, Any]]:
        """
        Process with ablation study (different evidence configurations).
        
        Args:
            image: Diagram image
            paper_text: Paper text
            page: Page number
            diagram_name: Diagram name
            
        Returns:
            Dictionary of results for each configuration
        """
        print(f"\n{'='*70}")
        print(f"ABLATION STUDY: {diagram_name}")
        print(f"{'='*70}\n")
        
        # Extract visual evidence once
        components, connections = self.visual_extractor.extract(image, page)
        
        # Build full evidence
        full_evidence = self.evidence_builder.build_evidence(
            components=components,
            connections=connections,
            page=page,
            image_width=image.shape[1],
            image_height=image.shape[0],
            paper_text=paper_text
        )
        
        results = {}
        
        # Configuration A: Paper text only
        print("\n[A] Paper Text Only")
        print("-" * 50)
        evidence_a = {
            "paper_architecture_description": paper_text,
            "components": [],
            "connections": [],
            "evidence_quality": {"ocr": 0.0, "components": 0.0, "connectivity": 0.0, "overall": 0.0}
        }
        results["A_paper_only"] = self.llm_verifier.verify(evidence_a, paper_text)
        print(f"Status: {results['A_paper_only']['verification']['status']}")
        
        # Configuration B: Paper + components (labels only)
        print("\n[B] Paper + Component Labels")
        print("-" * 50)
        evidence_b = {
            "paper_architecture_description": paper_text,
            "components": [
                {"id": c["id"], "raw_text": c["raw_text"], "normalized_text": c["normalized_text"]}
                for c in full_evidence["components"]
            ],
            "connections": [],
            "evidence_quality": {
                "ocr": full_evidence["evidence_quality"]["ocr"],
                "components": full_evidence["evidence_quality"]["components"],
                "connectivity": 0.0,
                "overall": full_evidence["evidence_quality"]["ocr"] * 0.5
            }
        }
        results["B_labels"] = self.llm_verifier.verify(evidence_b, paper_text)
        print(f"Status: {results['B_labels']['verification']['status']}")
        
        # Configuration C: Paper + components + positions
        print("\n[C] Paper + Labels + Positions")
        print("-" * 50)
        evidence_c = {
            "paper_architecture_description": paper_text,
            "components": [
                {
                    "id": c["id"],
                    "raw_text": c["raw_text"],
                    "normalized_text": c["normalized_text"],
                    "bbox": c["bbox"],
                    "center": c["center"]
                }
                for c in full_evidence["components"]
            ],
            "connections": [],
            "evidence_quality": {
                "ocr": full_evidence["evidence_quality"]["ocr"],
                "components": full_evidence["evidence_quality"]["components"],
                "connectivity": 0.0,
                "overall": full_evidence["evidence_quality"]["ocr"] * 0.6
            }
        }
        results["C_positions"] = self.llm_verifier.verify(evidence_c, paper_text)
        print(f"Status: {results['C_positions']['verification']['status']}")
        
        # Configuration D: Paper + components + connections
        print("\n[D] Paper + Labels + Connections")
        print("-" * 50)
        evidence_d = {
            "paper_architecture_description": paper_text,
            "components": [
                {"id": c["id"], "raw_text": c["raw_text"], "normalized_text": c["normalized_text"]}
                for c in full_evidence["components"]
            ],
            "connections": full_evidence["connections"],
            "evidence_quality": {
                "ocr": full_evidence["evidence_quality"]["ocr"],
                "components": full_evidence["evidence_quality"]["components"],
                "connectivity": full_evidence["evidence_quality"]["connectivity"],
                "overall": full_evidence["evidence_quality"]["overall"] * 0.9
            }
        }
        results["D_connections"] = self.llm_verifier.verify(evidence_d, paper_text)
        print(f"Status: {results['D_connections']['verification']['status']}")
        
        # Configuration E: Full evidence
        print("\n[E] Full Structured Evidence")
        print("-" * 50)
        results["E_full"] = self.llm_verifier.verify(full_evidence, paper_text)
        print(f"Status: {results['E_full']['verification']['status']}")
        
        print(f"\n{'='*70}")
        print("ABLATION STUDY COMPLETE")
        print(f"{'='*70}\n")
        
        return results


def test_pipeline():
    """Test complete pipeline."""
    import sys
    from PIL import Image
    
    if len(sys.argv) < 2:
        print("Usage: python hybrid_pipeline.py <image_path>")
        sys.exit(1)
    
    image_path = sys.argv[1]
    
    # Load image
    pil_img = Image.open(image_path)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')
    img_array = np.array(pil_img)
    
    # Sample paper text
    paper_text = """
    The proposed web application architecture consists of three main components:
    the Frontend user interface implemented with React, the API Server built with FastAPI
    which handles business logic, and the PostgreSQL Database for persistent storage.
    User requests flow from the Frontend to the API Server, which then queries the
    Database for data retrieval and storage operations.
    """
    
    # Run pipeline
    pipeline = HybridVerificationPipeline(
        tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )
    
    result = pipeline.process(
        image=img_array,
        paper_text=paper_text,
        diagram_name="01_simple_3component"
    )
    
    # Save result
    pipeline.save_result(result, "hybrid_result.json")
    
    # Print summary
    print("\n=== VERIFICATION SUMMARY ===")
    print(f"Status: {result['verification']['verification']['status']}")
    print(f"Confidence: {result['verification']['verification']['confidence']:.2f}")
    print(f"\nComponents matched: {len(result['verification']['component_analysis']['matched'])}")
    print(f"Potentially missing: {len(result['verification']['component_analysis']['potentially_missing'])}")
    print(f"Potentially extra: {len(result['verification']['component_analysis']['potentially_extra'])}")


if __name__ == "__main__":
    test_pipeline()
