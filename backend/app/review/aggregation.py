"""
Status aggregation — ReviewerLens Phase 1B.

Explicit-priority function used for Agent 2 (AV + MA) and for the review-level
(Agent 1 + Agent 2) aggregate. NOT_APPLICABLE is handled separately from the
severity ordering so that "not applicable" never masks a real failure.
"""
from __future__ import annotations

from typing import Iterable

from app.review.run_status import AgentRunStatus

# Lower = better outcome. NOT_APPLICABLE is NOT in this table.
_SEVERITY: dict[AgentRunStatus, int] = {
    AgentRunStatus.COMPLETED:                 0,
    AgentRunStatus.PARTIAL:                   1,
    AgentRunStatus.NEEDS_MANUAL_VERIFICATION: 2,
    AgentRunStatus.SKIPPED_MISSING_INPUTS:    3,
    AgentRunStatus.FAILED:                    4,
}


def aggregate_statuses(statuses: Iterable[AgentRunStatus]) -> AgentRunStatus:
    """Aggregate several sub-stage statuses into one.

    Rules
    -----
    1. If every input is NOT_APPLICABLE → NOT_APPLICABLE.
    2. Ignore NOT_APPLICABLE inputs for the remaining rules.
    3. If every remaining input is COMPLETED → COMPLETED.
    4. If at least one remaining input is COMPLETED AND at least one is not
       → PARTIAL.
    5. Otherwise, return the input with the highest severity
       (FAILED > SKIPPED > NEEDS_MANUAL > PARTIAL).

    This function never returns NOT_APPLICABLE unless every input is
    NOT_APPLICABLE, and it never collapses a FAILED into something softer
    when combined with a NOT_APPLICABLE (rule 2 strips NA; the FAILED remains).
    """
    inputs = list(statuses)
    non_na = [s for s in inputs if s != AgentRunStatus.NOT_APPLICABLE]
    if not non_na:
        return AgentRunStatus.NOT_APPLICABLE
    if all(s == AgentRunStatus.COMPLETED for s in non_na):
        return AgentRunStatus.COMPLETED
    if any(s == AgentRunStatus.COMPLETED for s in non_na):
        return AgentRunStatus.PARTIAL
    return max(non_na, key=lambda s: _SEVERITY[s])
