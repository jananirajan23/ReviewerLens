"""Stage applicability + status aggregation (Phase 1B)."""
from __future__ import annotations

import pytest

from app.review.aggregation import aggregate_statuses
from app.review.run_status import AgentRunStatus
from app.review.stages import (
    ReviewStage,
    is_agent1_applicable,
    is_agent2_applicable,
)


class TestStageApplicability:
    def test_r0_matrix(self):
        assert is_agent1_applicable(ReviewStage.R0) is True
        assert is_agent2_applicable(ReviewStage.R0) is False

    def test_r1_matrix(self):
        assert is_agent1_applicable(ReviewStage.R1) is True
        assert is_agent2_applicable(ReviewStage.R1) is True

    def test_r2_matrix(self):
        assert is_agent1_applicable(ReviewStage.R2) is True
        assert is_agent2_applicable(ReviewStage.R2) is True

    def test_final_matrix(self):
        assert is_agent1_applicable(ReviewStage.FINAL) is True
        assert is_agent2_applicable(ReviewStage.FINAL) is True


C = AgentRunStatus.COMPLETED
P = AgentRunStatus.PARTIAL
N = AgentRunStatus.NOT_APPLICABLE
M = AgentRunStatus.NEEDS_MANUAL_VERIFICATION
S = AgentRunStatus.SKIPPED_MISSING_INPUTS
F = AgentRunStatus.FAILED


class TestAggregation:
    @pytest.mark.parametrize("statuses,expected", [
        ([N, N],         N),
        ([N, C],         C),
        ([C, N],         C),
        ([C, C],         C),
        ([C, P],         P),
        ([P, C],         P),
        ([C, S],         P),
        ([C, F],         P),
        ([S, S],         S),
        ([S, F],         F),
        ([F, F],         F),
        ([M, P],         M),
        ([N, F],         F),
        ([N, S],         S),
        ([P, P],         P),
    ])
    def test_pair(self, statuses, expected):
        assert aggregate_statuses(statuses) == expected

    def test_three_input_all_na(self):
        assert aggregate_statuses([N, N, N]) == N

    def test_three_input_mixed_with_failed(self):
        assert aggregate_statuses([C, C, F]) == P

    def test_three_input_all_skipped(self):
        assert aggregate_statuses([S, S, S]) == S

    def test_aggregate_never_hides_failed_single(self):
        # Even when combined with NOT_APPLICABLE, FAILED is preserved.
        assert aggregate_statuses([N, F]) == F
        assert aggregate_statuses([F, N, N]) == F

    def test_aggregate_promotes_to_partial_not_hides(self):
        # Mixing a COMPLETED with a FAILED yields PARTIAL (not COMPLETED).
        assert aggregate_statuses([C, F]) == P
