"""Architecture section identifier — deterministic alias search."""
from __future__ import annotations

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult

from app.review.section_identifiers._base import identify_by_aliases

ARCHITECTURE_ALIASES: list[str] = [
    "architecture",
    "system architecture",
    "proposed architecture",
    "system design",
    "proposed system",
    "proposed system architecture",
    "design",
    "system overview",
    "architecture overview",
    "high level design",
    "high-level design",
]

# Stop-boundary hints — headings often found right after "Architecture".
_NEIGHBOUR_STOP_HEADINGS: list[list[str]] = [
    ["modules", "system modules", "components", "subsystems"],
    ["methodology", "methods", "implementation"],
    ["results", "experiments", "evaluation"],
    ["conclusion", "conclusions"],
    ["references", "bibliography"],
]


def identify_architecture(document: ExtractedDocument) -> SectionIdentificationResult:
    return identify_by_aliases(
        document,
        aliases=ARCHITECTURE_ALIASES,
        stop_heading_sets=_NEIGHBOUR_STOP_HEADINGS,
        kind_label="architecture",
    )
