"""
Data models for architecture diagram verification.
Focus on verification, not reconstruction.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from enum import Enum


class VerificationStatus(str, Enum):
    """Overall verification status."""
    CONSISTENT = "CONSISTENT"
    POTENTIAL_INCONSISTENCY = "POTENTIAL_INCONSISTENCY"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ConfidenceLevel(str, Enum):
    """Evidence confidence levels."""
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class FindingSeverity(str, Enum):
    """Severity of verification findings."""
    CRITICAL = "critical"
    MODERATE = "moderate"
    MINOR = "minor"
    INFORMATIONAL = "informational"


@dataclass
class DiagramComponent:
    """Component detected in diagram."""
    label: str
    normalized_label: str
    bbox: Dict[str, int]
    ocr_confidence: float
    visual_confidence: Optional[float] = None
    component_type: str = "bounded_region"  # Don't claim specific types without evidence
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "normalized_label": self.normalized_label,
            "bbox": self.bbox,
            "ocr_confidence": round(self.ocr_confidence, 3),
            "visual_confidence": round(self.visual_confidence, 3) if self.visual_confidence else None,
            "component_type": self.component_type
        }


@dataclass
class DiagramRelationship:
    """Relationship detected in diagram."""
    source: str
    target: str
    confidence: float
    evidence_type: str  # "strong_visual", "spatial_proximity", "uncertain"
    direction: Optional[str] = None  # "forward", "backward", "bidirectional", "unknown"
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "confidence": round(self.confidence, 3),
            "evidence_type": self.evidence_type,
            "direction": self.direction
        }


@dataclass
class PaperArchitectureClaim:
    """Architecture claim extracted from paper text."""
    claim_text: str
    components_mentioned: List[str]
    relationships_mentioned: List[Dict[str, str]]
    layers_mentioned: List[str] = field(default_factory=list)
    source_section: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "claim_text": self.claim_text,
            "components_mentioned": self.components_mentioned,
            "relationships_mentioned": self.relationships_mentioned,
            "layers_mentioned": self.layers_mentioned,
            "source_section": self.source_section
        }


@dataclass
class VerificationFinding:
    """Single verification finding."""
    finding_type: str  # "missing_component", "extra_component", "relationship_mismatch", "naming_variation"
    description: str
    severity: FindingSeverity
    confidence: ConfidenceLevel
    evidence: Dict[str, Any]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "finding_type": self.finding_type,
            "description": self.description,
            "severity": self.severity.value,
            "confidence": self.confidence.value,
            "evidence": self.evidence
        }


@dataclass
class ComponentMatch:
    """Matched component between paper and diagram."""
    paper_name: str
    diagram_name: str
    normalized_name: str
    match_confidence: float
    match_method: str  # "exact", "normalized", "abbreviation", "partial"
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "paper_name": self.paper_name,
            "diagram_name": self.diagram_name,
            "normalized_name": self.normalized_name,
            "match_confidence": round(self.match_confidence, 3),
            "match_method": self.match_method
        }


@dataclass
class VerificationResult:
    """Complete verification result for a diagram."""
    document_name: str
    diagram_page: int
    
    # Extracted from diagram
    diagram_components: List[DiagramComponent] = field(default_factory=list)
    diagram_relationships: List[DiagramRelationship] = field(default_factory=list)
    
    # Extracted from paper
    paper_claims: List[PaperArchitectureClaim] = field(default_factory=list)
    
    # Verification results
    matched_components: List[ComponentMatch] = field(default_factory=list)
    findings: List[VerificationFinding] = field(default_factory=list)
    
    # Overall assessment
    overall_status: VerificationStatus = VerificationStatus.INSUFFICIENT_EVIDENCE
    overall_confidence: float = 0.0
    
    # Statistics
    statistics: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "document": {
                "filename": self.document_name
            },
            "diagram": {
                "page": self.diagram_page
            },
            "extracted_components": [c.to_dict() for c in self.diagram_components],
            "extracted_relationships": [r.to_dict() for r in self.diagram_relationships],
            "paper_architecture_claims": [c.to_dict() for c in self.paper_claims],
            "verification": {
                "matched_components": [m.to_dict() for m in self.matched_components],
                "findings": [f.to_dict() for f in self.findings]
            },
            "overall_status": self.overall_status.value,
            "overall_confidence": round(self.overall_confidence, 3),
            "statistics": self.statistics
        }
    
    def add_finding(
        self,
        finding_type: str,
        description: str,
        severity: FindingSeverity,
        confidence: ConfidenceLevel,
        evidence: Dict[str, Any]
    ):
        """Helper to add a finding."""
        self.findings.append(VerificationFinding(
            finding_type=finding_type,
            description=description,
            severity=severity,
            confidence=confidence,
            evidence=evidence
        ))
    
    def calculate_statistics(self):
        """Calculate verification statistics."""
        self.statistics = {
            "diagram_components_detected": len(self.diagram_components),
            "diagram_relationships_detected": len(self.diagram_relationships),
            "paper_components_mentioned": sum(
                len(claim.components_mentioned) for claim in self.paper_claims
            ),
            "matched_components": len(self.matched_components),
            "total_findings": len(self.findings),
            "findings_by_type": self._count_findings_by_type(),
            "findings_by_severity": self._count_findings_by_severity()
        }
    
    def _count_findings_by_type(self) -> Dict[str, int]:
        """Count findings by type."""
        counts = {}
        for finding in self.findings:
            counts[finding.finding_type] = counts.get(finding.finding_type, 0) + 1
        return counts
    
    def _count_findings_by_severity(self) -> Dict[str, int]:
        """Count findings by severity."""
        counts = {}
        for finding in self.findings:
            counts[finding.severity.value] = counts.get(finding.severity.value, 0) + 1
        return counts
