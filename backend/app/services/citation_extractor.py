"""
Citation Extractor Service — ReviewerLens Gate 2.

Responsibility
──────────────
Extract inline citations from a literature-survey text and return
structured CitationMatch objects with location and context information.

Supported citation patterns
───────────────────────────
The service recognises three broad families:

  Numeric — bracket style
    [1]            single reference
    [1, 2]         comma-separated list
    [1-3]          hyphen range  (resolves to [1, 2, 3])
    [1,2-4,6]      mixed list + range

  Author-year — parenthetical
    (Smith, 2024)
    (Smith et al., 2024)
    (Smith & Jones, 2024)

  Author-year — narrative
    Smith (2024)
    Smith et al. (2024)

Design decisions
────────────────
* All extraction is regex-based and deterministic.  No LLM is involved.
* Patterns are compiled once at module load time.
* Each CitationMatch records the char offset and surrounding context so
  later stages can trace findings back to the survey text.
* Expanding a range [2-5] to [2, 3, 4, 5] is done at extraction time so
  the reference mapper only ever deals with flat index lists.
* The module exposes a single public function: extract_citations().
* Adding new patterns later requires only adding an entry to _PATTERNS.
"""

import logging
import re
from typing import Optional

from app.schemas.literature import CitationExtractionResult, CitationMatch

logger = logging.getLogger(__name__)

# ── Context window around each citation ──────────────────────────────────────
_CONTEXT_CHARS = 80   # characters either side of the citation match

# ── Compiled patterns ─────────────────────────────────────────────────────────
# Each entry: (name, compiled_regex, citation_type_label)
#
# Order matters: numeric patterns are tried before author-year so that
# a parenthetical containing a number is not misclassified.

_NUMERIC_BRACKET_RE = re.compile(
    r"""
    \[                         # opening bracket
    \s*
    (\d+                       # first number
    (?:\s*[-–]\s*\d+)?         # optional range: -N or –N
    (?:\s*,\s*\d+              # optional comma-separated additional numbers
       (?:\s*[-–]\s*\d+)?      # each may itself be a range
    )*)
    \s*
    \]                         # closing bracket
    """,
    re.VERBOSE,
)

# (Smith, 2024), (Smith et al., 2024), (Smith & Jones, 2024)
_AUTHOR_YEAR_PAREN_RE = re.compile(
    r"""
    \(
    [A-Z][A-Za-z\-']+          # first author surname
    (?:                        # optional second author or et al.
        (?:\s+et\s+al\.?)      # et al.
      | (?:\s*&\s*[A-Z][A-Za-z\-']+)  # & Surname
    )?
    ,\s*
    \d{4}[a-z]?                # year, optional letter suffix (2024a)
    \)
    """,
    re.VERBOSE,
)

# Smith (2024), Smith et al. (2024)  — narrative form
_AUTHOR_YEAR_NARRATIVE_RE = re.compile(
    r"""
    \b
    [A-Z][A-Za-z\-']+          # first author surname
    (?:\s+et\s+al\.?)?         # optional et al.
    \s*
    \(\d{4}[a-z]?\)            # (year)
    """,
    re.VERBOSE,
)

_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("numeric_bracket",       _NUMERIC_BRACKET_RE,       "numeric"),
    ("author_year_paren",     _AUTHOR_YEAR_PAREN_RE,     "author_year"),
    ("author_year_narrative", _AUTHOR_YEAR_NARRATIVE_RE, "author_year"),
]


# ── Public interface ──────────────────────────────────────────────────────────


def extract_citations(survey_text: str) -> CitationExtractionResult:
    """
    Extract all inline citations from a literature-survey text.

    Parameters
    ----------
    survey_text : str
        The raw text of the student's literature survey section.

    Returns
    -------
    CitationExtractionResult
        All citation occurrences, with location and context information.
    """
    if not survey_text or not survey_text.strip():
        logger.warning("Citation extractor received empty survey text.")
        return CitationExtractionResult(
            citations=[],
            total_found=0,
            unique_reference_indices=[],
        )

    raw_matches = _find_all_matches(survey_text)
    citations = [_build_citation_match(m, survey_text) for m in raw_matches]

    # Collect all unique resolved reference indices across the entire survey.
    all_indices: set[int] = set()
    for c in citations:
        all_indices.update(c.resolved_indices)

    logger.info(
        "Citation extraction: found %d occurrences, %d unique reference indices.",
        len(citations),
        len(all_indices),
    )

    return CitationExtractionResult(
        citations=citations,
        total_found=len(citations),
        unique_reference_indices=sorted(all_indices),
    )


# ── Private helpers ───────────────────────────────────────────────────────────


def _find_all_matches(
    text: str,
) -> list[tuple[str, int, str, str]]:
    """
    Apply all patterns to the text and return de-duplicated, sorted matches.

    Returns
    -------
    list of (raw_citation, char_offset, citation_type, inner_content)
        inner_content is the captured group inside the brackets (for numeric)
        or the full match text (for author-year).
    """
    seen_offsets: set[int] = set()
    results: list[tuple[str, int, str, str]] = []

    for _name, pattern, ctype in _PATTERNS:
        for m in pattern.finditer(text):
            start = m.start()
            if start in seen_offsets:
                # A longer/earlier pattern already captured this position.
                continue
            seen_offsets.add(start)
            inner = m.group(1) if ctype == "numeric" else m.group(0)
            results.append((m.group(0), start, ctype, inner))

    # Sort by position in text for a predictable output order.
    results.sort(key=lambda x: x[1])
    return results


def _build_citation_match(
    raw_tuple: tuple[str, int, str, str],
    full_text: str,
) -> CitationMatch:
    """Build a CitationMatch from a raw regex match tuple."""
    raw_citation, offset, ctype, inner = raw_tuple

    resolved: list[int] = []
    if ctype == "numeric":
        resolved = _expand_numeric_citation(inner)

    context = _extract_context(full_text, offset, len(raw_citation))

    return CitationMatch(
        raw_citation=raw_citation,
        citation_type=ctype,
        resolved_indices=resolved,
        char_offset=offset,
        surrounding_context=context,
    )


def _expand_numeric_citation(inner: str) -> list[int]:
    """
    Parse a numeric citation's inner content and return all resolved indices.

    Examples
    --------
    "1"       → [1]
    "1, 3"    → [1, 3]
    "1-3"     → [1, 2, 3]
    "1,2-4,6" → [1, 2, 3, 4, 6]
    """
    indices: list[int] = []
    # Split on commas first.
    for token in re.split(r"\s*,\s*", inner.strip()):
        token = token.strip()
        range_match = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", token)
        if range_match:
            start, end = int(range_match.group(1)), int(range_match.group(2))
            indices.extend(range(start, end + 1))
        elif re.fullmatch(r"\d+", token):
            indices.append(int(token))
        # malformed tokens are silently skipped
    return sorted(set(indices))


def _extract_context(text: str, offset: int, match_len: int) -> Optional[str]:
    """Return a short surrounding-context snippet centred on the citation."""
    start = max(0, offset - _CONTEXT_CHARS)
    end = min(len(text), offset + match_len + _CONTEXT_CHARS)
    snippet = text[start:end].replace("\n", " ")
    # Add ellipsis indicators when the snippet is not at the text boundary.
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    return snippet
