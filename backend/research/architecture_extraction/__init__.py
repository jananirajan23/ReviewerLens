"""
Architecture Diagram Extraction - Research Prototype
======================================================

Feasibility study for extracting structural information from architecture diagrams.

This is NOT the production Agent 2 implementation.
This is a research prototype to evaluate extraction capabilities.

Modules:
- models: Data structures for extraction results
- pdf_processor: PDF to image conversion
- ocr_extractor: Text extraction with bounding boxes
- shape_detector: Visual shape detection
- component_associator: OCR-to-shape association
- connector_detector: Line and arrow detection
- graph_builder: Graph construction
- visualizer: Annotated visualization
- extraction_pipeline: Orchestration
- run_feasibility_study: Complete evaluation
"""

__version__ = "0.1.0"
__author__ = "ReviewerLens Research Team"
