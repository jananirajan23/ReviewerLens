"""
Gate 3 extraction schemas — section identification and project context.
"""
from __future__ import annotations
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class SectionStatus(str, Enum):
    FOUND     = "found"
    PARTIAL   = "partial"
    AMBIGUOUS = "ambiguous"
    NOT_FOUND = "not_found"


class SectionIdentificationResult(BaseModel):
    status: SectionStatus
    section_text: Optional[str] = None
    heading_found: Optional[str] = None
    start_page: Optional[int] = Field(None, ge=1)
    end_page: Optional[int] = Field(None, ge=1)
    confidence_note: Optional[str] = None
    method_used: str = "deterministic"


class ContextFieldStatus(str, Enum):
    EXTRACTED = "extracted"
    INFERRED  = "inferred"
    MISSING   = "missing"
    MANUAL    = "manual"


class ProjectContextField(BaseModel):
    value: Optional[str] = None
    status: ContextFieldStatus
    source_pages: list[int] = Field(default_factory=list)
    confidence_note: Optional[str] = None


class ProjectContext(BaseModel):
    title: ProjectContextField
    problem_statement: ProjectContextField
    objectives: list[ProjectContextField] = Field(default_factory=list)
    proposed_approach: ProjectContextField
    research_gap: ProjectContextField = Field(
        default_factory=lambda: ProjectContextField(
            value=None, status=ContextFieldStatus.MISSING
        ),
        description=(
            "The student's explicitly stated research gap, if present in the document. "
            "Status EXTRACTED when found under a recognised heading, INFERRED when "
            "obtained via LLM fallback, MISSING when absent."
        ),
    )
    extraction_notes: list[str] = Field(default_factory=list)
