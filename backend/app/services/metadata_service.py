"""
Metadata Retrieval Service — ReviewerLens Gate 2.

Responsibility
──────────────
Attempt to retrieve paper metadata (title, authors, year, venue, DOI,
abstract) for each reference entry in the student's reference list.

Provider abstraction
────────────────────
All external access is isolated behind the MetadataProvider protocol.
Swapping providers requires only implementing that protocol and changing
the METADATA_PROVIDER setting — no other code changes needed.

Currently supported providers
──────────────────────────────
  "semantic_scholar"  — Semantic Scholar public Graph API (free, no key
                        required for basic use; key raises rate limit).
  "none"              — Disables retrieval entirely. Returns unavailable
                        metadata for every reference. Useful for testing
                        or when offline operation is required.

Honesty rules (enforced throughout)
────────────────────────────────────
* Never fabricate metadata.
* If a paper cannot be confidently identified, retrieval_success = False.
* All Optional fields stay None rather than being filled with guesses.
* retrieval_note explains every unsuccessful or partial result.
"""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from typing import Optional

import httpx

from app.core.config import settings
from app.schemas.literature import (
    MetadataRetrievalResult,
    PaperMetadata,
    ReferenceEntry,
)

logger = logging.getLogger(__name__)

# Semantic Scholar fields we request (keeps response payload small).
_SS_FIELDS = "title,authors,year,venue,externalIds,abstract,url"

# HTTP timeout for external calls (seconds).
_HTTP_TIMEOUT = 10.0

# Maximum characters of abstract to keep (avoids huge payloads).
_MAX_ABSTRACT_CHARS = 1500


# ══════════════════════════════════════════════════════════════════════════════
# Provider protocol
# ══════════════════════════════════════════════════════════════════════════════


class MetadataProvider(ABC):
    """
    Abstract base for metadata retrieval providers.

    Implementations must be stateless or manage their own state.
    The pipeline creates one provider instance per analysis run.
    """

    @abstractmethod
    def retrieve(self, reference: ReferenceEntry) -> PaperMetadata:
        """
        Attempt to retrieve metadata for one reference.

        Must NEVER raise — failures must be captured in the returned
        PaperMetadata with retrieval_success=False and a retrieval_note.
        """


# ══════════════════════════════════════════════════════════════════════════════
# "none" provider — returns unavailable metadata without any network call
# ══════════════════════════════════════════════════════════════════════════════


class NullMetadataProvider(MetadataProvider):
    """Used when METADATA_PROVIDER=none or during unit tests."""

    def retrieve(self, reference: ReferenceEntry) -> PaperMetadata:
        return PaperMetadata(
            retrieval_source="none",
            retrieval_success=False,
            retrieval_note="Metadata retrieval is disabled (provider=none).",
        )


# ══════════════════════════════════════════════════════════════════════════════
# Semantic Scholar provider
# ══════════════════════════════════════════════════════════════════════════════


class SemanticScholarProvider(MetadataProvider):
    """
    Retrieves paper metadata from the Semantic Scholar Graph API.

    Search strategy
    ───────────────
    1. If the reference entry carries a DOI, use the paper-lookup endpoint
       directly (most reliable).
    2. Otherwise, attempt a title-based search using keywords extracted
       from the raw reference text.
    3. If the top search result's title does not closely match the
       reference text, treat it as an unconfident match and set
       retrieval_success=False rather than returning wrong data.
    """

    def __init__(self) -> None:
        headers: dict[str, str] = {"User-Agent": "ReviewerLens/0.1"}
        api_key = settings.semantic_scholar_api_key
        if api_key:
            headers["x-api-key"] = api_key
        self._headers = headers
        self._base_url = settings.metadata_api_base_url.rstrip("/")

    def retrieve(self, reference: ReferenceEntry) -> PaperMetadata:
        try:
            if reference.doi:
                result = self._retrieve_by_doi(reference.doi)
            else:
                result = self._retrieve_by_search(reference.raw_text)
            
            # Check if Semantic Scholar provided usable metadata
            if result.retrieval_success:
                return result
            
            # Fall back to PDF extraction when SS fails
            logger.info(
                "Semantic Scholar unsuccessful for ref %d. Falling back to PDF extraction. "
                "SS note: %s",
                reference.index or 0,
                result.retrieval_note,
            )
            return _parse_metadata_from_reference_text(reference)
            
        except Exception as exc:
            logger.warning(
                "Semantic Scholar retrieval failed for ref '%s': %s. Falling back to PDF extraction.",
                reference.raw_text[:60],
                exc,
            )
            # Fall back to PDF extraction on any exception
            return _parse_metadata_from_reference_text(reference)

    # ── private ───────────────────────────────────────────────────────────────

    def _retrieve_by_doi(self, doi: str) -> PaperMetadata:
        url = f"{self._base_url}/paper/DOI:{doi}"
        params = {"fields": _SS_FIELDS}
        resp = httpx.get(url, params=params, headers=self._headers, timeout=_HTTP_TIMEOUT)
        if resp.status_code == 404:
            return PaperMetadata(
                retrieval_source="semantic_scholar",
                retrieval_success=False,
                retrieval_note=f"DOI '{doi}' not found in Semantic Scholar.",
            )
        resp.raise_for_status()
        return _parse_ss_paper(resp.json())

    def _retrieve_by_search(self, raw_text: str) -> PaperMetadata:
        query = _build_search_query(raw_text)
        if not query:
            return PaperMetadata(
                retrieval_source="semantic_scholar",
                retrieval_success=False,
                retrieval_note="Could not extract a usable search query from the reference text.",
            )

        url = f"{self._base_url}/paper/search"
        params = {"query": query, "fields": _SS_FIELDS, "limit": 1}
        resp = httpx.get(url, params=params, headers=self._headers, timeout=_HTTP_TIMEOUT)

        if resp.status_code == 404 or resp.status_code == 200 and not resp.json().get("data"):
            return PaperMetadata(
                retrieval_source="semantic_scholar",
                retrieval_success=False,
                retrieval_note=f"No results found for query: '{query}'.",
            )
        resp.raise_for_status()

        data = resp.json().get("data", [])
        if not data:
            return PaperMetadata(
                retrieval_source="semantic_scholar",
                retrieval_success=False,
                retrieval_note=f"Empty result set for query: '{query}'.",
            )

        paper = data[0]

        # Confidence check: does the result title plausibly match the reference?
        retrieved_title: str = paper.get("title") or ""
        if not _titles_plausibly_match(retrieved_title, raw_text):
            return PaperMetadata(
                retrieval_source="semantic_scholar",
                retrieval_success=False,
                retrieval_note=(
                    f"Top result title '{retrieved_title}' does not confidently "
                    f"match the reference text. Discarding to avoid wrong attribution."
                ),
            )

        return _parse_ss_paper(paper)


# ══════════════════════════════════════════════════════════════════════════════
# Public interface
# ══════════════════════════════════════════════════════════════════════════════


def retrieve_metadata_for_references(
    references: list[ReferenceEntry],
    provider: Optional[MetadataProvider] = None,
) -> list[MetadataRetrievalResult]:
    """
    Retrieve metadata for every reference in the list.

    Parameters
    ----------
    references : list[ReferenceEntry]
        The student's reference list (already index-assigned).
    provider : MetadataProvider | None
        Override the provider (used in tests).  When None, the provider
        is selected from settings.METADATA_PROVIDER.

    Returns
    -------
    list[MetadataRetrievalResult]
        One result per reference, in the same order as the input list.
    """
    if provider is None:
        provider = _build_provider()

    results: list[MetadataRetrievalResult] = []
    for ref in references:
        idx = ref.index if ref.index is not None else 0
        logger.debug("Retrieving metadata for reference %d: %.60s", idx, ref.raw_text)
        metadata = provider.retrieve(ref)
        results.append(
            MetadataRetrievalResult(
                reference_index=idx,
                reference_raw_text=ref.raw_text,
                metadata=metadata,
            )
        )

    successful = sum(1 for r in results if r.metadata and r.metadata.retrieval_success)
    logger.info(
        "Metadata retrieval: %d/%d references returned useful metadata.",
        successful,
        len(results),
    )
    return results


def _build_provider() -> MetadataProvider:
    """Instantiate the configured metadata provider."""
    name = settings.metadata_provider.lower()
    if name == "semantic_scholar":
        return SemanticScholarProvider()
    if name == "none":
        return NullMetadataProvider()
    logger.warning(
        "Unknown METADATA_PROVIDER '%s'. Falling back to NullMetadataProvider.", name
    )
    return NullMetadataProvider()


# ══════════════════════════════════════════════════════════════════════════════
# Internal helpers
# ══════════════════════════════════════════════════════════════════════════════


def _parse_ss_paper(paper: dict) -> PaperMetadata:
    """Convert a Semantic Scholar paper dict to a PaperMetadata instance."""
    authors = [a.get("name", "") for a in (paper.get("authors") or [])]
    doi = (paper.get("externalIds") or {}).get("DOI")
    abstract = paper.get("abstract")
    if abstract and len(abstract) > _MAX_ABSTRACT_CHARS:
        abstract = abstract[:_MAX_ABSTRACT_CHARS] + "…"

    return PaperMetadata(
        title=paper.get("title"),
        authors=authors if authors else None,
        year=paper.get("year"),
        venue=paper.get("venue") or None,
        doi=doi,
        abstract=abstract,
        url=paper.get("url"),
        retrieval_source="semantic_scholar",
        retrieval_success=True,
    )


def _build_search_query(raw_text: str) -> str:
    """
    Extract a concise search query from a raw reference string.

    Strategy: remove author names and year (hard to match exactly), keep
    the likely title words.  We heuristically treat the portion of the
    reference after the year as the title.
    """
    # Try to find a year and take what follows it as likely title text.
    year_match = re.search(r"\b(19|20)\d{2}\b", raw_text)
    if year_match:
        after_year = raw_text[year_match.end():].strip(" .,;:()")
        if len(after_year) >= 10:
            # Remove common reference punctuation and truncate.
            clean = re.sub(r"[^\w\s]", " ", after_year)
            return " ".join(clean.split()[:12])

    # Fallback: use the whole raw text, stripped.
    clean = re.sub(r"[^\w\s]", " ", raw_text)
    return " ".join(clean.split()[:12])


def _titles_plausibly_match(retrieved_title: str, reference_text: str) -> bool:
    """
    Rough heuristic: does the retrieved title share enough words with the
    reference text to be considered a plausible match?

    Threshold: at least 3 significant words (> 3 chars, not stop-words) must
    appear in both.  This avoids false positives on short or common titles.
    """
    if not retrieved_title:
        return False

    stop_words = {
        "the", "and", "for", "with", "that", "this", "from", "are", "was",
        "has", "have", "been", "its", "into", "using", "based",
    }

    def significant_words(text: str) -> set[str]:
        return {
            w.lower()
            for w in re.findall(r"\b[a-zA-Z]{4,}\b", text)
            if w.lower() not in stop_words
        }

    title_words = significant_words(retrieved_title)
    ref_words = significant_words(reference_text)
    overlap = title_words & ref_words
    return len(overlap) >= 3


def _parse_metadata_from_reference_text(reference: ReferenceEntry) -> PaperMetadata:
    """
    Extract available metadata from the reference's raw text as fallback.
    
    This is used when Semantic Scholar cannot provide metadata.
    Only extracts information that can be reliably identified - does not
    invent or infer missing values.
    
    Common reference formats supported:
    - Author(s). (Year). Title. Venue.
    - Author(s) (Year). Title. Venue.
    - [Number] Author(s). Title. Venue, Year.
    
    Returns
    -------
    PaperMetadata
        Metadata with retrieval_source="pdf_extracted".
        Fields that cannot be reliably extracted are left as None.
    """
    text = reference.raw_text
    
    # Extract year - most reliable pattern
    year: Optional[int] = None
    year_match = re.search(r"\b(19|20)\d{2}\b", text)
    if year_match:
        year = int(year_match.group(0))
    
    # Extract authors - typically at the start, before year or title
    # Common patterns: "LastName, F.", "LastName, F. M.", "LastName, F. & LastName2, G."
    authors: Optional[list[str]] = None
    # Look for author patterns before the year or in the first ~100 chars
    author_section = text[:year_match.start()] if year_match else text[:100]
    
    # Pattern: capture names like "Smith, J.", "Smith, J. M.", "Smith, J. & Jones, K."
    author_pattern = r"([A-Z][a-z]+(?:-[A-Z][a-z]+)?,\s*(?:[A-Z]\.?\s*)+)"
    author_matches = re.findall(author_pattern, author_section)
    if author_matches:
        # Clean up and deduplicate
        authors = [a.strip().rstrip(",") for a in author_matches if len(a.strip()) > 3]
        if authors:
            authors = list(dict.fromkeys(authors))  # Remove duplicates while preserving order
        else:
            authors = None
    
    # Extract title - typically between authors/year and venue
    # Heuristic: take the section after year (or after authors if no year)
    # up to common venue indicators or end
    title: Optional[str] = None
    if year_match:
        after_year = text[year_match.end():].strip()
        # Remove leading punctuation/whitespace
        after_year = re.sub(r"^[\s\.\,\:\)\]]+", "", after_year)
        
        # Look for venue indicators (journal, conference, proceedings, etc.)
        venue_indicators = [
            r"\bIn\s+Proceedings\b",
            r"\bProceedings\s+of\b", 
            r"\bJournal\s+of\b",
            r"\bIEEE\b",
            r"\bACM\b",
            r"\bConference\s+on\b",
            r"\bInternational\s+Conference\b",
            r"\bpp\.\s*\d+",  # page numbers
            r"\bvol\.\s*\d+",  # volume
        ]
        
        # Find the first venue indicator
        venue_start = len(after_year)
        for indicator in venue_indicators:
            match = re.search(indicator, after_year, re.IGNORECASE)
            if match and match.start() < venue_start:
                venue_start = match.start()
        
        title_text = after_year[:venue_start].strip()
        # Clean up title - remove trailing punctuation
        title_text = re.sub(r"[\.\,\:]+$", "", title_text).strip()
        
        if len(title_text) >= 10:  # Minimum reasonable title length
            title = title_text
    
    # Extract venue - typically at the end or after title
    venue: Optional[str] = None
    # Look for common venue patterns
    venue_patterns = [
        r"(?:In\s+)?(?:Proceedings\s+of\s+(?:the\s+)?)?([A-Z][^\.]{20,100})",  # Conference/proceedings
        r"(IEEE\s+[^\.]{10,80})",  # IEEE journals/conferences
        r"(ACM\s+[^\.]{10,80})",  # ACM publications
        r"([A-Z][a-z]+\s+(?:Journal|Conference|Symposium|Workshop)[^\.]{5,60})",  # Generic venues
    ]
    
    # Search for venue in the latter part of the reference
    venue_search_area = text[len(text)//2:] if len(text) > 50 else text
    for pattern in venue_patterns:
        match = re.search(pattern, venue_search_area)
        if match:
            venue_text = match.group(1).strip()
            # Clean up - remove page numbers, volumes, etc.
            venue_text = re.sub(r",?\s*(?:pp\.|vol\.|no\.)\s*[\d\-]+.*$", "", venue_text)
            venue_text = re.sub(r"[\.\,]+$", "", venue_text).strip()
            if len(venue_text) >= 10:
                venue = venue_text
                break
    
    # Determine if we extracted anything useful
    has_useful_metadata = any([year, authors, title, venue])
    
    if not has_useful_metadata:
        return PaperMetadata(
            retrieval_source="pdf_extracted",
            retrieval_success=False,
            retrieval_note="Could not reliably extract metadata from reference text.",
        )
    
    return PaperMetadata(
        title=title,
        authors=authors,
        year=year,
        venue=venue,
        doi=reference.doi,  # Preserve DOI if it was extracted
        abstract=None,  # Never available from reference text
        url=None,  # Never available from reference text
        retrieval_source="pdf_extracted",
        retrieval_success=True,
        retrieval_note="Metadata extracted from PDF reference text.",
    )
