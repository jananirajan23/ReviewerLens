"""
Section content validation — ReviewerLens Phase 1B.

Separates HEADING IDENTIFICATION (existing SectionIdentificationResult) from
CONTENT VALIDATION (body-level). Produces a SectionContentReport per section.
"""
from __future__ import annotations

from typing import Optional

from app.schemas.extraction import SectionIdentificationResult, SectionStatus
from app.review.section_registry import (
    SectionContentReport,
    SectionContentStatus,
    SectionKind,
)
from app.review.section_validation_config import (
    DEFAULT_MIN_CHARS,
    SECTION_MIN_CHARS,
)


def validate_content(
    kind: SectionKind,
    identification: Optional[SectionIdentificationResult],
) -> SectionContentReport:
    """Produce a SectionContentReport for the given identification result."""
    threshold = SECTION_MIN_CHARS.get(kind, DEFAULT_MIN_CHARS)

    if identification is None:
        return SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=threshold,
            note="No identification result.",
        )

    if identification.status == SectionStatus.NOT_FOUND:
        return SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=threshold,
            note="Section not found.",
        )

    if identification.status == SectionStatus.AMBIGUOUS:
        return SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=threshold,
            note="Section identification ambiguous.",
        )

    body = (identification.section_text or "").strip()
    char_count = len(body)
    word_count = len(body.split()) if body else 0

    if char_count == 0:
        status = SectionContentStatus.EMPTY
    elif char_count < threshold:
        status = SectionContentStatus.SHORT
    else:
        status = SectionContentStatus.VALID

    return SectionContentReport(
        content_status=status,
        body_char_count=char_count,
        body_word_count=word_count,
        threshold_used=threshold,
        note=None,
    )
