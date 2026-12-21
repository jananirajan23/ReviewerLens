"""
Section content-validation thresholds (Phase 1B).

These are an INPUT-AVAILABILITY heuristic — "does the agent have enough text
to run?" — NOT a judgment of academic quality. Academic-quality evaluation
is out of scope for Phase 1B.

All values are provisional defaults, pending department confirmation. Changing
a threshold is a single-file edit; no runner/orchestrator code changes.
"""
from __future__ import annotations

from app.review.section_registry import SectionKind


# Minimum body character count below which content is deemed insufficient to
# execute an agent. SHORT = present but below threshold.
SECTION_MIN_CHARS: dict[SectionKind, int] = {
    SectionKind.LITERATURE:       400,
    SectionKind.ARCHITECTURE:     100,
    SectionKind.MODULES:          100,
    SectionKind.METHODOLOGY:      200,
    SectionKind.RESULTS:          200,
    SectionKind.CONCLUSION:       100,
}

# Default when a section kind is missing from the table above.
DEFAULT_MIN_CHARS: int = 200
