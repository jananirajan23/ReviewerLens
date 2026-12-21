"""Deterministic section identifiers (Phase 1B)."""
from __future__ import annotations

from app.schemas.document import ExtractedDocument, ExtractionMetadata, ExtractionStatus, PageContent
from app.schemas.extraction import SectionStatus
from app.review.section_identifiers.architecture import identify_architecture
from app.review.section_identifiers.conclusion import identify_conclusion
from app.review.section_identifiers.methodology import identify_methodology
from app.review.section_identifiers.modules import identify_modules
from app.review.section_identifiers.references import (
    identify_references_section,
    parse_reference_entries,
)
from app.review.section_identifiers.results import identify_results


def _doc(*pages_text: str) -> ExtractedDocument:
    pages = []
    for i, txt in enumerate(pages_text, start=1):
        pages.append(PageContent(
            page_number=i, text=txt, char_count=len(txt), has_text=bool(txt.strip()),
        ))
    return ExtractedDocument(
        filename="t.pdf",
        page_count=len(pages),
        extracted_text="\n".join(pages_text),
        pages=pages,
        extraction_metadata=ExtractionMetadata(
            total_pages=len(pages),
            pages_with_text=sum(1 for p in pages if p.has_text),
            pages_without_text=sum(1 for p in pages if not p.has_text),
            total_char_count=sum(len(t) for t in pages_text),
            extraction_status=ExtractionStatus.SUCCESS,
        ),
    )


class TestArchitecture:
    def test_architecture_heading_found(self):
        doc = _doc(
            "Introduction\nBackground text here " * 20,
            "System Architecture\nThe system consists of three main components ..." * 10,
            "Conclusion\nWe conclude that ..." * 10,
        )
        result = identify_architecture(doc)
        assert result.status == SectionStatus.FOUND
        assert result.heading_found.lower().startswith("system architecture")
        assert "components" in (result.section_text or "")

    def test_architecture_not_found(self):
        doc = _doc("Introduction", "Methodology section", "Conclusion")
        result = identify_architecture(doc)
        assert result.status == SectionStatus.NOT_FOUND


class TestModules:
    def test_modules_heading_found(self):
        doc = _doc(
            "Introduction\nWe start by...",
            "Modules\n1. User Interface\n2. Authentication\n3. Storage",
        )
        result = identify_modules(doc)
        assert result.status == SectionStatus.FOUND
        assert "User Interface" in (result.section_text or "")

    def test_modules_alias_components(self):
        doc = _doc("Intro", "Components\n- A\n- B\n- C")
        result = identify_modules(doc)
        assert result.status == SectionStatus.FOUND


class TestMethodologyResultsConclusion:
    def test_methodology(self):
        doc = _doc("Intro", "Methodology\nWe use a mixed-methods approach ...")
        assert identify_methodology(doc).status == SectionStatus.FOUND

    def test_results(self):
        doc = _doc("Intro", "Results\nWe observe ...")
        assert identify_results(doc).status == SectionStatus.FOUND

    def test_conclusion(self):
        doc = _doc("Intro", "Conclusion\nIn summary ...")
        assert identify_conclusion(doc).status == SectionStatus.FOUND


class TestReferencesParser:
    def test_parse_bracketed(self):
        text = "[1] Smith, J. 2020. Paper A.\n[2] Jones, K. 2021. Paper B."
        entries = parse_reference_entries(text)
        assert len(entries) == 2
        assert entries[0].index == 1
        assert "Smith" in entries[0].raw_text

    def test_parse_numbered_dot(self):
        text = "1. First ref.\n2. Second ref."
        entries = parse_reference_entries(text)
        assert len(entries) == 2

    def test_multiline_entry(self):
        text = "[1] Smith, J. 2020.\n    Continued on next line.\n[2] Jones."
        entries = parse_reference_entries(text)
        assert len(entries) == 2
        assert "Continued" in entries[0].raw_text

    def test_empty_returns_empty_list(self):
        assert parse_reference_entries("") == []
        assert parse_reference_entries("no numbered entries here") == []

    def test_identify_references_section(self):
        doc = _doc(
            "Intro",
            "Methodology section",
            "References\n[1] Smith, J. 2020.\n[2] Jones, K.",
        )
        ident = identify_references_section(doc)
        assert ident.status == SectionStatus.FOUND
        assert "References" in (ident.heading_found or "")
