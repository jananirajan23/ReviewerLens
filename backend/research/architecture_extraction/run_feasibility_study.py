"""
Run complete feasibility study on all test diagrams.
Phase 10: Testing and evaluation.
"""
import os
import json
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

from extraction_pipeline import ExtractionPipeline
from models import ArchitectureGraph


class FeasibilityStudy:
    """Run feasibility study on architecture diagram extraction."""
    
    def __init__(
        self,
        test_diagrams_dir: str,
        output_dir: str,
        verbose: bool = True,
        tesseract_cmd: str = None
    ):
        """
        Initialize feasibility study.
        
        Args:
            test_diagrams_dir: Directory containing test diagrams
            output_dir: Directory for outputs
            verbose: Print progress
            tesseract_cmd: Path to tesseract executable (optional)
        """
        self.test_diagrams_dir = Path(test_diagrams_dir)
        self.output_dir = Path(output_dir)
        self.verbose = verbose
        
        # Create pipeline
        self.pipeline = ExtractionPipeline(
            tesseract_cmd=tesseract_cmd,
            verbose=verbose
        )
        
        # Results storage
        self.results = []
    
    def run_study(self):
        """Run feasibility study on all test diagrams."""
        if self.verbose:
            print("\n" + "="*80)
            print(" ARCHITECTURE DIAGRAM EXTRACTION - FEASIBILITY STUDY")
            print("="*80)
            print(f"\nTest Diagrams Directory: {self.test_diagrams_dir}")
            print(f"Output Directory: {self.output_dir}")
            print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print("\n" + "="*80 + "\n")
        
        # Find all test diagrams
        test_files = self._find_test_diagrams()
        
        if not test_files:
            print(f"⚠ No test diagrams found in {self.test_diagrams_dir}")
            return
        
        print(f"Found {len(test_files)} test diagram(s)\n")
        
        # Process each test diagram
        for i, test_file in enumerate(test_files, 1):
            print(f"\n{'='*80}")
            print(f"Test {i}/{len(test_files)}: {test_file.name}")
            print(f"{'='*80}")
            
            try:
                # Process diagram
                graphs, _ = self.pipeline.process_file(
                    str(test_file),
                    str(self.output_dir)
                )
                
                # Evaluate results
                evaluation = self._evaluate_extraction(test_file.stem, graphs)
                self.results.append(evaluation)
                
                # Print summary
                self._print_evaluation_summary(evaluation)
                
            except Exception as e:
                print(f"✗ FAILED: {str(e)}")
                self.results.append({
                    "diagram_name": test_file.stem,
                    "status": "failed",
                    "error": str(e)
                })
        
        # Generate final report
        self._generate_report()
        
        if self.verbose:
            print("\n" + "="*80)
            print(" FEASIBILITY STUDY COMPLETE")
            print("="*80)
            print(f"\nReport saved to: {self.output_dir / 'feasibility_report.md'}")
            print(f"Detailed results: {self.output_dir / 'results_summary.json'}")
            print("\n")
    
    def _find_test_diagrams(self) -> List[Path]:
        """Find all test diagram files."""
        extensions = ['.png', '.jpg', '.jpeg', '.pdf']
        test_files = []
        
        for ext in extensions:
            test_files.extend(self.test_diagrams_dir.glob(f"*{ext}"))
        
        # Sort for consistent ordering
        test_files.sort(key=lambda x: x.name)
        
        return test_files
    
    def _evaluate_extraction(
        self,
        diagram_name: str,
        graphs: List[ArchitectureGraph]
    ) -> Dict[str, Any]:
        """
        Evaluate extraction quality for a diagram.
        
        Returns:
            Dictionary with evaluation metrics
        """
        # Aggregate statistics across all pages
        total_components = sum(len(g.components) for g in graphs)
        total_containers = sum(len(g.containers) for g in graphs)
        total_connectors = sum(len(g.connectors) for g in graphs)
        total_connections = sum(len(g.connections) for g in graphs)
        total_unassoc_ocr = sum(len(g.unassociated_ocr) for g in graphs)
        total_unassoc_shapes = sum(len(g.unassociated_shapes) for g in graphs)
        
        # Calculate quality metrics
        total_detected = total_components + total_containers
        association_rate = 0.0
        if total_detected + total_unassoc_ocr + total_unassoc_shapes > 0:
            association_rate = total_detected / (
                total_detected + total_unassoc_ocr + total_unassoc_shapes
            )
        
        # Connection quality
        connection_ratio = 0.0
        if total_components > 0:
            connection_ratio = total_connections / total_components
        
        # Assess overall quality
        quality_score = self._calculate_quality_score(
            total_components, total_connections,
            total_unassoc_ocr, total_unassoc_shapes,
            association_rate
        )
        
        # Identify issues
        issues = []
        if total_components == 0:
            issues.append("No components detected")
        if total_connections == 0 and total_connectors > 0:
            issues.append("Connectors detected but no connections established")
        if total_unassoc_ocr > total_components:
            issues.append("More unassociated OCR than components")
        if association_rate < 0.5:
            issues.append("Low association rate (<50%)")
        
        return {
            "diagram_name": diagram_name,
            "status": "success",
            "pages": len(graphs),
            "statistics": {
                "components": total_components,
                "containers": total_containers,
                "connectors": total_connectors,
                "connections": total_connections,
                "unassociated_ocr": total_unassoc_ocr,
                "unassociated_shapes": total_unassoc_shapes
            },
            "metrics": {
                "association_rate": round(association_rate, 3),
                "connection_ratio": round(connection_ratio, 3),
                "quality_score": round(quality_score, 3)
            },
            "issues": issues,
            "assessment": self._assess_quality(quality_score)
        }
    
    def _calculate_quality_score(
        self,
        components: int,
        connections: int,
        unassoc_ocr: int,
        unassoc_shapes: int,
        association_rate: float
    ) -> float:
        """
        Calculate overall quality score (0-1).
        
        Factors:
        - Detected components (positive)
        - Detected connections (positive)
        - Association rate (positive)
        - Unassociated items (negative)
        """
        # Base score from detection
        detection_score = min(1.0, (components + connections) / 20.0)
        
        # Association quality
        association_score = association_rate
        
        # Penalty for unassociated items
        unassoc_penalty = min(0.5, (unassoc_ocr + unassoc_shapes) / 40.0)
        
        # Weighted combination
        score = (
            0.4 * detection_score +
            0.4 * association_score -
            0.2 * unassoc_penalty
        )
        
        return max(0.0, min(1.0, score))
    
    def _assess_quality(self, score: float) -> str:
        """Convert quality score to assessment."""
        if score >= 0.7:
            return "GOOD"
        elif score >= 0.5:
            return "FAIR"
        elif score >= 0.3:
            return "POOR"
        else:
            return "VERY POOR"
    
    def _print_evaluation_summary(self, evaluation: Dict[str, Any]):
        """Print evaluation summary."""
        if evaluation["status"] == "failed":
            print(f"\n✗ Status: FAILED")
            print(f"  Error: {evaluation['error']}")
            return
        
        stats = evaluation["statistics"]
        metrics = evaluation["metrics"]
        
        print(f"\n✓ Status: SUCCESS")
        print(f"\nStatistics:")
        print(f"  Components: {stats['components']}")
        print(f"  Containers: {stats['containers']}")
        print(f"  Connectors: {stats['connectors']}")
        print(f"  Connections: {stats['connections']}")
        print(f"  Unassociated OCR: {stats['unassociated_ocr']}")
        print(f"  Unassociated Shapes: {stats['unassociated_shapes']}")
        
        print(f"\nMetrics:")
        print(f"  Association Rate: {metrics['association_rate']:.1%}")
        print(f"  Connection Ratio: {metrics['connection_ratio']:.2f}")
        print(f"  Quality Score: {metrics['quality_score']:.2f}")
        
        print(f"\nAssessment: {evaluation['assessment']}")
        
        if evaluation["issues"]:
            print(f"\nIssues:")
            for issue in evaluation["issues"]:
                print(f"  ⚠ {issue}")
    
    def _generate_report(self):
        """Generate comprehensive feasibility report."""
        # Ensure output directory exists
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        report_path = self.output_dir / "feasibility_report.md"
        summary_path = self.output_dir / "results_summary.json"
        
        # Save JSON summary
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, indent=2)
        
        # Generate markdown report
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(self._generate_markdown_report())
        
        print(f"\n✓ Report saved to: {report_path}")
    
    def _generate_markdown_report(self) -> str:
        """Generate markdown feasibility report."""
        report = []
        
        # Header
        report.append("# Architecture Diagram Extraction - Feasibility Study Report\n")
        report.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        report.append(f"**Test Diagrams:** {len(self.results)}\n")
        report.append("\n---\n")
        
        # Executive Summary
        report.append("## Executive Summary\n")
        report.append(self._generate_executive_summary())
        report.append("\n---\n")
        
        # Detailed Results
        report.append("## Detailed Results\n")
        for i, result in enumerate(self.results, 1):
            report.append(f"\n### {i}. {result['diagram_name']}\n")
            report.append(self._format_result(result))
        
        report.append("\n---\n")
        
        # Analysis
        report.append("## Analysis\n")
        report.append(self._generate_analysis())
        
        # Recommendations
        report.append("\n---\n")
        report.append("## Recommendations\n")
        report.append(self._generate_recommendations())
        
        # Conclusion
        report.append("\n---\n")
        report.append("## Conclusion\n")
        report.append(self._generate_conclusion())
        
        return "".join(report)
    
    def _generate_executive_summary(self) -> str:
        """Generate executive summary section."""
        successful = [r for r in self.results if r["status"] == "success"]
        failed = [r for r in self.results if r["status"] == "failed"]
        
        if not successful:
            return "⚠ **All tests failed.** The extraction approach is not viable.\n"
        
        avg_quality = sum(r["metrics"]["quality_score"] for r in successful) / len(successful)
        avg_components = sum(r["statistics"]["components"] for r in successful) / len(successful)
        avg_connections = sum(r["statistics"]["connections"] for r in successful) / len(successful)
        avg_assoc_rate = sum(r["metrics"]["association_rate"] for r in successful) / len(successful)
        
        summary = []
        summary.append(f"- **Success Rate:** {len(successful)}/{len(self.results)} ({len(successful)/len(self.results)*100:.0f}%)\n")
        summary.append(f"- **Average Quality Score:** {avg_quality:.2f}/1.00\n")
        summary.append(f"- **Average Components Detected:** {avg_components:.1f}\n")
        summary.append(f"- **Average Connections Detected:** {avg_connections:.1f}\n")
        summary.append(f"- **Average Association Rate:** {avg_assoc_rate:.1%}\n")
        summary.append(f"\n")
        
        # Overall assessment
        if avg_quality >= 0.7:
            summary.append("**Overall Assessment:** ✓ **FEASIBLE** - Extraction approach shows strong promise.\n")
        elif avg_quality >= 0.5:
            summary.append("**Overall Assessment:** ⚠ **PARTIALLY FEASIBLE** - Extraction works but needs improvement.\n")
        else:
            summary.append("**Overall Assessment:** ✗ **NOT FEASIBLE** - Extraction quality insufficient for Agent 2.\n")
        
        return "".join(summary)
    
    def _format_result(self, result: Dict[str, Any]) -> str:
        """Format individual result."""
        if result["status"] == "failed":
            return f"**Status:** ✗ FAILED\n\n**Error:** {result['error']}\n"
        
        output = []
        output.append(f"**Status:** ✓ SUCCESS\n")
        output.append(f"**Assessment:** {result['assessment']}\n")
        output.append(f"**Quality Score:** {result['metrics']['quality_score']:.2f}\n\n")
        
        stats = result["statistics"]
        output.append("**Statistics:**\n")
        output.append(f"- Components: {stats['components']}\n")
        output.append(f"- Containers: {stats['containers']}\n")
        output.append(f"- Connectors: {stats['connectors']}\n")
        output.append(f"- Connections: {stats['connections']}\n")
        output.append(f"- Unassociated OCR: {stats['unassociated_ocr']}\n")
        output.append(f"- Unassociated Shapes: {stats['unassociated_shapes']}\n\n")
        
        metrics = result["metrics"]
        output.append("**Metrics:**\n")
        output.append(f"- Association Rate: {metrics['association_rate']:.1%}\n")
        output.append(f"- Connection Ratio: {metrics['connection_ratio']:.2f}\n\n")
        
        if result["issues"]:
            output.append("**Issues:**\n")
            for issue in result["issues"]:
                output.append(f"- ⚠ {issue}\n")
            output.append("\n")
        
        return "".join(output)
    
    def _generate_analysis(self) -> str:
        """Generate analysis section."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "No successful extractions to analyze.\n"
        
        analysis = []
        
        # What works well
        analysis.append("### What Works Well\n\n")
        
        good_results = [r for r in successful if r["assessment"] in ["GOOD", "FAIR"]]
        if good_results:
            analysis.append("**Reliable extraction on:**\n")
            for r in good_results:
                analysis.append(f"- {r['diagram_name']} ({r['assessment']})\n")
            analysis.append("\n")
        
        # What doesn't work
        analysis.append("### What Doesn't Work\n\n")
        
        poor_results = [r for r in successful if r["assessment"] in ["POOR", "VERY POOR"]]
        if poor_results:
            analysis.append("**Unreliable extraction on:**\n")
            for r in poor_results:
                analysis.append(f"- {r['diagram_name']} ({r['assessment']})\n")
            analysis.append("\n")
        
        # Common issues
        all_issues = []
        for r in successful:
            all_issues.extend(r["issues"])
        
        if all_issues:
            from collections import Counter
            issue_counts = Counter(all_issues)
            
            analysis.append("**Most Common Issues:**\n")
            for issue, count in issue_counts.most_common(5):
                analysis.append(f"- {issue} ({count}x)\n")
            analysis.append("\n")
        
        return "".join(analysis)
    
    def _generate_recommendations(self) -> str:
        """Generate recommendations section."""
        recs = []
        
        recs.append("### Technology Recommendations\n\n")
        recs.append("1. **OCR Engine:** Tesseract with preprocessing works reasonably well\n")
        recs.append("   - Consider adding image preprocessing (denoising, contrast enhancement)\n")
        recs.append("   - May need machine learning-based OCR for poor quality images\n\n")
        
        recs.append("2. **Shape Detection:** OpenCV contour detection is adequate\n")
        recs.append("   - May benefit from machine learning-based object detection\n")
        recs.append("   - Consider training YOLO or similar for architectural components\n\n")
        
        recs.append("3. **Connector Detection:** Hough transform shows mixed results\n")
        recs.append("   - Most challenging aspect of extraction\n")
        recs.append("   - Consider alternative approaches: semantic segmentation, graph neural networks\n\n")
        
        recs.append("### Process Improvements\n\n")
        recs.append("1. **Add preprocessing:** Image enhancement, noise reduction, binarization\n")
        recs.append("2. **Multi-scale detection:** Process images at multiple resolutions\n")
        recs.append("3. **Post-processing:** Graph refinement, inconsistency resolution\n")
        recs.append("4. **LLM integration:** Use vision-language models for validation and correction\n\n")
        
        return "".join(recs)
    
    def _generate_conclusion(self) -> str:
        """Generate conclusion section."""
        successful = [r for r in self.results if r["status"] == "success"]
        
        if not successful:
            return "**Conclusion:** The pure computer vision approach is not feasible for Agent 2.\n"
        
        avg_quality = sum(r["metrics"]["quality_score"] for r in successful) / len(successful)
        
        conclusion = []
        
        if avg_quality >= 0.7:
            conclusion.append("**Conclusion:** ✓ **FEASIBLE FOR AGENT 2**\n\n")
            conclusion.append("The extraction pipeline demonstrates sufficient reliability for Agent 2 implementation. ")
            conclusion.append("While not perfect, the quality is adequate for LLM-based validation and correction.\n\n")
            conclusion.append("**Recommended Next Steps:**\n")
            conclusion.append("1. Implement LLM reasoning layer for validation\n")
            conclusion.append("2. Add error correction and graph refinement\n")
            conclusion.append("3. Integrate into Agent 2 architecture\n")
        
        elif avg_quality >= 0.5:
            conclusion.append("**Conclusion:** ⚠ **PARTIALLY FEASIBLE**\n\n")
            conclusion.append("The extraction works on some diagrams but needs significant improvement. ")
            conclusion.append("Consider hybrid approach: computer vision + vision-language model.\n\n")
            conclusion.append("**Recommended Next Steps:**\n")
            conclusion.append("1. Investigate vision-language models (GPT-4V, Claude with vision)\n")
            conclusion.append("2. Implement preprocessing improvements\n")
            conclusion.append("3. Re-evaluate after improvements\n")
        
        else:
            conclusion.append("**Conclusion:** ✗ **NOT FEASIBLE WITH CURRENT APPROACH**\n\n")
            conclusion.append("Pure computer vision is insufficient. Consider alternative approaches:\n\n")
            conclusion.append("**Alternative Approaches:**\n")
            conclusion.append("1. Vision-language models (GPT-4V, Claude 3.5 with vision)\n")
            conclusion.append("2. Specialized diagram understanding models\n")
            conclusion.append("3. Hybrid: CV for preprocessing + VLM for understanding\n")
        
        return "".join(conclusion)


def main():
    """Run feasibility study."""
    # Paths
    diagrams_dir = "../../../architecture diagrams"
    output_dir = "output"
    
    # Tesseract path (if not in PATH)
    tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    
    # Create study
    study = FeasibilityStudy(
        test_diagrams_dir=diagrams_dir,
        output_dir=output_dir,
        verbose=True,
        tesseract_cmd=tesseract_cmd
    )
    
    # Run study
    study.run_study()


if __name__ == "__main__":
    main()
