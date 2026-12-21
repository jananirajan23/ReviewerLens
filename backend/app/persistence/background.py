"""Runs the unchanged Phase 1 orchestrator for stored submissions.

Three adapters apply to these background reviews only: LLM clients that wait
for rate limits, a patient lookup of cited papers, and section detection that
does not depend on page breaks. The Phase 1 endpoints in the same process keep
their original behaviour.
"""
from __future__ import annotations

import contextvars

from app.persistence import llm_pacing, metadata_lookup, sections
from app.review import orchestrator

_active = contextvars.ContextVar("background_review", default=False)


async def run_review(*args):
    llm_pacing.install(_active.get)
    metadata_lookup.install(_active.get)
    sections.install(_active.get)
    token = _active.set(True)
    try:
        return await orchestrator.run_review(*args)
    finally:
        _active.reset(token)
