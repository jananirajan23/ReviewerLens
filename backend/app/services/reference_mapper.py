"""
Reference Mapper Service — ReviewerLens Gate 2.

Responsibility
──────────────
Map extracted citations to the student's reference list and identify:
  • MATCHED     — citation maps cleanly to exactly one reference
  • UNMATCHED   — citation has no corresponding reference entry
  • AMBIGUOUS   — citation could match more than one entry (e.g. two
                  references by the same first author in the same year)
  • UNCITED     — a reference entry that was never cited in the survey

Design decisions
────────────────
* Numeric citations ([1], [2-4]) are resolved by matching the citation
  index to the 1-based index field of the ReferenceEntry.  When entries
  have no explicit index, positional order (1, 2, 3…) is used.

* Author-year citations are matched against reference entries by:
    1. Extracting the first author surname from raw_text.
    2. Extracting the year from raw_text.
    3. Checking for a case-insensitive match on both.
  If more than one reference matches the same author+year, the result is
  AMBIGUOUS with an explanatory note.

* Ambiguous mappings are never silently resolved.  The downstream analysis
  still uses available evidence but notes the ambiguity.

* The module exposes a single public function: map_references().
"""

import logging
import re
from typing import Optional

from app.schemas.literature import (
    CitationExtractionResult,
    CitationMatch,
    MappedReference,
    ReferenceEntry,
    ReferenceMappingResult,
    ReferenceMapStatus,
)

logger = logging.getLogger(__name__)


# ── Public interface ──────────────────────────────────────────────────────────


def map_references(
    citation_result: CitationExtractionResult,
    references: list[ReferenceEntry],
) -> ReferenceMappingResult:
    """
    Map every extracted citation to the reference list.

    Parameters
    ----------
    citation_result : CitationExtractionResult
        Output of the citation extractor.
    references : list[ReferenceEntry]
        The student's reference list from the input payload.

    Returns
    -------
    ReferenceMappingResult
    """
    # Build a working index: ensure every reference has a 1-based index.
    indexed_refs = _assign_indices(references)

    mapped: list[MappedReference] = []
    cited_indices: set[int] = set()

    for citation in citation_result.citations:
        result = _map_single_citation(citation, indexed_refs)
        mapped.append(result)
        if result.status == ReferenceMapStatus.MATCHED and result.reference_index is not None:
            cited_indices.add(result.reference_index)

    # Identify references that were never cited.
    uncited: list[ReferenceEntry] = [
        ref for ref in indexed_refs if ref.index not in cited_indices
    ]

    unmatched = [m for m in mapped if m.status == ReferenceMapStatus.UNMATCHED]

    logger.info(
        "Reference mapping: %d citations processed, %d matched, %d unmatched, "
        "%d uncited references.",
        len(mapped),
        sum(1 for m in mapped if m.status == ReferenceMapStatus.MATCHED),
        len(unmatched),
        len(uncited),
    )

    return ReferenceMappingResult(
        mapped=mapped,
        uncited_references=uncited,
        unmatched_citations=[c for c in citation_result.citations
                             if any(m.citation_raw == c.raw_citation
                                    and m.status == ReferenceMapStatus.UNMATCHED
                                    for m in mapped)],
        total_references=len(indexed_refs),
        total_cited=len(cited_indices),
        total_uncited=len(uncited),
        total_unmatched_citations=len(unmatched),
    )


# ── Private helpers ───────────────────────────────────────────────────────────


def _assign_indices(references: list[ReferenceEntry]) -> list[ReferenceEntry]:
    """
    Return a copy of the reference list where every entry has a non-None index.

    If the entries already carry explicit indices those are preserved.
    Missing indices are filled by positional order (1, 2, 3…).
    """
    result: list[ReferenceEntry] = []
    for pos, ref in enumerate(references, start=1):
        if ref.index is not None:
            result.append(ref)
        else:
            result.append(ref.model_copy(update={"index": pos}))
    return result


def _map_single_citation(
    citation: CitationMatch,
    indexed_refs: list[ReferenceEntry],
) -> MappedReference:
    """Attempt to map a single citation to the indexed reference list."""

    if citation.citation_type == "numeric":
        return _map_numeric(citation, indexed_refs)
    else:
        return _map_author_year(citation, indexed_refs)


def _map_numeric(
    citation: CitationMatch,
    indexed_refs: list[ReferenceEntry],
) -> MappedReference:
    """
    Map a numeric citation.

    A numeric citation with a single resolved index maps to the reference
    whose index equals that number.  Multi-index citations (e.g. [1,2])
    each resolve individually; if all resolve cleanly the first is used
    as the representative match and the others are noted.  In practice
    the pipeline creates one MappedReference per *raw* citation token, so
    [1,2] produces one MappedReference covering both.  We report MATCHED
    if every index in the citation resolves; UNMATCHED if none do;
    AMBIGUOUS if some do and some don't (unexpected but handled).
    """
    indices = citation.resolved_indices

    if not indices:
        return MappedReference(
            citation_raw=citation.raw_citation,
            status=ReferenceMapStatus.UNMATCHED,
            ambiguity_note="No numeric indices could be parsed from the citation.",
        )

    ref_index_map = {ref.index: ref for ref in indexed_refs}
    resolved_refs = [ref_index_map[i] for i in indices if i in ref_index_map]
    missing = [i for i in indices if i not in ref_index_map]

    if not resolved_refs:
        return MappedReference(
            citation_raw=citation.raw_citation,
            status=ReferenceMapStatus.UNMATCHED,
            ambiguity_note=f"Reference indices {indices} not found in the reference list.",
        )

    if missing:
        return MappedReference(
            citation_raw=citation.raw_citation,
            status=ReferenceMapStatus.AMBIGUOUS,
            reference_index=resolved_refs[0].index,
            reference_raw_text=resolved_refs[0].raw_text,
            ambiguity_note=(
                f"Citation covers indices {indices} but indices {missing} "
                "are not present in the reference list."
            ),
        )

    # All indices resolved — use the first as the representative.
    primary = resolved_refs[0]
    return MappedReference(
        citation_raw=citation.raw_citation,
        status=ReferenceMapStatus.MATCHED,
        reference_index=primary.index,
        reference_raw_text=primary.raw_text,
    )


def _map_author_year(
    citation: CitationMatch,
    indexed_refs: list[ReferenceEntry],
) -> MappedReference:
    """
    Map an author-year citation by matching surname + year against reference texts.
    """
    surname, year = _parse_author_year(citation.raw_citation)

    if not surname or not year:
        return MappedReference(
            citation_raw=citation.raw_citation,
            status=ReferenceMapStatus.UNMATCHED,
            ambiguity_note="Could not parse author surname or year from citation.",
        )

    candidates = [
        ref for ref in indexed_refs
        if _ref_matches_author_year(ref.raw_text, surname, year)
    ]

    if len(candidates) == 0:
        return MappedReference(
            citation_raw=citation.raw_citation,
            status=ReferenceMapStatus.UNMATCHED,
            ambiguity_note=(
                f"No reference found matching author '{surname}' and year '{year}'."
            ),
        )

    if len(candidates) > 1:
        indices = [c.index for c in candidates]
        return MappedReference(
            citation_raw=citation.raw_citation,
            status=ReferenceMapStatus.AMBIGUOUS,
            reference_index=candidates[0].index,
            reference_raw_text=candidates[0].raw_text,
            ambiguity_note=(
                f"Multiple references match author '{surname}' year '{year}': "
                f"indices {indices}. First match used as representative."
            ),
        )

    matched = candidates[0]
    return MappedReference(
        citation_raw=citation.raw_citation,
        status=ReferenceMapStatus.MATCHED,
        reference_index=matched.index,
        reference_raw_text=matched.raw_text,
    )


def _parse_author_year(raw_citation: str) -> tuple[Optional[str], Optional[str]]:
    """
    Extract the first author surname and publication year from a raw citation string.

    Handles:
      [Smith, 2024]        — parenthetical
      Smith (2024)         — narrative
      (Smith et al., 2024) — parenthetical with et al.
    """
    # Year: four consecutive digits
    year_match = re.search(r"\b(\d{4})\b", raw_citation)
    year = year_match.group(1) if year_match else None

    # Surname: first capitalised word that is not a year
    surname_match = re.search(r"\b([A-Z][A-Za-z\-']+)\b", raw_citation)
    surname = surname_match.group(1) if surname_match else None

    return surname, year


def _ref_matches_author_year(ref_text: str, surname: str, year: str) -> bool:
    """
    Return True when a reference entry's raw text contains both the
    author surname and the year.

    Uses case-insensitive search to avoid capitalisation mismatches.
    """
    text_lower = ref_text.lower()
    return surname.lower() in text_lower and year in ref_text
