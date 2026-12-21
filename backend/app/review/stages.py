"""
Review stage enum — ReviewerLens Phase 1B.

The applicability of each agent at each stage is HARD-CODED here (not
department-configurable) per the agreed design:

    Stage   Agent 1          Agent 2 AV          Agent 2 MA
    R0      Applicable       NOT_APPLICABLE      NOT_APPLICABLE
    R1      Applicable       Applicable          Applicable
    R2      Applicable       Applicable          Applicable
    FINAL   Applicable       Applicable          Applicable

Section-level requirements live in stage_requirements_config.py and
ARE department-configurable. Agent applicability is not.
"""
from __future__ import annotations

from enum import Enum


class ReviewStage(str, Enum):
    R0 = "R0"
    R1 = "R1"
    R2 = "R2"
    FINAL = "FINAL"


def is_agent1_applicable(stage: ReviewStage) -> bool:
    """Agent 1 is applicable at every stage."""
    return stage in (
        ReviewStage.R0,
        ReviewStage.R1,
        ReviewStage.R2,
        ReviewStage.FINAL,
    )


def is_agent2_applicable(stage: ReviewStage) -> bool:
    """Agent 2 (both AV and MA sub-stages) is applicable at R1 onwards."""
    return stage in (ReviewStage.R1, ReviewStage.R2, ReviewStage.FINAL)
