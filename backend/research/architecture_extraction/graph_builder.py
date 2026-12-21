"""
Build preliminary architecture graph from extracted components and connectors.
Phase 7: Graph construction.
"""
import json
from typing import List
from pathlib import Path
from models import (
    ArchitectureGraph, Component, Connector, Connection,
    OCRDetection, VisualShape
)


class GraphBuilder:
    """Build architecture graph from extracted elements."""
    
    def build_graph(
        self,
        image_name: str,
        page: int,
        components: List[Component],
        connectors: List[Connector],
        connections: List[Connection],
        unassociated_ocr: List[OCRDetection],
        unassociated_shapes: List[VisualShape]
    ) -> ArchitectureGraph:
        """
        Build architecture graph from extracted elements.
        
        Args:
            image_name: Name of source image
            page: Page number
            components: List of components
            connectors: List of connectors
            connections: List of connections
            unassociated_ocr: OCR items not associated with shapes
            unassociated_shapes: Shapes not associated with OCR
            
        Returns:
            ArchitectureGraph object
        """
        # Separate containers from regular components
        containers = [c for c in components if c.is_container]
        regular_components = [c for c in components if not c.is_container]
        
        graph = ArchitectureGraph(
            image_name=image_name,
            page=page,
            components=regular_components,
            containers=containers,
            connectors=connectors,
            connections=connections,
            unassociated_ocr=unassociated_ocr,
            unassociated_shapes=unassociated_shapes
        )
        
        return graph
    
    def save_graph(self, graph: ArchitectureGraph, output_path: str):
        """
        Save graph to JSON file.
        
        Args:
            graph: ArchitectureGraph to save
            output_path: Output file path
        """
        # Convert to dictionary
        graph_dict = graph.to_dict()
        
        # Save to JSON
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(graph_dict, f, indent=2, ensure_ascii=False)
        
        print(f"  Saved graph to: {output_path}")
    
    def load_graph(self, input_path: str) -> dict:
        """
        Load graph from JSON file.
        
        Args:
            input_path: Input file path
            
        Returns:
            Graph dictionary
        """
        with open(input_path, 'r', encoding='utf-8') as f:
            graph_dict = json.load(f)
        
        return graph_dict
    
    def print_graph_summary(self, graph: ArchitectureGraph):
        """Print summary of graph."""
        print(f"\n{'='*60}")
        print(f"Architecture Graph: {graph.image_name} (Page {graph.page})")
        print(f"{'='*60}")
        
        print(f"\nComponents: {len(graph.components)}")
        for comp in graph.components:
            label = comp.label if comp.label else "[UNLABELED]"
            print(f"  {comp.id}: {label}")
            if comp.shape:
                print(f"       Type: {comp.shape.shape_type.value}")
            print(f"       BBox: {comp.bbox.to_list()}")
            if comp.ocr_confidence:
                print(f"       OCR Conf: {comp.ocr_confidence:.2f}")
            if comp.shape_confidence:
                print(f"       Shape Conf: {comp.shape_confidence:.2f}")
        
        if graph.containers:
            print(f"\nContainers: {len(graph.containers)}")
            for cont in graph.containers:
                label = cont.label if cont.label else "[UNLABELED CONTAINER]"
                print(f"  {cont.id}: {label}")
                print(f"       BBox: {cont.bbox.to_list()}")
        
        print(f"\nConnectors: {len(graph.connectors)}")
        for conn in graph.connectors:
            arrow_str = "→" if conn.has_arrowhead else "—"
            print(f"  {conn.id}: {conn.start_point} {arrow_str} {conn.end_point}")
            print(f"       Direction: {conn.direction.value}")
            print(f"       Confidence: {conn.confidence:.2f}")
        
        print(f"\nConnections: {len(graph.connections)}")
        for conn in graph.connections:
            dir_symbol = {
                'forward': '→',
                'backward': '←',
                'bidirectional': '↔',
                'unknown': '—'
            }.get(conn.direction.value, '?')
            
            print(f"  {conn.source_id} {dir_symbol} {conn.target_id}")
            print(f"       Connector: {conn.connector_id}")
            print(f"       Confidence: {conn.confidence:.2f}")
        
        if graph.unassociated_ocr:
            print(f"\nUnassociated OCR: {len(graph.unassociated_ocr)}")
            for ocr in graph.unassociated_ocr[:5]:  # Show first 5
                print(f"  '{ocr.text}' at {ocr.bbox.to_list()}")
            if len(graph.unassociated_ocr) > 5:
                print(f"  ... and {len(graph.unassociated_ocr) - 5} more")
        
        if graph.unassociated_shapes:
            print(f"\nUnassociated Shapes: {len(graph.unassociated_shapes)}")
            for shape in graph.unassociated_shapes[:5]:  # Show first 5
                print(f"  {shape.shape_type.value} at {shape.bbox.to_list()}")
            if len(graph.unassociated_shapes) > 5:
                print(f"  ... and {len(graph.unassociated_shapes) - 5} more")
        
        print(f"\n{'='*60}\n")


def test_graph_builder():
    """Test graph builder."""
    from models import Component, Connector, Connection, BBox, Direction, VisualShape, ShapeType
    
    # Create test data
    comp1 = Component("C1", "API", BBox(100, 100, 200, 150), 
                     VisualShape(ShapeType.RECTANGLE, BBox(100, 100, 200, 150), 0.9),
                     0.95, 0.9)
    comp2 = Component("C2", "Database", BBox(400, 100, 500, 150),
                     VisualShape(ShapeType.RECTANGLE, BBox(400, 100, 500, 150), 0.85),
                     0.92, 0.85)
    
    connector = Connector("L1", (200, 125), (400, 125), [(200, 125), (400, 125)],
                         True, Direction.FORWARD, 0.8)
    
    connection = Connection("C1", "C2", "L1", Direction.FORWARD, 0.85)
    
    # Build graph
    builder = GraphBuilder()
    graph = builder.build_graph(
        "test_diagram.png", 1,
        [comp1, comp2], [connector], [connection], [], []
    )
    
    # Print summary
    builder.print_graph_summary(graph)
    
    # Save to file
    builder.save_graph(graph, "test_output/test_graph.json")


if __name__ == "__main__":
    test_graph_builder()
