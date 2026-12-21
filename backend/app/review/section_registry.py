"""
Section registry — ReviewerLens Phase 1B.

Holds the identification and content-validation status of every section the
orchestrator cares about, plus the extracted project context (shared with
Agent 1 and Agent 2).

Rules
─────
* SectionKind is a closed enum. Adding a new section kind requires adding
  a new identifier under section_identifiers/.
* Identification (heading-level) and content (body-level) are SEPARATE
  concerns. SectionIdentificationResult.status tells you whether a heading
  was found; SectionContentStatus tells you whether the body has enough
  text to run an agent.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.extraction import (
    ProjectContext,
    SectionIdentificationResult,
    SectionStatus,
)


class SectionKind(str, Enum):
    LITERATURE    = "literature"
    REFERENCES    = "references"
    ARCHITECTURE  = "architecture"
    MODULES       = "modules"
    METHODOLOGY   = "methodology"
    RESULTS       = "results"
    CONCLUSION    = "conclusion"
    # Context sections (not from section_identifiers — populated from
    # ProjectContext so one lookup path serves everything).
    TITLE              = "title"
    PROBLEM_STATEMENT  = "problem_statement"
    OBJECTIVES         = "objectives"
    PROPOSED_APPROACH  = "proposed_approach"
    RESEARCH_GAP       = "research_gap"


class SectionContentStatus(str, Enum):
    VALID       = "valid"        # body ≥ threshold → sufficient to run
    SHORT       = "short"        # body present but below threshold
    EMPTY       = "empty"        # heading found but no body text
    NOT_CHECKED = "not_checked"  # identification did not return a body


class SectionContentReport(BaseModel):
    content_status: SectionContentStatus
    body_char_count: int = Field(0, ge=0)
    body_word_count: int = Field(0, ge=0)
    threshold_used: int = Field(0, ge=0)
    note: Optional[str] = None


class SectionEntry(BaseModel):
    kind: SectionKind
    identification: Optional[SectionIdentificationResult] = None
    content: SectionContentReport


class SectionRegistry(BaseModel):
    """Full registry of sections for a single review."""
    entries: dict[SectionKind, SectionEntry] = Field(default_factory=dict)
    project_context: ProjectContext

    # ── Lookups ───────────────────────────────────────────────────────────────

    def find(self, kind: SectionKind) -> Optional[SectionEntry]:
        return self.entries.get(kind)

    def identification_status(self, kind: SectionKind) -> SectionStatus:
        entry = self.entries.get(kind)
        if entry is None or entry.identification is None:
            return SectionStatus.NOT_FOUND
        return entry.identification.status

    def content_status(self, kind: SectionKind) -> SectionContentStatus:
        entry = self.entries.get(kind)
        if entry is None:
            return SectionContentStatus.NOT_CHECKED
        return entry.content.content_status

    def text(self, kind: SectionKind) -> Optional[str]:
        entry = self.entries.get(kind)
        if entry is None or entry.identification is None:
            return None
        return entry.identification.section_text

    def is_content_valid(self, kind: SectionKind) -> bool:
        return self.content_status(kind) == SectionContentStatus.VALID
