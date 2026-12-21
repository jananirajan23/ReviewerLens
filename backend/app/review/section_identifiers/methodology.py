"""Methodology section identifier."""
from __future__ import annotations

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult

from app.review.section_identifiers._base import identify_by_aliases

METHODOLOGY_ALIASES: list[str] = [
    "methodology",
    "methods",
    "method",
    "research methodology",
    "proposed methodology",
    "approach",
    "proposed approach",
    "implementation methodology",
]

_NEIGHBOUR_STOP_HEADINGS: list[list[str]] = [
    ["results", "experiments", "evaluation"],
    ["conclusion", "conclusions"],
    ["references", "bibliography"],
]


def identify_methodology(document: ExtractedDocument) -> SectionIdentificationResult:
    return identify_by_aliases(
        document,
        aliases=METHODOLOGY_ALIASES,
        stop_heading_sets=_NEIGHBOUR_STOP_HEADINGS,
        kind_label="methodology",
    )
