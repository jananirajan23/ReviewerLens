"""
Agent 1 PDF-pipeline response schema — Gate 3.
"""
from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, Field
from app.schemas.extraction import ProjectContext, SectionIdentificationResult
from app.schemas.literature import LiteratureAnalysisResult


class PdfAnalysisResponse(BaseModel):
    filename: str
    section_identification: SectionIdentificationResult
    project_context: ProjectContext
    analysis: LiteratureAnalysisResult
    pipeline_warnings: list[str] = Field(default_factory=list)
