"""
Agent-run status enum — ReviewerLens Phase 1B.

Statuses are produced by Agent 1 and Agent 2 (AV / MA) runners. The orchestrator
preserves every individual status and additionally reports an aggregate; the
aggregate never hides an underlying FAILED.
"""
from __future__ import annotations

from enum import Enum


class AgentRunStatus(str, Enum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    NOT_APPLICABLE = "not_applicable"
    NEEDS_MANUAL_VERIFICATION = "needs_manual_verification"
    SKIPPED_MISSING_INPUTS = "skipped_missing_inputs"
    FAILED = "failed"


# Explicit type alias — same enum, named for readability at sub-stage call sites.
# Python does NOT support subclassing an enum that has members, so we alias.
SubStageStatus = AgentRunStatus
