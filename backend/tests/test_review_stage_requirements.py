"""Stage requirement checks — execution vs contextual inputs (Phase 1B)."""
from __future__ import annotations

import pytest

from app.schemas.extraction import (
    ContextFieldStatus,
    ProjectContext,
    ProjectContextField,
    SectionIdentificationResult,
    SectionStatus,
)
from app.review.section_registry import (
    SectionContentReport,
    SectionContentStatus,
    SectionEntry,
    SectionKind,
    SectionRegistry,
)
from app.review.stage_requirements import (
    agent1_inputs,
    agent2_av_inputs,
    agent2_ma_inputs,
)


def _valid_content(kind: SectionKind) -> SectionEntry:
    return SectionEntry(
        kind=kind,
        identification=SectionIdentificationResult(
            status=SectionStatus.FOUND,
            section_text="x" * 500,
            heading_found=kind.value,
            start_page=1,
            end_page=1,
            method_used="deterministic",
        ),
        content=SectionContentReport(
            content_status=SectionContentStatus.VALID,
            body_char_count=500,
            body_word_count=100,
            threshold_used=200,
        ),
    )


def _missing(kind: SectionKind) -> SectionEntry:
    return SectionEntry(
        kind=kind,
        identification=None,
        content=SectionContentReport(
            content_status=SectionContentStatus.NOT_CHECKED,
            body_char_count=0,
            body_word_count=0,
            threshold_used=0,
        ),
    )


def _context(**fields) -> ProjectContext:
    def fld(val):
        return ProjectContextField(
            value=val,
            status=ContextFieldStatus.EXTRACTED if val else ContextFieldStatus.MISSING,
        )
    return ProjectContext(
        title=fld(fields.get("title", "T")),
        problem_statement=fld(fields.get("problem_statement", "P")),
        objectives=[fld(o) for o in fields.get("objectives", ["Obj1"])],
        proposed_approach=fld(fields.get("proposed_approach", "A")),
        research_gap=fld(fields.get("research_gap", "G")),
    )


def _registry_with(entries, context_kwargs=None):
    ctx = _context(**(context_kwargs or {}))
    entry_dict = {e.kind: e for e in entries}
    # Context sections auto-derived — add them as VALID when context is present.
    for ck in (
        SectionKind.TITLE,
        SectionKind.PROBLEM_STATEMENT,
        SectionKind.PROPOSED_APPROACH,
        SectionKind.RESEARCH_GAP,
    ):
        entry_dict.setdefault(ck, _valid_content(ck))
    entry_dict.setdefault(SectionKind.OBJECTIVES, _valid_content(SectionKind.OBJECTIVES))
    return SectionRegistry(entries=entry_dict, project_context=ctx)


class TestAgent1Inputs:
    def test_can_execute_with_literature_and_refs(self):
        reg = _registry_with([
            _valid_content(SectionKind.LITERATURE),
            _valid_content(SectionKind.REFERENCES),
        ])
        avail = agent1_inputs(reg)
        assert avail.can_execute is True
        assert avail.missing_execution == []

    def test_cannot_execute_without_literature(self):
        reg = _registry_with([
            _missing(SectionKind.LITERATURE),
            _valid_content(SectionKind.REFERENCES),
        ])
        avail = agent1_inputs(reg)
        assert avail.can_execute is False
        assert SectionKind.LITERATURE in avail.missing_execution

    def test_cannot_execute_without_references(self):
        reg = _registry_with([
            _valid_content(SectionKind.LITERATURE),
            _missing(SectionKind.REFERENCES),
        ])
        avail = agent1_inputs(reg)
        assert avail.can_execute is False
        assert SectionKind.REFERENCES in avail.missing_execution

    def test_can_execute_even_when_contextual_missing(self):
        reg = _registry_with(
            [_valid_content(SectionKind.LITERATURE), _valid_content(SectionKind.REFERENCES)],
            context_kwargs={"objectives": []},
        )
        # Rebuild OBJECTIVES to be empty.
        empty_objectives = SectionEntry(
            kind=SectionKind.OBJECTIVES,
            identification=None,
            content=SectionContentReport(
                content_status=SectionContentStatus.NOT_CHECKED,
                body_char_count=0, body_word_count=0, threshold_used=0,
            ),
        )
        reg.entries[SectionKind.OBJECTIVES] = empty_objectives
        avail = agent1_inputs(reg)
        assert avail.can_execute is True
        assert SectionKind.OBJECTIVES in avail.missing_contextual


class TestAgent2AvInputs:
    def test_requires_architecture(self):
        reg = _registry_with([_missing(SectionKind.ARCHITECTURE)])
        assert agent2_av_inputs(reg).can_execute is False

    def test_passes_with_architecture(self):
        reg = _registry_with([_valid_content(SectionKind.ARCHITECTURE)])
        assert agent2_av_inputs(reg).can_execute is True


class TestAgent2MaInputs:
    def test_requires_modules_and_objectives(self):
        reg = _registry_with([_valid_content(SectionKind.MODULES)])
        assert agent2_ma_inputs(reg).can_execute is True

    def test_fails_without_modules(self):
        reg = _registry_with([_missing(SectionKind.MODULES)])
        assert agent2_ma_inputs(reg).can_execute is False

    def test_fails_without_objectives(self):
        reg = _registry_with(
            [_valid_content(SectionKind.MODULES)],
        )
        # Replace objectives with empty.
        reg.entries[SectionKind.OBJECTIVES] = SectionEntry(
            kind=SectionKind.OBJECTIVES,
            identification=None,
            content=SectionContentReport(
                content_status=SectionContentStatus.NOT_CHECKED,
                body_char_count=0, body_word_count=0, threshold_used=0,
            ),
        )
        assert agent2_ma_inputs(reg).can_execute is False


class TestIndependence:
    def test_av_runs_without_modules(self):
        reg = _registry_with([
            _valid_content(SectionKind.ARCHITECTURE),
            _missing(SectionKind.MODULES),
        ])
        assert agent2_av_inputs(reg).can_execute is True
        assert agent2_ma_inputs(reg).can_execute is False

    def test_ma_runs_without_architecture(self):
        reg = _registry_with([
            _missing(SectionKind.ARCHITECTURE),
            _valid_content(SectionKind.MODULES),
        ])
        assert agent2_av_inputs(reg).can_execute is False
        assert agent2_ma_inputs(reg).can_execute is True
