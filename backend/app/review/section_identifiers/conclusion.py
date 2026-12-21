"""Conclusion section identifier."""
from __future__ import annotations

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult

from app.review.section_identifiers._base import identify_by_aliases

CONCLUSION_ALIASES: list[str] = [
    "conclusion",
    "conclusions",
    "conclusion and future work",
    "conclusions and future work",
    "summary",
    "summary and conclusion",
    "summary and conclusions",
]

_NEIGHBOUR_STOP_HEADINGS: list[list[str]] = [
    ["references", "bibliography"],
    ["appendix", "appendices"],
]


def identify_conclusion(document: ExtractedDocument) -> SectionIdentificationResult:
    return identify_by_aliases(
        document,
        aliases=CONCLUSION_ALIASES,
        stop_heading_sets=_NEIGHBOUR_STOP_HEADINGS,
        kind_label="conclusion",
    )
