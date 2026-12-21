"""References section identifier — additionally extracts a reference list."""
from __future__ import annotations

import re

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import SectionIdentificationResult, SectionStatus
from app.schemas.literature import ReferenceEntry

from app.review.section_identifiers._base import identify_by_aliases

REFERENCES_ALIASES: list[str] = [
    "references",
    "bibliography",
    "cited references",
    "citations",
]


def identify_references_section(document: ExtractedDocument) -> SectionIdentificationResult:
    return identify_by_aliases(
        document,
        aliases=REFERENCES_ALIASES,
        stop_heading_sets=[["appendix", "appendices"]],
        kind_label="references",
    )


# Pattern for numbered reference entries: "[1] Smith..." / "1. Smith..." / "1) Smith..."
_REFERENCE_HEAD_RE = re.compile(
    r"^\s*(?:\[\s*(?P<idx1>\d+)\s*\]|(?P<idx2>\d+)[\.\)])\s+(?P<body>.+)$"
)


def parse_reference_entries(section_text: str) -> list[ReferenceEntry]:
    """Parse a references section body into ReferenceEntry items.

    Supports [N], N., and N) prefixes. Multi-line entries are supported:
    continuation lines are appended until the next numbered head.

    Returns [] if no entries are detected (caller decides what to do).
    """
    if not section_text:
        return []

    lines = section_text.splitlines()
    entries: list[tuple[int, list[str]]] = []
    current: list[str] | None = None
    current_idx: int | None = None

    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            if current is not None:
                current.append("")
            continue

        head = _REFERENCE_HEAD_RE.match(line)
        if head is not None:
            # Close out current
            if current is not None and current_idx is not None:
                entries.append((current_idx, current))
            idx_str = head.group("idx1") or head.group("idx2")
            current_idx = int(idx_str)
            current = [head.group("body").strip()]
        else:
            if current is not None:
                current.append(line.strip())

    if current is not None and current_idx is not None:
        entries.append((current_idx, current))

    result: list[ReferenceEntry] = []
    for idx, parts in entries:
        text = " ".join(p for p in parts if p).strip()
        if not text:
            continue
        result.append(ReferenceEntry(index=idx, raw_text=text, doi=None))
    return result
