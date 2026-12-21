"""
Shared heading-search helper for Phase 1B section identifiers.

This mirrors the pattern used by the existing section_identifier.py for
Agent 1 (literature) — a deterministic scan of each page's first few lines
for a known heading, followed by extraction of the body up to the next
plausible heading. Kept as a small helper so new identifiers can be written
in a dozen lines each.
"""
from __future__ import annotations

import re
from typing import Optional

from app.schemas.document import ExtractedDocument, PageContent
from app.schemas.extraction import SectionIdentificationResult, SectionStatus

_LINE_SPLIT_RE = re.compile(r"\r?\n")
_NUMBERING_RE = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[a-z]\.|\([a-z]\))\s*", re.IGNORECASE)
_HEADING_MAX_LINE_LEN = 120


def normalise_heading_line(line: str) -> str:
    """Lower-case, strip numbering/colon/whitespace. Used only for comparison."""
    s = line.strip()
    s = _NUMBERING_RE.sub("", s)
    s = s.rstrip(":").strip()
    return s.lower()


def is_potential_heading(line: str) -> bool:
    """Loose: short line, no terminal period, mostly-alpha words."""
    s = line.strip()
    if not s or len(s) > _HEADING_MAX_LINE_LEN:
        return False
    if s.endswith(".") or s.endswith("…"):
        return False
    words = s.split()
    if not words or len(words) > 10:
        return False
    return True


def _first_lines_of_page(page: PageContent, n: int = 5) -> list[str]:
    lines = [ln for ln in _LINE_SPLIT_RE.split(page.text) if ln.strip()]
    return lines[:n]


def find_heading_match(
    document: ExtractedDocument,
    aliases: list[str],
) -> Optional[tuple[int, str]]:
    """Return (page_index, matched_heading_text) or None.

    Matches when any alias equals the normalised first-5-lines of a page.
    """
    alias_set = {a.lower().strip().rstrip(":") for a in aliases}
    for idx, page in enumerate(document.pages):
        for raw_line in _first_lines_of_page(page):
            norm = normalise_heading_line(raw_line)
            if norm in alias_set:
                return idx, raw_line.strip()
    return None


def _next_heading_page(
    document: ExtractedDocument,
    start_idx: int,
    stop_aliases_sets: list[set[str]],
) -> int:
    """Return the index of the next page whose first line is a potential
    heading (or one of the stop aliases). Defaults to len(pages)."""
    stop_flat = set().union(*stop_aliases_sets) if stop_aliases_sets else set()
    for i in range(start_idx, len(document.pages)):
        for raw_line in _first_lines_of_page(document.pages[i], n=3):
            norm = normalise_heading_line(raw_line)
            if norm in stop_flat:
                return i
            if is_potential_heading(raw_line) and norm != "":
                # Accept any 3-word-or-shorter all-title-case-looking line as
                # a boundary. Conservative: this is only used to bound a body;
                # if it under-bounds, the next identifier is also deterministic.
                words = raw_line.strip().split()
                if 1 <= len(words) <= 6 and all(
                    w[:1].isupper() or w.isupper() for w in words if w
                ):
                    return i
    return len(document.pages)


def identify_by_aliases(
    document: ExtractedDocument,
    aliases: list[str],
    stop_heading_sets: Optional[list[list[str]]] = None,
    kind_label: str = "section",
) -> SectionIdentificationResult:
    """Deterministic identifier: find the first page whose first lines contain
    one of `aliases`; body is that page's text + following pages up to the
    next heading-looking page."""
    stop_aliases_sets = [
        {a.lower().strip().rstrip(":") for a in alist}
        for alist in (stop_heading_sets or [])
    ]

    match = find_heading_match(document, aliases)
    if match is None:
        return SectionIdentificationResult(
            status=SectionStatus.NOT_FOUND,
            section_text=None,
            heading_found=None,
            start_page=None,
            end_page=None,
            confidence_note=f"No {kind_label} heading matched any of {len(aliases)} aliases.",
            method_used="deterministic",
        )

    start_idx, heading = match
    end_idx = _next_heading_page(document, start_idx + 1, stop_aliases_sets)
    body_pages = document.pages[start_idx:end_idx]
    body = "\n".join(p.text for p in body_pages).strip()
    start_page = document.pages[start_idx].page_number
    end_page = document.pages[end_idx - 1].page_number if end_idx > 0 else start_page

    return SectionIdentificationResult(
        status=SectionStatus.FOUND,
        section_text=body,
        heading_found=heading,
        start_page=start_page,
        end_page=end_page,
        confidence_note=None,
        method_used="deterministic",
    )
