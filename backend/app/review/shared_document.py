"""
Shared document — one-time text extraction + section registry build (Phase 1B).

A SharedDocument wraps:
    - the pdf_bytes (for existing services that take raw bytes, e.g.
      DiagramDetector),
    - the ExtractedDocument produced by one call to pdf_ingestion.extract_document,
    - the ProjectContext produced by one call to extract_project_context,
    - the SectionRegistry (literature + architecture + modules + methodology +
      results + conclusion + references + context sections),
    - cached diagram candidates (populated lazily, if/when Agent 2 AV runs).

The orchestrator holds exactly one SharedDocument per review. Each runner
reads from it; the PDF is never re-extracted for text.

Diagram detection remains a known limitation: DiagramDetector.detect_diagrams
and DiagramDetector.extract_diagram_image internally call fitz.open(). We do
NOT modify that service in Phase 1B. We do, however, call detect_diagrams at
most ONCE per review via the diagram_candidates cache below.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import (
    ContextFieldStatus,
    ProjectContext,
    ProjectContextField,
    SectionIdentificationResult,
    SectionStatus,
)
from app.schemas.literature import ReferenceEntry
from app.services.llm_client import LLMClient
from app.services.pdf_ingestion import extract_document
from app.services.project_context_extractor import extract_project_context

from app.review.overrides import ReviewOverrides
from app.review.section_identifiers.architecture import identify_architecture
from app.review.section_identifiers.conclusion import identify_conclusion
from app.review.section_identifiers.literature import identify_literature
from app.review.section_identifiers.methodology import identify_methodology
from app.review.section_identifiers.modules import identify_modules
from app.review.section_identifiers.references import (
    identify_references_section,
    parse_reference_entries,
)
from app.review.section_identifiers.results import identify_results
from app.review.section_registry import (
    SectionContentReport,
    SectionContentStatus,
    SectionEntry,
    SectionKind,
    SectionRegistry,
)
from app.review.section_validation import validate_content

logger = logging.getLogger(__name__)


@dataclass
class SharedDocument:
    pdf_bytes: bytes
    filename: str
    extracted: ExtractedDocument
    registry: SectionRegistry
    references: list[ReferenceEntry] = field(default_factory=list)
    # Populated lazily by Agent 2 AV.
    _diagram_candidates: Optional[list] = field(default=None, repr=False)

    # ── Build ─────────────────────────────────────────────────────────────────

    @classmethod
    def build(
        cls,
        pdf_bytes: bytes,
        filename: str,
        overrides: ReviewOverrides,
        llm_client: LLMClient,
    ) -> "SharedDocument":
        """Single entry point that performs text extraction + section
        identification + context extraction + override merge. Synchronous
        because the underlying services are synchronous; call via
        asyncio.to_thread from the orchestrator."""
        logger.info("SharedDocument.build start: %s", filename)
        doc = extract_document(pdf_bytes, filename)
        project_context = extract_project_context(doc, llm_client=llm_client)

        # Override pre-extracted values with any user-supplied form fields.
        project_context = _merge_overrides(project_context, overrides)

        # Identify content sections.
        literature       = identify_literature(doc, llm_client=llm_client)
        architecture     = identify_architecture(doc)
        modules          = identify_modules(doc)
        methodology      = identify_methodology(doc)
        results          = identify_results(doc)
        conclusion       = identify_conclusion(doc)
        references_ident = identify_references_section(doc)

        # Parse the reference list from the references section (if found).
        refs: list[ReferenceEntry] = []
        if (
            references_ident.status == SectionStatus.FOUND
            and references_ident.section_text
        ):
            refs = parse_reference_entries(references_ident.section_text)

        # Build the registry.
        entries: dict[SectionKind, SectionEntry] = {}

        entries[SectionKind.LITERATURE] = SectionEntry(
            kind=SectionKind.LITERATURE,
            identification=literature,
            content=validate_content(SectionKind.LITERATURE, literature),
        )
        entries[SectionKind.ARCHITECTURE] = SectionEntry(
            kind=SectionKind.ARCHITECTURE,
            identification=architecture,
            content=validate_content(SectionKind.ARCHITECTURE, architecture),
        )
        entries[SectionKind.MODULES] = SectionEntry(
            kind=SectionKind.MODULES,
            identification=modules,
            content=validate_content(SectionKind.MODULES, modules),
        )
        entries[SectionKind.METHODOLOGY] = SectionEntry(
            kind=SectionKind.METHODOLOGY,
            identification=methodology,
            content=validate_content(SectionKind.METHODOLOGY, methodology),
        )
        entries[SectionKind.RESULTS] = SectionEntry(
            kind=SectionKind.RESULTS,
            identification=results,
            content=validate_content(SectionKind.RESULTS, results),
        )
        entries[SectionKind.CONCLUSION] = SectionEntry(
            kind=SectionKind.CONCLUSION,
            identification=conclusion,
            content=validate_content(SectionKind.CONCLUSION, conclusion),
        )
        entries[SectionKind.REFERENCES] = _reference_section_entry(
            references_ident, refs,
        )

        # Context sections — availability derived from ProjectContext.
        entries[SectionKind.TITLE]             = _context_entry(SectionKind.TITLE, project_context.title)
        entries[SectionKind.PROBLEM_STATEMENT] = _context_entry(SectionKind.PROBLEM_STATEMENT, project_context.problem_statement)
        entries[SectionKind.OBJECTIVES]        = _objectives_entry(project_context.objectives)
        entries[SectionKind.PROPOSED_APPROACH] = _context_entry(SectionKind.PROPOSED_APPROACH, project_context.proposed_approach)
        entries[SectionKind.RESEARCH_GAP]      = _context_entry(SectionKind.RESEARCH_GAP, project_context.research_gap)

        registry = SectionRegistry(entries=entries, project_context=project_context)

        logger.info(
            "SharedDocument.build complete: %s (lit=%s arch=%s mod=%s refs=%d)",
            filename,
            registry.content_status(SectionKind.LITERATURE).value,
            registry.content_status(SectionKind.ARCHITECTURE).value,
            registry.content_status(SectionKind.MODULES).value,
            len(refs),
        )
        return cls(
            pdf_bytes=pdf_bytes,
            filename=filename,
            extracted=doc,
            registry=registry,
            references=refs,
        )

    # ── Lazy diagram candidates (Agent 2 AV only) ─────────────────────────────

    def diagram_candidates(self) -> list:
        """Call DiagramDetector.detect_diagrams at most once per review."""
        if self._diagram_candidates is not None:
            return self._diagram_candidates
        # Import locally to keep tests that mock the detector simple.
        from app.services.diagram_detection import DiagramDetector
        detector = DiagramDetector()
        self._diagram_candidates = detector.detect_diagrams(self.extracted, self.pdf_bytes)
        return self._diagram_candidates


# ── Helpers ───────────────────────────────────────────────────────────────────


def _reference_section_entry(
    ident: SectionIdentificationResult, parsed: list[ReferenceEntry],
) -> SectionEntry:
    """References section is 'valid' when both the heading and at least one
    parsed reference are available. Content-validation thresholds are not
    meaningful here — the check is 'can Agent 1 see a numbered list?'."""
    if ident.status == SectionStatus.FOUND and parsed:
        content = SectionContentReport(
            content_status=SectionContentStatus.VALID,
            body_char_count=len((ident.section_text or "").strip()),
            body_word_count=len((ident.section_text or "").split()),
            threshold_used=0,
            note=f"{len(parsed)} reference entries parsed.",
        )
    elif ident.status == SectionStatus.FOUND:
        content = SectionContentReport(
            content_status=SectionContentStatus.SHORT,
            body_char_count=len((ident.section_text or "").strip()),
            body_word_count=len((ident.section_text or "").split()),
            threshold_used=0,
            note="References heading found but no numbered entries parsed.",
        )
    else:
        content = SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=0,
            note="References section not found.",
        )
    return SectionEntry(
        kind=SectionKind.REFERENCES, identification=ident, content=content,
    )


def _context_entry(kind: SectionKind, field_val: ProjectContextField) -> SectionEntry:
    value = (field_val.value or "").strip()
    status = field_val.status
    threshold = 1  # context is "present" if any non-empty value exists.

    if status == ContextFieldStatus.MISSING or not value:
        content = SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=threshold,
            note=f"Context field {kind.value} status={status.value}.",
        )
    else:
        content = SectionContentReport(
            content_status=SectionContentStatus.VALID,
            body_char_count=len(value),
            body_word_count=len(value.split()),
            threshold_used=threshold,
            note=f"Context field {kind.value} status={status.value}.",
        )
    return SectionEntry(kind=kind, identification=None, content=content)


def _objectives_entry(objectives: list[ProjectContextField]) -> SectionEntry:
    present = [o for o in objectives if o.value and o.value.strip()]
    if present:
        joined = " | ".join(o.value for o in present if o.value)
        content = SectionContentReport(
            content_status=SectionContentStatus.VALID,
            body_char_count=len(joined),
            body_word_count=sum(len((o.value or "").split()) for o in present),
            threshold_used=1,
            note=f"{len(present)} objectives present.",
        )
    else:
        content = SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=1,
            note="No objectives present in project context.",
        )
    return SectionEntry(
        kind=SectionKind.OBJECTIVES, identification=None, content=content,
    )


def _merge_overrides(
    context: ProjectContext, overrides: ReviewOverrides,
) -> ProjectContext:
    """Apply user-supplied overrides on top of extracted context."""
    changes: dict = {}

    if overrides.project_title:
        changes["title"] = ProjectContextField(
            value=overrides.project_title.strip(),
            status=ContextFieldStatus.MANUAL,
        )
    if overrides.problem_statement:
        changes["problem_statement"] = ProjectContextField(
            value=overrides.problem_statement.strip(),
            status=ContextFieldStatus.MANUAL,
        )
    if overrides.proposed_approach:
        changes["proposed_approach"] = ProjectContextField(
            value=overrides.proposed_approach.strip(),
            status=ContextFieldStatus.MANUAL,
        )
    if overrides.claimed_research_gap:
        changes["research_gap"] = ProjectContextField(
            value=overrides.claimed_research_gap.strip(),
            status=ContextFieldStatus.MANUAL,
        )
    if overrides.objectives:
        objs = [o.strip() for o in overrides.objectives.splitlines() if o.strip()]
        changes["objectives"] = [
            ProjectContextField(value=o, status=ContextFieldStatus.MANUAL)
            for o in objs
        ]

    if not changes:
        return context
    return context.model_copy(update=changes)
