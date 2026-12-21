"""
Combined result builder — Phase 1B.

Assembles CombinedReviewResult from the two agent outcomes and the
SharedDocument's registry. Preserves every individual status; the aggregate
never hides a FAILED.
"""
from __future__ import annotations

from typing import Iterable

from app.review.aggregation import aggregate_statuses
from app.review.run_status import AgentRunStatus
from app.review.section_registry import (
    SectionContentStatus,
    SectionKind,
    SectionRegistry,
)
from app.review.shared_document import SharedDocument
from app.review.stages import ReviewStage
from app.schemas.review import (
    Agent1RunOutcome,
    Agent2RunOutcome,
    CombinedReviewResult,
    SectionSummaryEntry,
)
from app.schemas.extraction import SectionStatus


def build_combined_result(
    stage: ReviewStage,
    filename: str,
    shared: SharedDocument,
    agent1: Agent1RunOutcome,
    agent2: Agent2RunOutcome,
) -> CombinedReviewResult:
    summary = _section_summary(shared.registry)
    aggregate = aggregate_statuses([agent1.status, agent2.status])
    warnings = list(_processing_warnings(agent1, agent2))
    return CombinedReviewResult(
        stage=stage,
        filename=filename,
        agent1=agent1,
        agent2=agent2,
        review_aggregate_status=aggregate,
        section_registry_summary=summary,
        processing_warnings=warnings,
    )


def _section_summary(registry: SectionRegistry) -> list[SectionSummaryEntry]:
    out: list[SectionSummaryEntry] = []
    for kind in SectionKind:
        entry = registry.find(kind)
        if entry is None:
            continue
        ident = entry.identification
        out.append(
            SectionSummaryEntry(
                kind=kind,
                identification_status=(
                    ident.status if ident is not None else SectionStatus.NOT_FOUND
                ),
                content_status=entry.content.content_status,
                heading_found=ident.heading_found if ident is not None else None,
                start_page=ident.start_page if ident is not None else None,
                end_page=ident.end_page if ident is not None else None,
                body_char_count=entry.content.body_char_count,
                body_word_count=entry.content.body_word_count,
                note=entry.content.note,
            )
        )
    return out


def _processing_warnings(
    agent1: Agent1RunOutcome, agent2: Agent2RunOutcome,
) -> Iterable[str]:
    # Surface any FAILED status at the top level by name, so a client that
    # ignores nested statuses still sees it.
    if agent1.status == AgentRunStatus.FAILED:
        yield f"Agent 1 FAILED: {agent1.reason or 'unknown reason'}"
    if agent2.av.status == AgentRunStatus.FAILED:
        yield f"Agent 2 AV FAILED: {agent2.av.reason or 'unknown reason'}"
    if agent2.ma.status == AgentRunStatus.FAILED:
        yield f"Agent 2 MA FAILED: {agent2.ma.reason or 'unknown reason'}"

    # Non-fatal transitions worth flagging.
    if agent1.status == AgentRunStatus.SKIPPED_MISSING_INPUTS:
        yield f"Agent 1 skipped: {agent1.reason or 'missing inputs'}"
    if agent2.av.status == AgentRunStatus.SKIPPED_MISSING_INPUTS:
        yield f"Agent 2 AV skipped: {agent2.av.reason or 'missing inputs'}"
    if agent2.ma.status == AgentRunStatus.SKIPPED_MISSING_INPUTS:
        yield f"Agent 2 MA skipped: {agent2.ma.reason or 'missing inputs'}"
