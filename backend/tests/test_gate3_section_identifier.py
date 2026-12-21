"""
Gate 3 — Section Identifier Tests.

All tests are fully deterministic — no LLM or network calls.

Covers:
  - FOUND:     heading detected, sufficient text extracted
  - PARTIAL:   heading detected, text too short
  - AMBIGUOUS: multiple candidate headings
  - NOT_FOUND: no recognisable heading
  - Various heading styles (numbered, plain, title-case)
  - LLM fallback called only when deterministic fails
  - LLM failure handled gracefully → NOT_FOUND
  - section_text / start_page / end_page populated correctly
"""

import pytest

from app.schemas.document import ExtractedDocument, ExtractionMetadata, ExtractionStatus, PageContent
from app.schemas.extraction import SectionStatus
from app.services.llm_client import LLMClient, LLMClientError
from app.services.section_identifier import identify_literature_section


# ── helpers ───────────────────────────────────────────────────────────────────

def _doc(*page_texts: str) -> ExtractedDocument:
    """Build a minimal ExtractedDocument from page text strings."""
    pages = [
        PageContent(
            page_number=i + 1,
            text=t,
            char_count=len(t),
            has_text=len(t.strip()) >= 10,
        )
        for i, t in enumerate(page_texts)
    ]
    full = "\n".join(t for t in page_texts)
    return ExtractedDocument(
        filename="test.pdf",
        page_count=len(pages),
        extracted_text=full,
        pages=pages,
        extraction_metadata=ExtractionMetadata(
            total_pages=len(pages),
            pages_with_text=sum(1 for p in pages if p.has_text),
            pages_without_text=sum(1 for p in pages if not p.has_text),
            total_char_count=len(full),
            extraction_status=ExtractionStatus.SUCCESS,
        ),
    )


class MockLLMFound(LLMClient):
    def __init__(self):
        pass
    def chat_json(self, system_prompt, user_prompt):
        return {"heading": "Related Work", "start_indicator": "Several studies", "confidence": "high"}


class MockLLMNotFound(LLMClient):
    def __init__(self):
        pass
    def chat_json(self, system_prompt, user_prompt):
        return {"heading": None, "start_indicator": None, "confidence": "low"}


class MockLLMFailing(LLMClient):
    def __init__(self):
        pass
    def chat_json(self, system_prompt, user_prompt):
        raise LLMClientError("Simulated LLM error")


# ══════════════════════════════════════════════════════════════════════════════
# FOUND
# ══════════════════════════════════════════════════════════════════════════════

class TestSectionFound:
    def test_plain_heading(self):
        doc = _doc(
            "Introduction\nThis project addresses monitoring.",
            "Literature Review\n" + "This section reviews deep learning approaches. " * 20,
            "3. Methodology\nWe use a CNN architecture.",
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.FOUND

    def test_numbered_heading(self):
        doc = _doc(
            "1. Introduction\nBackground text here.",
            "2. Literature Survey\n" + "Multiple studies have explored IoT sensing. " * 20,
            "3. Design\nSystem architecture follows.",
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.FOUND

    def test_related_work_heading(self):
        doc = _doc(
            "Introduction\nMotivation for the project.",
            "Related Work\n" + "Prior work by Smith (2022) explored neural methods. " * 20,
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.FOUND

    def test_section_text_populated(self):
        survey_body = "Deep learning [1] has been widely used. " * 30
        doc = _doc(
            "Introduction\nSome intro text.",
            f"Literature Review\n{survey_body}",
        )
        r = identify_literature_section(doc)
        assert r.section_text is not None
        assert len(r.section_text) >= 200

    def test_heading_found_populated(self):
        doc = _doc(
            "Introduction\nIntro content.",
            "Related Work\n" + "x " * 200,
        )
        r = identify_literature_section(doc)
        assert r.heading_found is not None
        assert "Related" in r.heading_found

    def test_start_page_correct(self):
        doc = _doc(
            "Introduction\nIntro content.",
            "Literature Review\n" + "survey content " * 50,
        )
        r = identify_literature_section(doc)
        assert r.start_page == 2

    def test_method_used_is_deterministic(self):
        doc = _doc(
            "Introduction\nIntro.",
            "Related Work\n" + "content " * 100,
        )
        r = identify_literature_section(doc)
        assert r.method_used == "deterministic"

    def test_state_of_the_art_heading(self):
        doc = _doc(
            "Introduction\nBackground.",
            "State of the Art\n" + "Many techniques have been proposed. " * 20,
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.FOUND


# ══════════════════════════════════════════════════════════════════════════════
# PARTIAL
# ══════════════════════════════════════════════════════════════════════════════

class TestSectionPartial:
    def test_heading_found_but_text_too_short(self):
        doc = _doc(
            "Introduction\nIntro content here.",
            "Literature Review\nOnly a few words.",   # < 200 chars
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.PARTIAL

    def test_partial_still_returns_text(self):
        doc = _doc(
            "Introduction\nIntro.",
            "Related Work\nShort section.",
        )
        r = identify_literature_section(doc)
        assert r.section_text is not None

    def test_partial_has_confidence_note(self):
        doc = _doc(
            "Introduction\nIntro.",
            "Literature Review\nBrief.",
        )
        r = identify_literature_section(doc)
        assert r.confidence_note is not None


# ══════════════════════════════════════════════════════════════════════════════
# AMBIGUOUS
# ══════════════════════════════════════════════════════════════════════════════

class TestSectionAmbiguous:
    def test_two_candidates_returns_ambiguous(self):
        doc = _doc(
            "Literature Review\n" + "content A " * 50,
            "Related Work\n" + "content B " * 50,
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.AMBIGUOUS

    def test_ambiguous_returns_section_text(self):
        doc = _doc(
            "Literature Review\n" + "review content " * 30,
            "Related Work\n" + "related content " * 30,
        )
        r = identify_literature_section(doc)
        assert r.section_text is not None

    def test_ambiguous_note_mentions_count(self):
        doc = _doc(
            "Literature Survey\n" + "survey " * 30,
            "Related Work\n" + "related " * 30,
        )
        r = identify_literature_section(doc)
        assert r.confidence_note is not None
        assert "2" in r.confidence_note


# ══════════════════════════════════════════════════════════════════════════════
# NOT_FOUND
# ══════════════════════════════════════════════════════════════════════════════

class TestSectionNotFound:
    def test_no_heading_no_llm(self):
        doc = _doc(
            "Introduction\nThis project is about smart systems.",
            "Methodology\nWe use sensor arrays.",
            "Results\nThe system performed well.",
        )
        r = identify_literature_section(doc)
        assert r.status == SectionStatus.NOT_FOUND

    def test_not_found_has_confidence_note(self):
        doc = _doc("Methodology\nDesign details.", "Results\nOutcome summary.")
        r = identify_literature_section(doc)
        assert r.confidence_note is not None

    def test_not_found_section_text_is_none(self):
        doc = _doc("Methodology\nDesign details.")
        r = identify_literature_section(doc)
        assert r.section_text is None


# ══════════════════════════════════════════════════════════════════════════════
# LLM fallback
# ══════════════════════════════════════════════════════════════════════════════

class TestLLMFallback:
    def _no_heading_doc(self):
        return _doc(
            "Introduction\nBackground.",
            "Several studies have explored this. " * 20,
        )

    def test_llm_not_called_when_deterministic_succeeds(self):
        doc = _doc(
            "Intro\nContent.",
            "Related Work\n" + "survey text " * 50,
        )
        # If LLM were called, it would raise — but it shouldn't be called
        r = identify_literature_section(doc, llm_client=MockLLMFailing())
        assert r.status == SectionStatus.FOUND

    def test_llm_called_when_deterministic_fails(self):
        doc = _doc(
            "Several studies have explored this. " * 30,
        )
        # MockLLMFound returns a heading it found
        r = identify_literature_section(doc, llm_client=MockLLMFound())
        assert r.method_used == "llm_assisted"

    def test_llm_failure_returns_not_found(self):
        doc = self._no_heading_doc()
        r = identify_literature_section(doc, llm_client=MockLLMFailing())
        assert r.status == SectionStatus.NOT_FOUND

    def test_llm_not_found_response_returns_not_found(self):
        doc = self._no_heading_doc()
        r = identify_literature_section(doc, llm_client=MockLLMNotFound())
        assert r.status == SectionStatus.NOT_FOUND

    def test_no_llm_client_returns_not_found_gracefully(self):
        doc = self._no_heading_doc()
        r = identify_literature_section(doc, llm_client=None)
        assert r.status == SectionStatus.NOT_FOUND
        assert r.confidence_note is not None
