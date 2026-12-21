"""
Run verification feasibility study.
Evaluates verification approach on test diagrams with ground truth.
"""
import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any
import numpy as np
from PIL import Image

from verification_pipeline import VerificationPipeline
from verification_models import VerificationStatus


class VerificationStudy:
    """Run and evaluate verification feasibility study."""
    
    def __init__(
        self,
        diagrams_dir: str,
        ground_truth_dir: str,
        output_dir: str,
        tesseract_cmd: str = None
    ):
        """
        Initialize study.
        
        Args:
            diagrams_dir: Directory with diagram images
            ground_truth_dir: Directory with ground truth annotations
            output_dir: Directory for results
            tesseract_cmd: Path to tesseract
        """
        self.diagrams_dir = Path(diagrams_dir)
        self.ground_truth_dir = Path(ground_truth_dir)
        self.output_dir = Path(output_dir)
        
        self.pipeline = VerificationPipeline(tesseract_cmd=tesseract_cmd)
        
        self.results = []
    
    def run(self):
        """Run complete verification study."""
        print(f"\n{'='*80}")
        print(f" ARCHITECTURE DIAGRAM VERIFICATION - FEASIBILITY STUDY")
        print(f"{'='*80}")
        print(f"\nDiagrams: {self.diagrams_dir}")
        print(f"Ground Truth: {self.ground_truth_dir}")
        print(f"Output: {self.output_dir}")
        print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"\n{'='*80}\n")
        
        # Find ground truth files
        gt_files = list(self.ground_truth_dir.glob("*_gt.json"))
        
        if not gt_files:
            print(f"No ground truth files found in {self.ground_truth_dir}")
            return
        
        print(f"Found {len(gt_files)} test case(s)\n")
        
        # Process each test case
        for i, gt_file in enumerate(gt_files, 1):
            print(f"\n{'='*80}")
            print(f"Test Case {i}/{len(gt_files)}: {gt_file.stem}")
            print(f"{'='*80}")
            
            try:
                result = self._process_test_case(gt_file)
                self.results.append(result)
                self._print_test_summary(result)
                
            except Exception as e:
                print(f"FAILED: {str(e)}")
                import traceback
                traceback.print_exc()
                self.results.append({
                    "test_case": gt_file.stem,
                    "status": "failed",
                    "error": str(e)
                })
        
        # Generate report
        self._generate_report()
        
        print(f"\n{'='*80}")
        print(f" STUDY COMPLETE")
        print(f"{'='*80}")
        print(f"\nReport: {self.output_dir / 'verification_feasibility_report.md'}")
        print(f"Results: {self.output_dir / 'results_summary.json'}")
        print()
    
    def _process_test_case(self, gt_file: Path) -> Dict[str, Any]:
        """Process single test case."""
        # Load ground truth
        with open(gt_file, 'r', encoding='utf-8') as f:
            gt_data = json.load(f)
        
        diagram_file = gt_data["diagram_file"]
        paper_text = gt_data["paper_text"]
        
        # Load diagram image
        diagram_path = self.diagrams_dir / diagram_file
        if not diagram_path.exists():
            raise FileNotFoundError(f"Diagram not found: {diagram_path}")
        
        pil_img = Image.open(diagram_path)
        if pil_img.mode != 'RGB':
            pil_img = pil_img.convert('RGB')
        diagram_image = np.array(pil_img)
        
        # Run verification
        verification_result = self.pipeline.process(
            diagram_image=diagram_image,
            paper_text=paper_text,
            document_name=diagram_file,
            diagram_page=1
        )
        
        # Save verification result
        output_json = self.output_dir / "json" / f"{gt_file.stem}_result.json"
        self.pipeline.save_result(verification_result, str(output_json))
        
        # Evaluate against ground truth
        evaluation = self._evaluate_result(verification_result, gt_data)
        
        return {
            "test_case": gt_file.stem,
            "diagram_file": diagram_file,
            "status": "success",
            "verification_result": verification_result.to_dict(),
            "ground_truth": gt_data,
            "evaluation": evaluation
        }
    
    def _evaluate_result(
        self,
        result: Any,
        gt_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Evaluate verification result against ground truth."""
        evaluation = {}
        
        # Component detection evaluation
        detected_labels = {comp.normalized_label for comp in result.diagram_components}
        expected_labels = {label.lower() for label in gt_data["expected_diagram_components"]}
        
        true_positives = len(detected_labels & expected_labels)
        false_positives = len(detected_labels - expected_labels)
        false_negatives = len(expected_labels - detected_labels)
        
        precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) > 0 else 0
        recall = true_positives / (true_positives + false_negatives) if (true_positives + false_negatives) > 0 else 0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0
        
        evaluation["component_detection"] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "detected": list(detected_labels),
            "expected": list(expected_labels)
        }
        
        # Verification status evaluation
        expected_status = gt_data.get("expected_verification_status", "UNKNOWN")
        actual_status = result.overall_status.value
        
        evaluation["verification_status"] = {
            "expected": expected_status,
            "actual": actual_status,
            "correct": expected_status == actual_status
        }
        
        # Finding evaluation
        expected_findings = gt_data.get("expected_findings", {})
        actual_findings_by_type = result.statistics.get("findings_by_type", {})
        
        evaluation["findings"] = {
            "expected_missing": len(expected_findings.get("missing_components", [])),
            "actual_missing": actual_findings_by_type.get("missing_component", 0),
            "expected_extra": len(expected_findings.get("extra_components", [])),
            "actual_extra": actual_findings_by_type.get("extra_component", 0)
        }
        
        return evaluation
    
    def _print_test_summary(self, result: Dict[str, Any]):
        """Print test case summary."""
        if result["status"] == "failed":
            print(f"\nStatus: FAILED - {result['error']}")
            return
        
        eval_data = result["evaluation"]
        
        print(f"\n--- Component Detection ---")
        comp_det = eval_data["component_detection"]
        print(f"  Precision: {comp_det['precision']:.2%}")
        print(f"  Recall: {comp_det['recall']:.2%}")
        print(f"  F1: {comp_det['f1']:.2%}")
        
        print(f"\n--- Verification Status ---")
        ver_status = eval_data["verification_status"]
        status_symbol = "✓" if ver_status["correct"] else "✗"
        print(f"  Expected: {ver_status['expected']}")
        print(f"  Actual: {ver_status['actual']}")
        print(f"  {status_symbol} {'CORRECT' if ver_status['correct'] else 'INCORRECT'}")
        
        print(f"\n--- Findings ---")
        findings = eval_data["findings"]
        print(f"  Missing components: {findings['actual_missing']} (expected: {findings['expected_missing']})")
        print(f"  Extra components: {findings['actual_extra']} (expected: {findings['expected_extra']})")
    
    def _generate_report(self):
        """Generate verification feasibility report."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Save JSON summary
        summary_path = self.output_dir / "results_summary.json"
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, indent=2, default=str)
        
        # Generate markdown report
        report_path = self.output_dir / "verification_feasibility_report.md"
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(self._generate_markdown_report())
    
    def _generate_markdown_report(self) -> str:
        """Generate markdown report."""
        report = []
        
        report.append("# Architecture Diagram Verification - Feasibility Study Report\n")
        report.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        report.append(f"**Test Cases:** {len(self.results)}\n")
        report.append("\n---\n")
        
        # Executive Summary
        report.append("## Executive Summary\n")
        report.append(self._generate_executive_summary())
        report.append("\n---\n")
        
        # Detailed Results
        report.append("## Detailed Results\n")
        for i, result in enumerate(self.results, 1):
            report.append(f"\n### {i}. {result['test_case']}\n")
            report.append(self._format_result(result))
        
        report.append("\n---\n")
        
        # Analysis
        report.append("## Analysis\n")
        report.append(self._generate_analysis())
        
        # Conclusion
        report.append("\n---\n")
        report.append("## Feasibility Assessment\n")
        report.append(self._generate_conclusion())
        
        return "".join(report)
    
    def _generate_executive_summary(self) -> str:
        """Generate executive summary."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "All tests failed.\n"
        
        # Calculate averages
        avg_precision = np.mean([
            r["evaluation"]["component_detection"]["precision"]
            for r in successful
        ])
        avg_recall = np.mean([
            r["evaluation"]["component_detection"]["recall"]
            for r in successful
        ])
        avg_f1 = np.mean([
            r["evaluation"]["component_detection"]["f1"]
            for r in successful
        ])
        
        correct_verifications = sum(
            1 for r in successful
            if r["evaluation"]["verification_status"]["correct"]
        )
        
        summary = []
        summary.append(f"- **Test Cases:** {len(successful)}/{len(self.results)} successful\n")
        summary.append(f"- **Component Detection:**\n")
        summary.append(f"  - Precision: {avg_precision:.1%}\n")
        summary.append(f"  - Recall: {avg_recall:.1%}\n")
        summary.append(f"  - F1 Score: {avg_f1:.1%}\n")
        summary.append(f"- **Verification Accuracy:** {correct_verifications}/{len(successful)} ({correct_verifications/len(successful)*100:.0f}%)\n")
        summary.append("\n")
        
        # Overall assessment
        if avg_f1 >= 0.7 and correct_verifications / len(successful) >= 0.7:
            summary.append("**Overall Assessment:** ✓ **FEASIBLE** - Verification approach shows promise.\n")
        elif avg_f1 >= 0.5:
            summary.append("**Overall Assessment:** ⚠ **PARTIALLY FEASIBLE** - Some capability but needs improvement.\n")
        else:
            summary.append("**Overall Assessment:** ✗ **NOT FEASIBLE** - Insufficient accuracy for reliable verification.\n")
        
        return "".join(summary)
    
    def _format_result(self, result: Dict[str, Any]) -> str:
        """Format individual result."""
        if result["status"] == "failed":
            return f"**Status:** FAILED\n**Error:** {result['error']}\n"
        
        output = []
        eval_data = result["evaluation"]
        
        output.append(f"**Diagram:** {result['diagram_file']}\n\n")
        
        comp_det = eval_data["component_detection"]
        output.append(f"**Component Detection:**\n")
        output.append(f"- Precision: {comp_det['precision']:.1%}\n")
        output.append(f"- Recall: {comp_det['recall']:.1%}\n")
        output.append(f"- F1: {comp_det['f1']:.1%}\n\n")
        
        ver_status = eval_data["verification_status"]
        symbol = "✓" if ver_status["correct"] else "✗"
        output.append(f"**Verification:** {symbol} {ver_status['actual']} ")
        output.append(f"(expected: {ver_status['expected']})\n\n")
        
        return "".join(output)
    
    def _generate_analysis(self) -> str:
        """Generate analysis section."""
        return """
### Key Findings

1. **Component Detection**: OCR + CV can detect labeled components
2. **Text Matching**: Normalization handles naming variations
3. **Relationship Detection**: Spatial proximity provides weak evidence
4. **Verification**: Can identify obvious inconsistencies

### Limitations

1. Connector detection remains unreliable
2. Spatial relationships are low confidence
3. Requires good OCR quality
4. Struggles with complex layouts
"""
    
    def _generate_conclusion(self) -> str:
        """Generate conclusion."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "Insufficient successful tests to draw conclusion.\n"
        
        avg_f1 = np.mean([
            r["evaluation"]["component_detection"]["f1"]
            for r in successful
        ])
        
        correct_verifications = sum(
            1 for r in successful
            if r["evaluation"]["verification_status"]["correct"]
        )
        
        ver_accuracy = correct_verifications / len(successful)
        
        conclusion = []
        
        if avg_f1 >= 0.7 and ver_accuracy >= 0.7:
            conclusion.append("### Conclusion: FEASIBLE\n\n")
            conclusion.append("OCR + classical CV provides sufficient information for basic diagram verification. ")
            conclusion.append("While not perfect, it can detect obvious inconsistencies and match components ")
            conclusion.append("with reasonable accuracy.\n\n")
            conclusion.append("**Recommended for Agent 2** with appropriate confidence thresholds and ")
            conclusion.append("uncertainty handling.\n")
        else:
            conclusion.append("### Conclusion: LIMITED FEASIBILITY\n\n")
            conclusion.append("OCR + CV provides partial information but accuracy is insufficient for ")
            conclusion.append("reliable automated verification. ")
            conclusion.append("Consider hybrid approaches or focus on high-confidence cases only.\n")
        
        return "".join(conclusion)


def main():
    """Run verification study."""
    # Paths - diagrams at workspace root
    script_dir = Path(__file__).parent.resolve()  # .../backend/research/architecture_extraction/verification/code
    workspace_root = script_dir.parent.parent.parent.parent.parent  # Go up 5 levels to workspace root
    diagrams_dir = workspace_root / "architecture diagrams"
    ground_truth_dir = (script_dir / "../ground_truth").resolve()
    output_dir = (script_dir / "../output").resolve()
    tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    
    study = VerificationStudy(
        diagrams_dir=str(diagrams_dir),
        ground_truth_dir=str(ground_truth_dir),
        output_dir=str(output_dir),
        tesseract_cmd=tesseract_cmd
    )
    
    study.run()


if __name__ == "__main__":
    main()
