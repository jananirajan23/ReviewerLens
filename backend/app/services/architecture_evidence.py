"""
Evidence Builder Service — Agent 2.

Converts raw visual extraction results (components, connections) into
structured evidence format for LLM verification.

Refactored from Experiment 3 research implementation.
"""
from __future__ import annotations

import logging
from typing import Any

from app.schemas.architecture import (
    ComponentEvidence,
    ConnectionEvidence,
    EvidenceQuality,
    StructuredEvidence,
)
from app.services.architecture_extraction import Component, Connection

logger = logging.getLogger(__name__)


class EvidenceBuilder:
    """
    Build structured evidence from visual extraction results.
    
    Converts Component/Connection objects into schema-compliant evidence
    and calculates quality metrics.
    
    Usage:
        builder = EvidenceBuilder()
        evidence = builder.build_evidence(components, connections, metadata)
    """
    
    def build_evidence(
        self,
        components: list[Component],
        connections: list[Connection],
        page: int,
        image_width: int,
        image_height: int
    ) -> StructuredEvidence:
        """
        Build structured evidence from extraction results.
        
        Args:
            components: Extracted components
            connections: Detected connections
            page: Page number
            image_width: Diagram width in pixels
            image_height: Diagram height in pixels
            
        Returns:
            StructuredEvidence object ready for LLM verification
        """
        logger.info(f"Building evidence: {len(components)} components, {len(connections)} connections")
        
        # Convert components to evidence format
        component_evidence = []
        labeled_count = 0
        unlabeled_count = 0
        
        for comp in components:
            comp_ev = ComponentEvidence(
                id=comp.id,
                raw_text=comp.raw_text,
                normalized_text=comp.normalized_text,
                bbox=[int(x) for x in comp.bbox],  # Convert numpy types to Python int
                center=[float(x) for x in comp.center],  # Convert numpy types to Python float
                visual_region=comp.visual_region,
                ocr_confidence=comp.ocr_confidence,
                component_confidence=comp.component_confidence
            )
            component_evidence.append(comp_ev)
            
            if comp.raw_text:
                labeled_count += 1
            else:
                unlabeled_count += 1
        
        # Convert connections to evidence format
        connection_evidence = []
        for conn in connections:
            conn_ev = ConnectionEvidence(
                source=conn.source_id,
                target=conn.target_id,
                direction=conn.direction,
                confidence=conn.confidence,
                evidence_type=conn.evidence_type
            )
            connection_evidence.append(conn_ev)
        
        # Calculate evidence quality
        quality = self._calculate_quality(components, connections)
        
        # Build extraction summary
        extraction_summary = {
            "total_components": len(components),
            "labeled_components": labeled_count,
            "unlabeled_components": unlabeled_count,
            "total_connections": len(connections),
            "ocr_method": "enhanced_multi_strategy"
        }
        
        # Build diagram metadata
        diagram_metadata = {
            "page": page,
            "image_width": image_width,
            "image_height": image_height
        }
        
        # Collect extraction warnings
        warnings = self._generate_warnings(components, connections, quality)
        
        evidence = StructuredEvidence(
            diagram=diagram_metadata,
            components=component_evidence,
            connections=connection_evidence,
            extraction_summary=extraction_summary,
            evidence_quality=quality,
            extraction_warnings=warnings
        )
        
        logger.info(f"Evidence built - Quality: {quality.overall:.2f}")
        
        return evidence
    
    def _calculate_quality(
        self,
        components: list[Component],
        connections: list[Connection]
    ) -> EvidenceQuality:
        """
        Calculate evidence quality scores.
        
        Scores (0-1):
        - ocr: Average OCR confidence of labeled components
        - components: Ratio of labeled to total components
        - connectivity: Connection density relative to components
        - overall: Weighted combination
        
        Args:
            components: Extracted components
            connections: Detected connections
            
        Returns:
            EvidenceQuality object
        """
        # OCR quality: average confidence of labeled components
        labeled_components = [c for c in components if c.raw_text]
        if labeled_components:
            ocr_quality = sum(c.ocr_confidence for c in labeled_components) / len(labeled_components)
        else:
            ocr_quality = 0.0
        
        # Component quality: ratio of labeled to total
        if components:
            component_quality = len(labeled_components) / len(components)
        else:
            component_quality = 0.0
        
        # Connectivity quality: connection density
        # Expect roughly 0.5-2 connections per component
        if components:
            expected_connections = len(components) * 1.0  # Assume ~1 connection per component
            actual_connections = len(connections)
            
            if expected_connections > 0:
                connectivity_ratio = min(actual_connections / expected_connections, 1.0)
            else:
                connectivity_ratio = 0.0
            
            # Penalize if too few connections
            if actual_connections < len(components) * 0.3:
                connectivity_quality = connectivity_ratio * 0.5
            else:
                connectivity_quality = connectivity_ratio
        else:
            connectivity_quality = 0.0
        
        # Overall quality: weighted average
        # OCR is most critical, then components, then connectivity
        overall_quality = (
            0.5 * ocr_quality +
            0.3 * component_quality +
            0.2 * connectivity_quality
        )
        
        return EvidenceQuality(
            ocr=round(ocr_quality, 3),
            components=round(component_quality, 3),
            connectivity=round(connectivity_quality, 3),
            overall=round(overall_quality, 3)
        )
    
    def _generate_warnings(
        self,
        components: list[Component],
        connections: list[Connection],
        quality: EvidenceQuality
    ) -> list[str]:
        """
        Generate warnings about extraction quality.
        
        Args:
            components: Extracted components
            connections: Detected connections
            quality: Calculated quality metrics
            
        Returns:
            List of warning strings
        """
        warnings = []
        
        # Low OCR quality
        if quality.ocr < 0.5:
            warnings.append(
                f"Low OCR confidence ({quality.ocr:.2f}). "
                "Component labels may contain errors or be incomplete."
            )
        
        # Few labeled components
        labeled_count = len([c for c in components if c.raw_text])
        if labeled_count < 3:
            warnings.append(
                f"Only {labeled_count} labeled components detected. "
                "Diagram may be minimally labeled or OCR failed."
            )
        
        # Very few connections
        if len(connections) < 2 and len(components) > 2:
            warnings.append(
                f"Only {len(connections)} connections detected for {len(components)} components. "
                "Connector detection may have failed. Relationship verification will be limited."
            )
        
        # No connections at all
        if len(connections) == 0 and len(components) > 1:
            warnings.append(
                "No connections detected. Relationship verification not possible."
            )
        
        # Low overall quality
        if quality.overall < 0.4:
            warnings.append(
                f"Overall evidence quality is low ({quality.overall:.2f}). "
                "Verification may return INSUFFICIENT_EVIDENCE status."
            )
        
        return warnings
