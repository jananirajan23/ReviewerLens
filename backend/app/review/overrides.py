"""
User-supplied project overrides for the preview review endpoint.

The preview endpoint accepts the same optional form fields as the existing
/api/agent1/analyze-pdf endpoint. Overrides are applied on top of the values
extracted from the PDF.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class ReviewOverrides(BaseModel):
    project_title:        Optional[str] = None
    problem_statement:    Optional[str] = None
    objectives:           Optional[str] = None     # newline-separated
    proposed_approach:    Optional[str] = None
    claimed_research_gap: Optional[str] = None
