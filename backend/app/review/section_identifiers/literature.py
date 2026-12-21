"""Thin adapter over the existing literature section_identifier service."""
from __future__ import annotations

from typing import Optional

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult
from app.services.llm_client import LLMClient
from app.services.section_identifier import identify_literature_section


def identify_literature(
    document: ExtractedDocument,
    llm_client: Optional[LLMClient] = None,
) -> SectionIdentificationResult:
    """Delegate to the existing Gate-3 service without modification."""
    return identify_literature_section(document, llm_client=llm_client)
