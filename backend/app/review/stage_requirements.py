"""
Stage-aware section requirement checks (Phase 1B).

The orchestrator calls these functions to decide whether each agent / sub-stage
can execute. Logic lives here; data lives in stage_requirements_config.py.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.review.section_registry import SectionKind, SectionRegistry
from app.review.stage_requirements_config import (
    AGENT1_CONTEXTUAL_INPUTS,
    AGENT1_EXECUTION_INPUTS,
    AGENT2_AV_CONTEXTUAL_INPUTS,
    AGENT2_AV_EXECUTION_INPUTS,
    AGENT2_MA_CONTEXTUAL_INPUTS,
    AGENT2_MA_EXECUTION_INPUTS,
)


@dataclass
class InputAvailability:
    """Report on whether an agent/sub-stage's inputs are available."""
    can_execute: bool
    missing_execution: list[SectionKind]
    missing_contextual: list[SectionKind]

    def has_any_contextual_missing(self) -> bool:
        return bool(self.missing_contextual)


def _missing(registry: SectionRegistry, kinds: set[SectionKind]) -> list[SectionKind]:
    out: list[SectionKind] = []
    for kind in kinds:
        if not registry.is_content_valid(kind):
            out.append(kind)
    return out


def agent1_inputs(registry: SectionRegistry) -> InputAvailability:
    missing_exec = _missing(registry, AGENT1_EXECUTION_INPUTS)
    missing_ctx  = _missing(registry, AGENT1_CONTEXTUAL_INPUTS)
    return InputAvailability(
        can_execute=not missing_exec,
        missing_execution=missing_exec,
        missing_contextual=missing_ctx,
    )


def agent2_av_inputs(registry: SectionRegistry) -> InputAvailability:
    missing_exec = _missing(registry, AGENT2_AV_EXECUTION_INPUTS)
    missing_ctx  = _missing(registry, AGENT2_AV_CONTEXTUAL_INPUTS)
    return InputAvailability(
        can_execute=not missing_exec,
        missing_execution=missing_exec,
        missing_contextual=missing_ctx,
    )


def agent2_ma_inputs(registry: SectionRegistry) -> InputAvailability:
    missing_exec = _missing(registry, AGENT2_MA_EXECUTION_INPUTS)
    missing_ctx  = _missing(registry, AGENT2_MA_CONTEXTUAL_INPUTS)
    return InputAvailability(
        can_execute=not missing_exec,
        missing_execution=missing_exec,
        missing_contextual=missing_ctx,
    )
