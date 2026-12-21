"""
Agent 2 Schema — Architecture Diagram Verification.

Response models for diagram detection, visual extraction evidence,
and LLM-based semantic verification results.
"""
from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Enums ─────────────────────────────────────────────────────────────────────


class DiagramDetectionStatus(str, Enum):
    """Status of diagram detection for a candidate region."""
    ARCHITECTURE = "architecture"  # Confidently identified as architecture diagram
    UNCERTAIN = "uncertain"        # Visual region detected but classification uncertain
    NOT_FOUND = "not_found"        # No architecture diagrams detected


class VerificationStatus(str, Enum):
    """Overall verification result status."""
    CONSISTENT = "consistent"                           # Diagram matches paper description
    INCONSISTENT = "inconsistent"                       # Meaningful architectural conflicts detected
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"     # Cannot verify reliably
    LLM_ERROR = "llm_error"                            # LLM/API failure (not an architecture finding)


# ── Component and Connection Evidence ─────────────────────────────────────────


class ComponentEvidence(BaseModel):
    """Evidence for a single detected component in the diagram."""
    id: str = Field(..., description="Component identifier (e.g., 'C1')")
    raw_text: str = Field(..., description="Raw OCR text exactly as extracted")
    normalized_text: str = Field(..., description="Normalized text for matching (lowercase, cleaned)")
    bbox: list[int] = Field(..., description="Bounding box [x1, y1, x2, y2]")
    center: list[float] = Field(..., description="Component center [x, y]")
    visual_region: str = Field(..., description="Spatial region (e.g., 'top-left', 'center')")
    ocr_confidence: float = Field(..., ge=0.0, le=1.0, description="OCR extraction confidence")
    component_confidence: float = Field(..., ge=0.0, le=1.0, description="Component detection confidence")


class ConnectionEvidence(BaseModel):
    """Evidence for a detected connection between components."""
    source: str = Field(..., description="Source component ID")
    target: str = Field(..., description="Target component ID")
    direction: str = Field(..., description="Connection direction: 'forward', 'bidirectional', 'unknown'")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Connection detection confidence")
    evidence_type: str = Field(..., description="Evidence type (e.g., 'arrow', 'line')")


class EvidenceQuality(BaseModel):
    """Quality assessment of extracted visual evidence."""
    ocr: float = Field(..., ge=0.0, le=1.0, description="OCR text quality score")
    components: float = Field(..., ge=0.0, le=1.0, description="Component detection quality")
    connectivity: float = Field(..., ge=0.0, le=1.0, description="Connection detection quality")
    overall: float = Field(..., ge=0.0, le=1.0, description="Overall evidence quality score")


class StructuredEvidence(BaseModel):
    """Complete structured visual evidence extracted from a diagram."""
    
    diagram: dict[str, Any] = Field(
        ...,
        description="Diagram metadata (page, dimensions)"
    )
    
    components: list[ComponentEvidence] = Field(
        default_factory=list,
        description="Detected component candidates with labels"
    )
    
    connections: list[ConnectionEvidence] = Field(
        default_factory=list,
        description="Detected connections between components"
    )
    
    extraction_summary: dict[str, Any] = Field(
        ...,
        description="Summary of extraction results"
    )
    
    evidence_quality: EvidenceQuality = Field(
        ...,
        description="Quality assessment of extracted evidence"
    )
    
    extraction_warnings: list[str] = Field(
        default_factory=list,
        description="Warnings about extraction quality or limitations"
    )


# ── Verification Results ──────────────────────────────────────────────────────


class ComponentMatch(BaseModel):
    """A matched component between paper and diagram."""
    paper_name: str = Field(..., description="Component name from paper description")
    diagram_component: Optional[str] = Field(
        None,
        description="Matched diagram component ID (None if not detected)"
    )
    confidence: float = Field(..., ge=0.0, le=1.0, description="Match confidence")
    reasoning: str = Field(..., description="LLM reasoning for this match")


class VerificationResult(BaseModel):
    """LLM semantic verification result for one diagram."""
    
    status: VerificationStatus = Field(
        ...,
        description="Overall verification status"
    )
    
    status_label: str = Field(
        ...,
        description="Human-readable label: CONSISTENT | INCONSISTENT | INSUFFICIENT EVIDENCE | LLM ERROR"
    )
    
    status_reasoning: str = Field(
        ...,
        description="Clear explanation of why this status was assigned"
    )
    
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Verification confidence score (0.0 for LLM errors)"
    )
    
    matched_components: list[ComponentMatch] = Field(
        default_factory=list,
        description="Components successfully matched"
    )
    
    potentially_missing: list[dict[str, str]] = Field(
        default_factory=list,
        description="Components expected but not detected (may be OCR/CV failure)"
    )
    
    potentially_extra: list[dict[str, str]] = Field(
        default_factory=list,
        description="Components detected but not mentioned in paper"
    )
    
    relationship_findings: list[dict[str, str]] = Field(
        default_factory=list,
        description="Findings about detected vs expected relationships"
    )
    
    uncertain_findings: list[str] = Field(
        default_factory=list,
        description="Architecture findings that cannot be confidently verified (NOT LLM errors)"
    )
    
    llm_reasoning: str = Field(
        ...,
        description="Detailed LLM reasoning about the verification"
    )
    
    evidence_assessment: str = Field(
        ...,
        description="LLM assessment of whether evidence was sufficient"
    )
    
    llm_error: Optional[str] = Field(
        None,
        description="LLM/API error message if verification failed technically (separate from architecture findings)"
    )


# ── Diagram Detection and Analysis ────────────────────────────────────────────


class DiagramCandidate(BaseModel):
    """A detected diagram candidate in the PDF."""
    diagram_id: str = Field(..., description="Unique diagram identifier")
    page: int = Field(..., gt=0, description="Page number (1-indexed)")
    detection_status: DiagramDetectionStatus = Field(..., description="Detection classification")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Detection confidence")
    caption: Optional[str] = Field(None, description="Figure caption if detected")
    context: Optional[str] = Field(None, description="Surrounding text context")
    detection_notes: list[str] = Field(default_factory=list, description="Detection reasoning/notes")


class DiagramAnalysis(BaseModel):
    """Complete analysis result for one architecture diagram."""
    
    diagram_candidate: DiagramCandidate = Field(
        ...,
        description="Diagram detection information"
    )
    
    image_base64: Optional[str] = Field(
        None,
        description="Base64-encoded diagram image (PNG) for frontend display"
    )
    
    evidence: StructuredEvidence = Field(
        ...,
        description="Structured visual evidence extracted from diagram"
    )
    
    verification: VerificationResult = Field(
        ...,
        description="LLM semantic verification result"
    )
    
    analysis_warnings: list[str] = Field(
        default_factory=list,
        description="Warnings about analysis quality or limitations"
    )


# ── API Response ──────────────────────────────────────────────────────────────


class ArchitectureAnalysisResponse(BaseModel):
    """API response for Agent 2 architecture diagram verification."""
    
    filename: str = Field(..., description="Uploaded PDF filename")
    
    total_pages: int = Field(..., gt=0, description="Total PDF pages")
    
    diagrams_detected: int = Field(..., ge=0, description="Number of architecture diagrams detected")
    
    diagram_analyses: list[DiagramAnalysis] = Field(
        default_factory=list,
        description="Analysis results for each detected diagram"
    )
    
    pipeline_warnings: list[str] = Field(
        default_factory=list,
        description="Pipeline-level warnings (PDF extraction, detection issues)"
    )
    
    processing_summary: dict[str, Any] = Field(
        default_factory=dict,
        description="Summary statistics about processing"
    )


# ── Internal Service Models ───────────────────────────────────────────────────


class DiagramRegion(BaseModel):
    """Internal model for a detected diagram region before classification."""
    page: int = Field(..., gt=0, description="Page number")
    bbox: list[int] = Field(..., description="Bounding box [x1, y1, x2, y2] in page coordinates")
    image_region: Any = Field(..., description="PIL Image or numpy array of the region")
    caption: Optional[str] = None
    surrounding_text: Optional[str] = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
