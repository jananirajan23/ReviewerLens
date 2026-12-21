"""
Complete verification pipeline.
Processes diagram + paper text -> verification result.
"""
import json
from pathlib import Path
from typing import Optional
import numpy as np

from diagram_extractor import DiagramExtractor
from paper_analyzer import PaperArchitectureAnalyzer
from verification_engine import VerificationEngine
from verification_models import VerificationResult


class VerificationPipeline:
    """End-to-end verification pipeline."""
    
    def __init__(self, tesseract_cmd: Optional[str] = None):
        """
        Initialize pipeline.
        
        Args:
            tesseract_cmd: Path to tesseract executable
        """
        self.diagram_extractor = DiagramExtractor(tesseract_cmd=tesseract_cmd)
        self.paper_analyzer = PaperArchitectureAnalyzer()
        self.verification_engine = VerificationEngine(match_threshold=0.7)
    
    def process(
        self,
        diagram_image: np.ndarray,
        paper_text: str,
        document_name: str,
        diagram_page: int = 1
    ) -> VerificationResult:
        """
        Process diagram and paper text to produce verification result.
        
        Args:
            diagram_image: Diagram image (RGB numpy array)
            paper_text: Paper text (full or relevant section)
            document_name: Document filename
            diagram_page: Page number of diagram
            
        Returns:
            Verification result
        """
        print(f"\n{'='*70}")
        print(f"Verification Pipeline: {document_name} (Page {diagram_page})")
        print(f"{'='*70}")
        
        # Step 1: Extract from diagram
        print("\nStep 1: Extract from diagram")
        diagram_components, diagram_relationships = self.diagram_extractor.extract(
            diagram_image, diagram_page
        )
        
        # Step 2: Extract claims from paper
        print("\nStep 2: Extract architecture claims from paper")
        paper_claims = self.paper_analyzer.extract_claims(paper_text, diagram_page)
        print(f"  Found {len(paper_claims)} architecture claims")
        
        for i, claim in enumerate(paper_claims[:3], 1):  # Show first 3
            print(f"    Claim {i}: {len(claim.components_mentioned)} components, "
                  f"{len(claim.relationships_mentioned)} relationships")
        
        # Step 3: Verify consistency
        print("\nStep 3: Verify consistency")
        result = self.verification_engine.verify(
            diagram_components=diagram_components,
            diagram_relationships=diagram_relationships,
            paper_claims=paper_claims,
            document_name=document_name,
            diagram_page=diagram_page
        )
        
        print(f"  Status: {result.overall_status.value}")
        print(f"  Confidence: {result.overall_confidence:.2f}")
        print(f"  Findings: {len(result.findings)}")
        
        return result
    
    def save_result(self, result: VerificationResult, output_path: str):
        """
        Save verification result to JSON.
        
        Args:
            result: Verification result
            output_path: Output file path
        """
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result.to_dict(), f, indent=2, ensure_ascii=False)
        
        print(f"\n  Saved result to: {output_path}")
    
    def print_summary(self, result: VerificationResult):
        """Print human-readable summary."""
        print(f"\n{'='*70}")
        print(f"VERIFICATION SUMMARY")
        print(f"{'='*70}")
        
        print(f"\nDocument: {result.document_name}")
        print(f"Diagram Page: {result.diagram_page}")
        
        print(f"\n--- Extraction ---")
        print(f"Diagram Components: {len(result.diagram_components)}")
        for comp in result.diagram_components:
            print(f"  - {comp.label} (OCR: {comp.ocr_confidence:.2f})")
        
        print(f"\nDiagram Relationships: {len(result.diagram_relationships)}")
        for rel in result.diagram_relationships:
            print(f"  - {rel.source} -> {rel.target} ({rel.evidence_type})")
        
        print(f"\nPaper Claims: {len(result.paper_claims)}")
        for claim in result.paper_claims:
            print(f"  - {len(claim.components_mentioned)} components: "
                  f"{', '.join(claim.components_mentioned[:3])}")
        
        print(f"\n--- Verification ---")
        print(f"Matched Components: {len(result.matched_components)}")
        for match in result.matched_components:
            print(f"  ✓ '{match.diagram_name}' <-> '{match.paper_name}' "
                  f"(conf: {match.match_confidence:.2f}, method: {match.match_method})")
        
        print(f"\nFindings: {len(result.findings)}")
        for finding in result.findings:
            symbol = {
                "critical": "⚠⚠",
                "moderate": "⚠",
                "minor": "ℹ",
                "informational": "ℹ"
            }.get(finding.severity.value, "")
            
            print(f"  {symbol} [{finding.finding_type}] {finding.description}")
            print(f"      Confidence: {finding.confidence.value}")
        
        print(f"\n--- Overall Assessment ---")
        print(f"Status: {result.overall_status.value}")
        print(f"Confidence: {result.overall_confidence:.2f}")
        
        print(f"\n{'='*70}\n")


def test_pipeline():
    """Test verification pipeline."""
    import sys
    from PIL import Image
    
    if len(sys.argv) < 3:
        print("Usage: python verification_pipeline.py <diagram_image> <paper_text_file>")
        sys.exit(1)
    
    diagram_path = sys.argv[1]
    paper_path = sys.argv[2]
    
    # Load diagram
    pil_img = Image.open(diagram_path)
    if pil_img.mode != 'RGB':
        pil_img = pil_img.convert('RGB')
    diagram_image = np.array(pil_img)
    
    # Load paper text
    with open(paper_path, 'r', encoding='utf-8') as f:
        paper_text = f.read()
    
    # Create pipeline
    pipeline = VerificationPipeline(
        tesseract_cmd=r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    )
    
    # Process
    result = pipeline.process(
        diagram_image=diagram_image,
        paper_text=paper_text,
        document_name=Path(diagram_path).name,
        diagram_page=1
    )
    
    # Print summary
    pipeline.print_summary(result)
    
    # Save result
    output_path = "test_verification_result.json"
    pipeline.save_result(result, output_path)


if __name__ == "__main__":
    test_pipeline()
