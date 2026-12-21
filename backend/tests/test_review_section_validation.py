"""Section identification vs. content validation (Phase 1B)."""
from __future__ import annotations

from app.schemas.extraction import SectionIdentificationResult, SectionStatus
from app.review.section_registry import SectionContentStatus, SectionKind
from app.review.section_validation import validate_content


def _ident(status, text=None, heading=None):
    return SectionIdentificationResult(
        status=status,
        section_text=text,
        heading_found=heading,
        start_page=1 if text else None,
        end_page=1 if text else None,
        method_used="deterministic",
    )


class TestContentValidation:
    def test_empty_body_is_empty(self):
        report = validate_content(
            SectionKind.LITERATURE,
            _ident(SectionStatus.FOUND, text="", heading="Literature Review"),
        )
        assert report.content_status == SectionContentStatus.EMPTY

    def test_short_body_is_short(self):
        report = validate_content(
            SectionKind.LITERATURE,
            _ident(SectionStatus.FOUND, text="x" * 50, heading="Literature Review"),
        )
        assert report.content_status == SectionContentStatus.SHORT

    def test_valid_body_is_valid(self):
        report = validate_content(
            SectionKind.LITERATURE,
            _ident(SectionStatus.FOUND, text="x " * 1000, heading="Literature Review"),
        )
        assert report.content_status == SectionContentStatus.VALID

    def test_not_found_is_not_checked(self):
        report = validate_content(
            SectionKind.ARCHITECTURE,
            _ident(SectionStatus.NOT_FOUND),
        )
        assert report.content_status == SectionContentStatus.NOT_CHECKED

    def test_ambiguous_is_not_checked(self):
        report = validate_content(
            SectionKind.ARCHITECTURE,
            _ident(SectionStatus.AMBIGUOUS),
        )
        assert report.content_status == SectionContentStatus.NOT_CHECKED

    def test_missing_identification_is_not_checked(self):
        report = validate_content(SectionKind.METHODOLOGY, None)
        assert report.content_status == SectionContentStatus.NOT_CHECKED

    def test_body_word_count_tracked(self):
        report = validate_content(
            SectionKind.ARCHITECTURE,
            _ident(SectionStatus.FOUND, text="one two three four", heading="Architecture"),
        )
        assert report.body_word_count == 4
        assert report.body_char_count == len("one two three four")
