"""Modules section identifier — deterministic alias search."""
from __future__ import annotations

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult

from app.review.section_identifiers._base import identify_by_aliases

MODULES_ALIASES: list[str] = [
    "modules",
    "system modules",
    "components",
    "subsystems",
    "system components",
    "module description",
    "module descriptions",
    "modules overview",
]

_NEIGHBOUR_STOP_HEADINGS: list[list[str]] = [
    ["methodology", "methods", "implementation"],
    ["results", "experiments", "evaluation"],
    ["conclusion", "conclusions"],
    ["architecture", "system architecture"],
    ["references", "bibliography"],
]


def identify_modules(document: ExtractedDocument) -> SectionIdentificationResult:
    return identify_by_aliases(
        document,
        aliases=MODULES_ALIASES,
        stop_heading_sets=_NEIGHBOUR_STOP_HEADINGS,
        kind_label="modules",
    )
