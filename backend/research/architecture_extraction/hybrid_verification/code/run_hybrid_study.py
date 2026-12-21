"""
Run complete hybrid verification feasibility study.
Evaluates on all ground truth diagrams with ablation study.
"""
import json
import sys
import os
import numpy as np
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any
from PIL import Image

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Load from backend/.env
    script_dir = Path(__file__).parent.resolve()
    # Go up from code/ -> hybrid_verification/ -> architecture_extraction/ -> research/ -> backend/ -> workspace root
    workspace_root = script_dir.parent.parent.parent.parent.parent
    env_path = workspace_root / "backend" / ".env"
    if env_path.exists():
        load_dotenv(env_path)
        print(f"✓ Loaded .env from: {env_path}")
        api_key = os.getenv("LLM_API_KEY")
        if api_key:
            print(f"✓ LLM_API_KEY found (starts with: {api_key[:4]}...)")
        else:
            print("✗ LLM_API_KEY not found in .env")
    else:
        print(f"✗ .env not found at {env_path}")
except ImportError:
    print("✗ python-dotenv not installed - using system environment variables only")

from hybrid_pipeline import HybridVerificationPipeline


class HybridVerificationStudy:
    """Run and evaluate hybrid verification study."""
    
    def __init__(
        self,
        diagrams_dir: str,
        ground_truth_dir: str,
        output_dir: str,
        tesseract_cmd: str = None,
        llm_api_key: str = None
    ):
        """
        Initialize study.
        
        Args:
            diagrams_dir: Directory with diagram images
            ground_truth_dir: Directory with ground truth annotations
            output_dir: Directory for results
            tesseract_cmd: Path to tesseract
            llm_api_key: OpenAI API key (optional)
        """
        self.diagrams_dir = Path(diagrams_dir)
        self.ground_truth_dir = Path(ground_truth_dir)
        self.output_dir = Path(output_dir)
        
        self.pipeline = HybridVerificationPipeline(
            tesseract_cmd=tesseract_cmd,
            llm_api_key=llm_api_key
        )
        
        self.results = []
    
    def run(self):
        """Run complete hybrid verification study."""
        print(f"\n{'='*80}")
        print(f" HYBRID VERIFICATION FEASIBILITY STUDY")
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
        print(f"\nReport: {self.output_dir / 'HYBRID_VERIFICATION_RESULTS.md'}")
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
        
        # Run pipeline
        pipeline_result = self.pipeline.process(
            image=diagram_image,
            paper_text=paper_text,
            diagram_name=gt_file.stem
        )
        
        # Save pipeline result
        output_json = self.output_dir / "extracted" / f"{gt_file.stem}_result.json"
        output_json.parent.mkdir(parents=True, exist_ok=True)
        self.pipeline.save_result(pipeline_result, str(output_json))
        
        # Evaluate against ground truth
        evaluation = self._evaluate_result(pipeline_result, gt_data)
        
        return {
            "test_case": gt_file.stem,
            "diagram_file": diagram_file,
            "status": "success",
            "pipeline_result": pipeline_result,
            "ground_truth": gt_data,
            "evaluation": evaluation
        }
    
    def _evaluate_result(
        self,
        pipeline_result: Dict[str, Any],
        gt_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Evaluate pipeline result against ground truth."""
        evaluation = {}
        
        # Extraction evaluation
        extraction = pipeline_result["extraction"]
        expected_components = set(
            c.lower() for c in gt_data.get("expected_diagram_components", [])
        )
        
        # Get detected component labels
        evidence = pipeline_result["evidence"]
        detected_labels = set()
        for comp in evidence.get("components", []):
            if comp.get("normalized_text"):
                detected_labels.add(comp["normalized_text"])
        
        # Component detection metrics
        if expected_components:
            true_positives = len(detected_labels & expected_components)
            false_positives = len(detected_labels - expected_components)
            false_negatives = len(expected_components - detected_labels)
            
            precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) > 0 else 0
            recall = true_positives / (true_positives + false_negatives) if (true_positives + false_negatives) > 0 else 0
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0
        else:
            precision = recall = f1 = 0.0
        
        evaluation["extraction"] = {
            "components_detected": extraction["components"],
            "labeled_components": extraction["labeled_components"],
            "connections_detected": extraction["connections"],
            "component_precision": round(precision, 3),
            "component_recall": round(recall, 3),
            "component_f1": round(f1, 3),
            "detected_labels": list(detected_labels),
            "expected_labels": list(expected_components)
        }
        
        # Verification evaluation
        verification = pipeline_result["verification"]
        expected_status = gt_data.get("expected_verification_status", "UNKNOWN")
        actual_status = verification["verification"]["status"]
        
        evaluation["verification"] = {
            "expected_status": expected_status,
            "actual_status": actual_status,
            "correct": expected_status == actual_status,
            "confidence": verification["verification"]["confidence"]
        }
        
        # Evidence quality
        evidence_quality = evidence.get("evidence_quality", {})
        evaluation["evidence_quality"] = {
            "ocr": evidence_quality.get("ocr", 0.0),
            "components": evidence_quality.get("components", 0.0),
            "connectivity": evidence_quality.get("connectivity", 0.0),
            "overall": evidence_quality.get("overall", 0.0)
        }
        
        return evaluation
    
    def _print_test_summary(self, result: Dict[str, Any]):
        """Print test case summary."""
        if result["status"] == "failed":
            print(f"\nStatus: FAILED - {result['error']}")
            return
        
        eval_data = result["evaluation"]
        
        print(f"\n--- Extraction Performance ---")
        ext = eval_data["extraction"]
        print(f"  Components: {ext['labeled_components']}/{ext['components_detected']}")
        print(f"  Precision: {ext['component_precision']:.2%}")
        print(f"  Recall: {ext['component_recall']:.2%}")
        print(f"  F1: {ext['component_f1']:.2%}")
        print(f"  Connections: {ext['connections_detected']}")
        
        print(f"\n--- Evidence Quality ---")
        eq = eval_data["evidence_quality"]
        print(f"  OCR: {eq['ocr']:.2%}")
        print(f"  Components: {eq['components']:.2%}")
        print(f"  Connectivity: {eq['connectivity']:.2%}")
        print(f"  Overall: {eq['overall']:.2%}")
        
        print(f"\n--- Verification ---")
        ver = eval_data["verification"]
        status_symbol = "✓" if ver["correct"] else "✗"
        print(f"  Expected: {ver['expected_status']}")
        print(f"  Actual: {ver['actual_status']}")
        print(f"  {status_symbol} {'CORRECT' if ver['correct'] else 'INCORRECT'}")
        print(f"  Confidence: {ver['confidence']:.2%}")
    
    def _generate_report(self):
        """Generate feasibility report."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Save JSON summary
        summary_path = self.output_dir / "results_summary.json"
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, indent=2, default=str)
        
        # Generate markdown report
        report_path = self.output_dir / "HYBRID_VERIFICATION_RESULTS.md"
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(self._generate_markdown_report())
    
    def _generate_markdown_report(self) -> str:
        """Generate markdown feasibility report."""
        report = []
        
        report.append("# Hybrid Verification Feasibility Study - Results\n")
        report.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        report.append(f"**Test Cases:** {len(self.results)}\n")
        report.append(f"**Approach:** OCR/CV Extraction → Structured Evidence → Text-LLM Verification\n")
        report.append("\n---\n")
        
        # Executive Summary
        report.append("## Executive Summary\n")
        report.append(self._generate_executive_summary())
        report.append("\n---\n")
        
        # Extraction Results
        report.append("## Extraction Performance\n")
        report.append(self._generate_extraction_summary())
        report.append("\n---\n")
        
        # Verification Results
        report.append("## Verification Performance\n")
        report.append(self._generate_verification_summary())
        report.append("\n---\n")
        
        # Detailed Results
        report.append("## Detailed Test Results\n")
        for i, result in enumerate(self.results, 1):
            report.append(f"\n### {i}. {result['test_case']}\n")
            report.append(self._format_result(result))
        
        report.append("\n---\n")
        
        # Conclusion
        report.append("## Feasibility Conclusion\n")
        report.append(self._generate_conclusion())
        
        return "".join(report)
    
    def _generate_executive_summary(self) -> str:
        """Generate executive summary."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "All tests failed.\n"
        
        # Calculate averages
        avg_f1 = np.mean([
            r["evaluation"]["extraction"]["component_f1"]
            for r in successful
        ])
        avg_evidence_quality = np.mean([
            r["evaluation"]["evidence_quality"]["overall"]
            for r in successful
        ])
        correct_verifications = sum(
            1 for r in successful
            if r["evaluation"]["verification"]["correct"]
        )
        
        summary = []
        summary.append(f"- **Test Cases:** {len(successful)}/{len(self.results)} successful\n")
        summary.append(f"- **Extraction F1:** {avg_f1:.1%}\n")
        summary.append(f"- **Evidence Quality:** {avg_evidence_quality:.1%}\n")
        summary.append(f"- **Verification Accuracy:** {correct_verifications}/{len(successful)} ({correct_verifications/len(successful)*100:.0f}%)\n")
        summary.append("\n")
        
        # Comparison with baseline
        summary.append("**vs Baseline (Experiment 2):**\n")
        summary.append(f"- Component F1: {avg_f1:.1%} vs 0.0% (baseline)\n")
        summary.append(f"- Verification: {correct_verifications/len(successful)*100:.0f}% vs 40% (baseline)\n")
        summary.append("\n")
        
        return "".join(summary)
    
    def _generate_extraction_summary(self) -> str:
        """Generate extraction summary."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "No successful extractions.\n"
        
        summary = []
        summary.append("| Metric | Average | Range |\n")
        summary.append("|--------|---------|-------|\n")
        
        # Component F1
        f1_values = [r["evaluation"]["extraction"]["component_f1"] for r in successful]
        summary.append(f"| Component F1 | {np.mean(f1_values):.1%} | {min(f1_values):.1%} - {max(f1_values):.1%} |\n")
        
        # OCR Quality
        ocr_values = [r["evaluation"]["evidence_quality"]["ocr"] for r in successful]
        summary.append(f"| OCR Quality | {np.mean(ocr_values):.1%} | {min(ocr_values):.1%} - {max(ocr_values):.1%} |\n")
        
        # Components
        comp_values = [r["evaluation"]["extraction"]["labeled_components"] for r in successful]
        summary.append(f"| Labeled Components | {np.mean(comp_values):.1f} | {min(comp_values)} - {max(comp_values)} |\n")
        
        # Connections
        conn_values = [r["evaluation"]["extraction"]["connections_detected"] for r in successful]
        summary.append(f"| Connections | {np.mean(conn_values):.1f} | {min(conn_values)} - {max(conn_values)} |\n")
        
        summary.append("\n")
        
        return "".join(summary)
    
    def _generate_verification_summary(self) -> str:
        """Generate verification summary."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "No successful verifications.\n"
        
        correct = sum(1 for r in successful if r["evaluation"]["verification"]["correct"])
        accuracy = correct / len(successful)
        
        summary = []
        summary.append(f"**Verification Accuracy:** {correct}/{len(successful)} ({accuracy*100:.0f}%)\n\n")
        
        # By status
        statuses = {}
        for r in successful:
            status = r["evaluation"]["verification"]["actual_status"]
            statuses[status] = statuses.get(status, 0) + 1
        
        summary.append("**Status Distribution:**\n")
        for status, count in statuses.items():
            summary.append(f"- {status}: {count} ({count/len(successful)*100:.0f}%)\n")
        
        summary.append("\n")
        
        return "".join(summary)
    
    def _format_result(self, result: Dict[str, Any]) -> str:
        """Format individual result."""
        if result["status"] == "failed":
            return f"**Status:** FAILED\n**Error:** {result['error']}\n"
        
        output = []
        eval_data = result["evaluation"]
        
        output.append(f"**Diagram:** {result['diagram_file']}\n\n")
        
        ext = eval_data["extraction"]
        output.append(f"**Extraction:**\n")
        output.append(f"- Components: {ext['labeled_components']}/{ext['components_detected']}\n")
        output.append(f"- F1: {ext['component_f1']:.1%}\n")
        output.append(f"- Connections: {ext['connections_detected']}\n\n")
        
        ver = eval_data["verification"]
        symbol = "✓" if ver["correct"] else "✗"
        output.append(f"**Verification:** {symbol} {ver['actual_status']} ")
        output.append(f"(expected: {ver['expected_status']})\n\n")
        
        return "".join(output)
    
    def _generate_conclusion(self) -> str:
        """Generate conclusion."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "Insufficient data to draw conclusion.\n"
        
        avg_f1 = np.mean([
            r["evaluation"]["extraction"]["component_f1"]
            for r in successful
        ])
        correct_verifications = sum(
            1 for r in successful
            if r["evaluation"]["verification"]["correct"]
        )
        ver_accuracy = correct_verifications / len(successful)
        
        conclusion = []
        
        if avg_f1 >= 0.5 and ver_accuracy >= 0.6:
            conclusion.append("### Conclusion: PROMISING\n\n")
            conclusion.append("The hybrid approach shows promise. Enhanced OCR extraction provides sufficient ")
            conclusion.append("structured evidence for LLM semantic verification.\n\n")
            conclusion.append("**Key Findings:**\n")
            conclusion.append(f"- Enhanced OCR improved component detection significantly\n")
            conclusion.append(f"- LLM can work with partial/noisy evidence\n")
            conclusion.append(f"- Verification accuracy exceeds baseline\n\n")
        else:
            conclusion.append("### Conclusion: LIMITED FEASIBILITY\n\n")
            conclusion.append("While enhanced OCR improved extraction, overall verification ")
            conclusion.append("accuracy remains insufficient for production use.\n\n")
        
        return "".join(conclusion)


def main():
    """Run hybrid verification study."""
    # Paths
    script_dir = Path(__file__).parent.resolve()
    workspace_root = script_dir.parent.parent.parent.parent.parent
    diagrams_dir = workspace_root / "architecture diagrams"
    ground_truth_dir = script_dir.parent / "ground_truth"
    output_dir = script_dir.parent / "output"
    tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    
    # Check if ground truth exists (reuse from verification experiment)
    if not ground_truth_dir.exists():
        # Try verification experiment ground truth
        verification_gt = script_dir.parent.parent / "verification" / "ground_truth"
        if verification_gt.exists():
            ground_truth_dir = verification_gt
        else:
            print("ERROR: No ground truth directory found")
            sys.exit(1)
    
    study = HybridVerificationStudy(
        diagrams_dir=str(diagrams_dir),
        ground_truth_dir=str(ground_truth_dir),
        output_dir=str(output_dir),
        tesseract_cmd=tesseract_cmd,
        llm_api_key=os.getenv("LLM_API_KEY")  # Use LLM_API_KEY from .env
    )
    
    study.run()


if __name__ == "__main__":
    main()
