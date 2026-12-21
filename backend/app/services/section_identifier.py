"""
Literature Section Identification Service — ReviewerLens Gate 3.

Locates the literature review / related work section inside an
ExtractedDocument using a two-stage approach:

  Stage 1 — Deterministic heading search (tried first, no LLM cost).
  Stage 2 — LLM-assisted fallback (only if Stage 1 fails and a client
             is provided; sends only the first 8 000 chars).

Public interface
────────────────
    identify_literature_section(document, llm_client=None)
        -> SectionIdentificationResult
"""
from __future__ import annotations
import logging
import re
from typing import Optional

from app.schemas.document import ExtractedDocument, PageContent
from app.schemas.extraction import SectionIdentificationResult, SectionStatus
from app.services.llm_client import LLMClient, LLMClientError

logger = logging.getLogger(__name__)

# Known headings (lower-case, without numbering)
_HEADINGS: list[str] = [
    "literature review",
    "literature survey",
    "related work",
    "related works",
    "related studies",
    "previous work",
    "prior work",
    "state of the art",
    "background and related work",
    "background and literature",
    "review of literature",
    "survey of literature",
    "review of related work",
    "related literature",
    "theoretical background",
    "theoretical framework",
    "existing work",
    "existing approaches",
    "literature and background",
]

_MIN_SECTION_CHARS = 200
_LLM_WINDOW = 8_000

_LLM_SYSTEM = (
    "You are a document structure analyser for academic project reports. "
    "Identify the literature review or related work section. "
    "Return ONLY valid JSON — no markdown. Do NOT fabricate content."
)

_LLM_USER = (
    "Document text (first {n} characters):\n\n{text}\n\n"
    "Find the literature review / related work section.\n"
    'Return: {{"heading": "<exact heading or null>", '
    '"start_indicator": "<first few words of the section body or null>", '
    '"confidence": "high" | "medium" | "low"}}'
)


def identify_literature_section(
    document: ExtractedDocument,
    llm_client: Optional[LLMClient] = None,
) -> SectionIdentificationResult:
    result = _deterministic(document)
    if result.status in (SectionStatus.FOUND, SectionStatus.PARTIAL, SectionStatus.AMBIGUOUS):
        return result
    if llm_client is None:
        return result
    return _llm_fallback(document, llm_client)


# ── Stage 1: deterministic ────────────────────────────────────────────────────

def _deterministic(document: ExtractedDocument) -> SectionIdentificationResult:
    pages = document.pages
    candidates: list[dict] = []

    for i, page in enumerate(pages):
        heading = _heading_on_page(page)
        if heading is None:
            continue
        end_idx = _next_section_idx(pages, i + 1)
        section_pages = pages[i:end_idx]
        text = "\n".join(p.text for p in section_pages).strip()
        candidates.append(
            dict(heading=heading, text=text,
                 start=page.page_number,
                 end=pages[end_idx - 1].page_number if end_idx < len(pages)
                     else pages[-1].page_number)
        )

    if not candidates:
        return SectionIdentificationResult(
            status=SectionStatus.NOT_FOUND,
            confidence_note=(
                "No recognised literature review section heading was found. "
                "Common headings searched: Literature Review, Related Work, etc."
            ),
        )

    if len(candidates) > 1:
        best = max(candidates, key=lambda c: len(c["text"]))
        return SectionIdentificationResult(
            status=SectionStatus.AMBIGUOUS,
            section_text=best["text"],
            heading_found=best["heading"],
            start_page=best["start"],
            end_page=best["end"],
            confidence_note=(
                f"{len(candidates)} candidate sections found "
                f"({', '.join(repr(c['heading']) for c in candidates)}). "
                "Largest returned; please verify."
            ),
        )

    c = candidates[0]
    if len(c["text"]) < _MIN_SECTION_CHARS:
        return SectionIdentificationResult(
            status=SectionStatus.PARTIAL,
            section_text=c["text"],
            heading_found=c["heading"],
            start_page=c["start"],
            end_page=c["end"],
            confidence_note=(
                f"Heading '{c['heading']}' found but extracted text is very short "
                f"({len(c['text'])} chars). Document may contain scanned pages."
            ),
        )

    return SectionIdentificationResult(
        status=SectionStatus.FOUND,
        section_text=c["text"],
        heading_found=c["heading"],
        start_page=c["start"],
        end_page=c["end"],
    )


def _heading_on_page(page: PageContent) -> Optional[str]:
    for line in page.text.splitlines():
        s = line.strip()
        if not s:
            continue
        n = re.sub(r"^[\divxlcIVXLC]+[\.\)]\s*", "", s.lower()).rstrip(":.- ")
        if any(n == h or n.startswith(h) for h in _HEADINGS):
            return s
    return None


def _next_section_idx(pages: list[PageContent], start: int) -> int:
    for i in range(start, len(pages)):
        for line in pages[i].text.splitlines():
            s = line.strip()
            if not s or len(s) > 80:
                continue
            if re.match(r"^(\d+|[IVXivx]+)[\.\)]\s+\S", s):
                return i
            if s.isupper() and len(s) >= 4:
                return i
            break
    return len(pages)


# ── Stage 2: LLM fallback ────────────────────────────────────────────────────

def _llm_fallback(
    document: ExtractedDocument,
    llm_client: LLMClient,
) -> SectionIdentificationResult:
    window = document.extracted_text[:_LLM_WINDOW]
    try:
        raw = llm_client.chat_json(
            system_prompt=_LLM_SYSTEM,
            user_prompt=_LLM_USER.format(n=len(window), text=window),
        )
    except LLMClientError as exc:
        logger.warning("LLM section ID failed: %s", exc)
        return SectionIdentificationResult(
            status=SectionStatus.NOT_FOUND,
            confidence_note=(
                "Deterministic search found nothing and LLM fallback failed. "
                "Verify manually that the document contains a literature section."
            ),
            method_used="llm_assisted",
        )

    heading = raw.get("heading") or None
    indicator = raw.get("start_indicator") or None
    confidence = raw.get("confidence") or "low"

    if not heading and not indicator:
        return SectionIdentificationResult(
            status=SectionStatus.NOT_FOUND,
            confidence_note="LLM could not identify a literature review section.",
            method_used="llm_assisted",
        )

    text, start_page = _locate(document, heading or indicator)
    if text is None:
        return SectionIdentificationResult(
            status=SectionStatus.PARTIAL if confidence != "low" else SectionStatus.NOT_FOUND,
            heading_found=heading,
            confidence_note=(
                f"LLM identified a section (confidence={confidence}) but could not "
                "pin it to a specific page in the extracted text."
            ),
            method_used="llm_assisted",
        )

    return SectionIdentificationResult(
        status=SectionStatus.FOUND if confidence == "high" else SectionStatus.PARTIAL,
        section_text=text,
        heading_found=heading,
        start_page=start_page,
        confidence_note=None if confidence == "high"
                        else f"LLM-assisted (confidence={confidence}). Please verify.",
        method_used="llm_assisted",
    )


def _locate(
    document: ExtractedDocument,
    indicator: str,
) -> tuple[Optional[str], Optional[int]]:
    norm = indicator.strip().lower()
    for page in document.pages:
        if norm in page.text.lower():
            idx = document.pages.index(page)
            text = "\n".join(p.text for p in document.pages[idx:]).strip()
            return text, page.page_number
    return None, None
