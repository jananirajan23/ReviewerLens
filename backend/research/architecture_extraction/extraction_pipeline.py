"""
Main extraction pipeline coordinating all phases.
Orchestrates the complete extraction process.
"""
import numpy as np
from typing import Tuple, Optional
from pathlib import Path

from models import ArchitectureGraph
from pdf_processor import PDFProcessor
from ocr_extractor import OCRExtractor
from shape_detector import ShapeDetector
from component_associator import ComponentAssociator
from connector_detector import ConnectorDetector
from graph_builder import GraphBuilder
from visualizer import Visualizer


class ExtractionPipeline:
    """Complete pipeline for extracting architecture from diagrams."""
    
    def __init__(
        self,
        tesseract_cmd: Optional[str] = None,
        dpi: int = 300,
        min_ocr_confidence: float = 30.0,
        min_shape_area: int = 500,
        verbose: bool = True
    ):
        """
        Initialize extraction pipeline.
        
        Args:
            tesseract_cmd: Path to tesseract executable (optional)
            dpi: DPI for PDF rendering
            min_ocr_confidence: Minimum OCR confidence threshold
            min_shape_area: Minimum area for shape detection
            verbose: Print progress messages
        """
        self.verbose = verbose
        
        # Initialize components
        self.pdf_processor = PDFProcessor(dpi=dpi)
        self.ocr_extractor = OCRExtractor(
            tesseract_cmd=tesseract_cmd,
            min_confidence=min_ocr_confidence
        )
        self.shape_detector = ShapeDetector(min_area=min_shape_area)
        self.component_associator = ComponentAssociator()
        self.connector_detector = ConnectorDetector()
        self.graph_builder = GraphBuilder()
        self.visualizer = Visualizer()
    
    def process_file(
        self,
        input_path: str,
        output_dir: str
    ) -> Tuple[list, list]:
        """
        Process a single file (image or PDF) and extract architecture.
        
        Args:
            input_path: Path to input file
            output_dir: Directory for outputs
            
        Returns:
            Tuple of (graphs, annotated_images)
        """
        if self.verbose:
            print(f"\n{'='*70}")
            print(f"Processing: {input_path}")
            print(f"{'='*70}")
        
        # Phase 1: Load and convert to images
        if self.verbose:
            print("\n[Phase 1] Loading input...")
        
        images = self.pdf_processor.process_input(input_path)
        
        graphs = []
        annotated_images = []
        
        # Process each page/image
        for img_array, page, source_name in images:
            if self.verbose:
                print(f"\n--- Processing: {source_name} (Page {page}) ---")
            
            # Extract architecture
            graph = self._extract_from_image(img_array, source_name, page)
            
            # Create annotated visualization
            annotated = self.visualizer.annotate_image(img_array, graph)
            
            # Save outputs
            self._save_outputs(
                graph, img_array, annotated,
                source_name, output_dir
            )
            
            graphs.append(graph)
            annotated_images.append(annotated)
        
        if self.verbose:
            print(f"\n{'='*70}")
            print(f"Completed processing: {len(graphs)} page(s)")
            print(f"{'='*70}\n")
        
        return graphs, annotated_images
    
    def _extract_from_image(
        self,
        image: np.ndarray,
        image_name: str,
        page: int
    ) -> ArchitectureGraph:
        """
        Extract architecture graph from a single image.
        
        Args:
            image: Image array (RGB)
            image_name: Name of image
            page: Page number
            
        Returns:
            ArchitectureGraph
        """
        # Phase 2: OCR extraction
        if self.verbose:
            print("\n[Phase 2] OCR extraction...")
        
        ocr_detections = self.ocr_extractor.extract_with_grouping(image, page)
        
        # Phase 3: Shape detection
        if self.verbose:
            print("\n[Phase 3] Shape detection...")
        
        shapes = self.shape_detector.detect_shapes(image)
        
        # Phase 4: Component association
        if self.verbose:
            print("\n[Phase 4] Component association...")
        
        components, unassoc_ocr, unassoc_shapes = \
            self.component_associator.associate(ocr_detections, shapes)
        
        # Filter nested components
        components = self.component_associator.filter_nested_components(components)
        
        # Phase 5-6: Connector detection and association
        if self.verbose:
            print("\n[Phase 5-6] Connector detection and association...")
        
        connectors = self.connector_detector.detect_connectors(image, components)
        connections = self.connector_detector.associate_connectors_with_components(
            connectors, components
        )
        
        # Phase 7: Build graph
        if self.verbose:
            print("\n[Phase 7] Building graph...")
        
        graph = self.graph_builder.build_graph(
            image_name=image_name,
            page=page,
            components=components,
            connectors=connectors,
            connections=connections,
            unassociated_ocr=unassoc_ocr,
            unassociated_shapes=unassoc_shapes
        )
        
        if self.verbose:
            self.graph_builder.print_graph_summary(graph)
        
        return graph
    
    def _save_outputs(
        self,
        graph: ArchitectureGraph,
        original_image: np.ndarray,
        annotated_image: np.ndarray,
        source_name: str,
        output_dir: str
    ):
        """Save all outputs for a processed image."""
        output_path = Path(output_dir)
        
        # Create output directories
        json_dir = output_path / "json"
        annotated_dir = output_path / "annotated"
        comparison_dir = output_path / "comparison"
        
        json_dir.mkdir(parents=True, exist_ok=True)
        annotated_dir.mkdir(parents=True, exist_ok=True)
        comparison_dir.mkdir(parents=True, exist_ok=True)
        
        # Save JSON
        json_file = json_dir / f"{source_name}.json"
        self.graph_builder.save_graph(graph, str(json_file))
        
        # Save annotated image
        annotated_file = annotated_dir / f"{source_name}_annotated.png"
        self.visualizer.save_annotated_image(annotated_image, str(annotated_file))
        
        # Save comparison view
        comparison = self.visualizer.create_comparison_view(
            original_image, annotated_image
        )
        comparison_file = comparison_dir / f"{source_name}_comparison.png"
        self.visualizer.save_annotated_image(comparison, str(comparison_file))


def test_pipeline():
    """Test the extraction pipeline."""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python extraction_pipeline.py <input_file>")
        print("Example: python extraction_pipeline.py test_diagram.png")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_dir = "test_output"
    
    # Create pipeline
    pipeline = ExtractionPipeline(verbose=True)
    
    # Process file
    try:
        graphs, annotated = pipeline.process_file(input_file, output_dir)
        print(f"\n✓ Successfully processed {len(graphs)} page(s)")
        print(f"✓ Outputs saved to: {output_dir}/")
        
    except Exception as e:
        print(f"\n✗ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    test_pipeline()
