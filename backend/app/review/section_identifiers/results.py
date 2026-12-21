"""Results section identifier."""
from __future__ import annotations

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult

from app.review.section_identifiers._base import identify_by_aliases

RESULTS_ALIASES: list[str] = [
    "results",
    "experiments",
    "experiments and results",
    "evaluation",
    "evaluation results",
    "experimental results",
    "findings",
    "results and discussion",
]

_NEIGHBOUR_STOP_HEADINGS: list[list[str]] = [
    ["conclusion", "conclusions", "discussion"],
    ["future work"],
    ["references", "bibliography"],
]


def identify_results(document: ExtractedDocument) -> SectionIdentificationResult:
    return identify_by_aliases(
        document,
        aliases=RESULTS_ALIASES,
        stop_heading_sets=_NEIGHBOUR_STOP_HEADINGS,
        kind_label="results",
    )
