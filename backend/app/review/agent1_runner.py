"""
Agent 1 runner — ReviewerLens Phase 1B.

Thin adapter over the existing literature pipeline. Does not modify any
service. Translates stage + registry into an Agent1RunOutcome.

Executes the synchronous pipeline on a worker thread via asyncio.to_thread
so the event loop stays free.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from app.agents.agent1_literature import run_literature_analysis
from app.schemas.extraction import ContextFieldStatus, ProjectContext
from app.schemas.literature import LiteratureAnalysisInput, ReferenceEntry
from app.services.llm_client import LLMClient
from app.services.metadata_service import MetadataProvider

from app.review.preview_adapters import to_agent1_preview
from app.review.run_status import AgentRunStatus
from app.review.shared_document import SharedDocument
from app.review.stage_requirements import agent1_inputs
from app.review.stages import ReviewStage, is_agent1_applicable
from app.schemas.review import Agent1RunOutcome

logger = logging.getLogger(__name__)


async def run_agent1(
    shared: SharedDocument,
    stage: ReviewStage,
    llm_client: LLMClient,
    metadata_provider: Optional[MetadataProvider] = None,
) -> Agent1RunOutcome:
    """Async wrapper — stage gate, input check, then offload sync pipeline."""
    # 1. Stage applicability is hard-coded policy.
    if not is_agent1_applicable(stage):
        return Agent1RunOutcome(
            status=AgentRunStatus.NOT_APPLICABLE,
            reason=f"Agent 1 is not applicable at {stage.value}.",
        )

    # 2. Input availability is configurable.
    availability = agent1_inputs(shared.registry)
    if not availability.can_execute:
        missing = ", ".join(k.value for k in availability.missing_execution)
        return Agent1RunOutcome(
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason=f"Missing execution inputs: {missing}",
        )

    # 3. Build the analysis input from the shared registry.
    try:
        analysis_input = _build_analysis_input(shared)
    except _CannotBuildInput as exc:
        return Agent1RunOutcome(
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason=str(exc),
        )

    contextual_warnings = _contextual_warnings(shared, availability)

    # 4. Offload the synchronous pipeline.
    try:
        result = await asyncio.to_thread(
            run_literature_analysis,
            analysis_input,
            llm_client,
            metadata_provider,
        )
    except Exception as exc:  # defense-in-depth — run_literature_analysis
        # catches its own stage errors, so this path is only hit if the
        # orchestrator shape changes unexpectedly.
        logger.exception("Agent 1 pipeline raised: %s", exc)
        return Agent1RunOutcome(
            status=AgentRunStatus.FAILED,
            reason=f"{type(exc).__name__}: {exc}",
            warnings=contextual_warnings,
        )

    preview = to_agent1_preview(result)
    status = _status_for_outcome(
        result.analysis_warnings, contextual_warnings,
    )
    warnings = list(result.analysis_warnings) + contextual_warnings
    return Agent1RunOutcome(
        status=status,
        result=preview,
        reason=None,
        warnings=warnings,
    )


# ── Helpers ───────────────────────────────────────────────────────────────────


class _CannotBuildInput(Exception):
    """Raised when we cannot build a valid LiteratureAnalysisInput even though
    the execution-inputs check passed — e.g. literature body is extremely
    short or there are literally zero parsed references."""


def _build_analysis_input(shared: SharedDocument) -> LiteratureAnalysisInput:
    context = shared.registry.project_context
    literature_text = _literature_text_or_empty(shared)
    if not literature_text or len(literature_text) < 10:
        raise _CannotBuildInput("Literature survey text is too short.")

    if not shared.references:
        raise _CannotBuildInput("No references parsed from the document.")

    title = _context_value(context.title, default="Untitled Project")
    problem = _context_value(context.problem_statement, default=_PLACEHOLDER_PROBLEM)
    approach = _context_value(context.proposed_approach, default=_PLACEHOLDER_APPROACH)
    gap = _context_value(context.research_gap, default=None)
    objectives = [
        (o.value or "").strip()
        for o in context.objectives
        if o.value and o.value.strip()
    ]
    if not objectives:
        objectives = [_PLACEHOLDER_OBJECTIVE]

    return LiteratureAnalysisInput(
        project_title=title,
        problem_statement=problem,
        objectives=objectives,
        proposed_approach=approach,
        literature_survey=literature_text,
        claimed_research_gap=gap,
        references=shared.references,
    )


def _literature_text_or_empty(shared: SharedDocument) -> str:
    entry = shared.registry.find(_lit_kind())
    if entry is None or entry.identification is None:
        return ""
    return (entry.identification.section_text or "").strip()


def _lit_kind():
    # Local import to avoid cycles.
    from app.review.section_registry import SectionKind
    return SectionKind.LITERATURE


def _context_value(field, default):
    val = (field.value or "").strip() if field and field.value else ""
    return val if val else default


def _contextual_warnings(shared: SharedDocument, availability) -> list[str]:
    """One warning per missing contextual input. Keeps warnings deterministic."""
    out: list[str] = []
    for kind in sorted(availability.missing_contextual, key=lambda k: k.value):
        out.append(f"Contextual input missing: {kind.value}")
    return out


def _status_for_outcome(
    analysis_warnings: list[str], contextual_warnings: list[str]
) -> AgentRunStatus:
    """COMPLETED when nothing degraded; PARTIAL when contextual gaps or
    non-fatal pipeline warnings are present."""
    if contextual_warnings:
        return AgentRunStatus.PARTIAL
    if analysis_warnings:
        return AgentRunStatus.PARTIAL
    return AgentRunStatus.COMPLETED


_PLACEHOLDER_PROBLEM = (
    "Problem statement not provided by the document. "
    "Analysis proceeds with limited project context."
)
_PLACEHOLDER_APPROACH = (
    "Proposed approach not provided by the document. "
    "Analysis proceeds with limited project context."
)
_PLACEHOLDER_OBJECTIVE = (
    "Objective not provided by the document."
)
