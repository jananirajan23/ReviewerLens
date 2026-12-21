"""Runs the unchanged Phase 1 orchestrator for stored submissions.

Three adapters apply to these background reviews only: LLM clients that wait
for rate limits, a patient lookup of cited papers, and section detection that
does not depend on page breaks. The Phase 1 endpoints in the same process keep
their original behaviour.
"""
from __future__ import annotations

import contextvars

from app.persistence import architecture_check, llm_pacing, metadata_lookup, sections
from app.review import orchestrator

_active = contextvars.ContextVar("background_review", default=False)
_architecture_only = contextvars.ContextVar("architecture_only", default=False)


async def run_review(*args, architecture_only: bool = False):
    llm_pacing.install(_active.get)
    metadata_lookup.install(_active.get)
    sections.install(_active.get)
    architecture_check.install(_architecture_only.get)
    token = _active.set(True)
    only = _architecture_only.set(architecture_only)
    try:
        result = await orchestrator.run_review(*args)
        # Agent 1 was left out on purpose and does not count as incomplete.
        return result.model_copy(update={"review_aggregate_status": result.agent2.status}) if architecture_only else result
    finally:
        _architecture_only.reset(only)
        _active.reset(token)
