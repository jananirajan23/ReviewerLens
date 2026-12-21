"""
Per-stage section-requirement configuration (Phase 1B).

Provisional defaults — CHANGE HERE WITHOUT TOUCHING ANY RUNNER OR ORCHESTRATOR.
Pending department confirmation (see docs/PHASE_1B_REPORT.md §"Unresolved
department decisions").

Two orthogonal input categories per agent:

* Execution inputs: required for the pipeline to run at all. Missing
  → status SKIPPED_MISSING_INPUTS, result None, no LLM call.

* Contextual inputs: shape prompt relevance. Missing → agent still runs;
  status is COMPLETED when nothing else degrades it, else PARTIAL; a warning
  is attached per missing contextual field.
"""
from __future__ import annotations

from app.review.section_registry import SectionKind


# ── Agent 1 ───────────────────────────────────────────────────────────────────
#
# Literature + References must be present to execute. Context fields affect
# prompt quality but do not block execution.

AGENT1_EXECUTION_INPUTS: set[SectionKind] = {
    SectionKind.LITERATURE,
    SectionKind.REFERENCES,
}

AGENT1_CONTEXTUAL_INPUTS: set[SectionKind] = {
    SectionKind.TITLE,
    SectionKind.PROBLEM_STATEMENT,
    SectionKind.OBJECTIVES,
    SectionKind.PROPOSED_APPROACH,
    SectionKind.RESEARCH_GAP,
}


# ── Agent 2 — AV (architecture verification) ──────────────────────────────────
#
# AV requires the architecture section/diagram to run.

AGENT2_AV_EXECUTION_INPUTS: set[SectionKind] = {
    SectionKind.ARCHITECTURE,
}

AGENT2_AV_CONTEXTUAL_INPUTS: set[SectionKind] = {
    SectionKind.TITLE,
    SectionKind.PROBLEM_STATEMENT,
    SectionKind.PROPOSED_APPROACH,
}


# ── Agent 2 — MA (module-to-objective alignment) ──────────────────────────────
#
# MA requires both a modules list and objectives to run. It runs independently
# from AV — missing diagram does NOT block MA.

AGENT2_MA_EXECUTION_INPUTS: set[SectionKind] = {
    SectionKind.MODULES,
    SectionKind.OBJECTIVES,
}

AGENT2_MA_CONTEXTUAL_INPUTS: set[SectionKind] = {
    SectionKind.TITLE,
    SectionKind.PROBLEM_STATEMENT,
    SectionKind.PROPOSED_APPROACH,
}
