"""The architecture check: diagrams, and modules against their components.

An upload on the Architecture page runs only this. Agent 2's diagram
verification is the Phase 1 code. Module alignment then asks, for every
component found in the diagram, which of the report's modules implements it;
Phase 1 compares modules with the project objectives instead. The answer uses
the same ``ModuleAlignmentResult``, with components in place of objectives,
and is recognised by ``COMPONENT_BASIS`` in the outcome's reason.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable

from app.persistence.sections import split_sections
from app.review import agent2_runner, orchestrator
from app.review.aggregation import aggregate_statuses
from app.review.run_status import AgentRunStatus as S
from app.review.section_registry import SectionKind
from app.schemas.review import Agent1RunOutcome, Agent2AvPayload, Agent2RunOutcome, Agent2SubStageOutcome
from app.services.llm_client import LLMClientError

logger = logging.getLogger(__name__)

VERSION = "architecture.v1"  # review_runs.orchestrator_version of these runs
NOT_REQUESTED = "Not part of the architecture check."
COMPONENT_BASIS = "Modules were compared with the components in the architecture diagram."
NO_COMPONENTS = "No architecture components could be read from the diagrams."

_SYSTEM = (
    "You review final-year project reports. You are given the components of a system "
    "architecture diagram and the report's software modules. For every component decide "
    "whether the modules cover it. Use only the text you are given; do not invent modules. "
    "Return ONLY valid JSON.\n"
    "support_level: strong = a module clearly implements the component; moderate = a module "
    "covers part of it; weak = only a loose connection; none = no module covers it."
)


def diagram_components(payload: Agent2AvPayload | dict | None) -> list[str]:
    """Names of the components the diagrams show, in reading order."""
    analyses = payload.get("diagram_analyses") if isinstance(payload, dict) else getattr(payload, "diagram_analyses", None)
    names: dict[str, str] = {}
    for analysis in analyses or []:
        check = analysis.get("verification") or {}
        labels = {c.get("id"): c.get("raw_text") for c in (analysis.get("evidence") or {}).get("components") or []}
        found = [m.get("paper_name") for m in check.get("matched_components") or [] if m.get("diagram_component")]
        for item in check.get("potentially_extra") or []:
            name = next((item[k] for k in ("text", "component", "name") if item.get(k)), None) if isinstance(item, dict) else item
            found.append(labels.get(name) or name)
        for name in found:
            name = " ".join(str(name or "").split())
            if any(ch.isalpha() for ch in name):
                names.setdefault(name.casefold(), name)
    return list(names.values())


def _mapping_text(shared) -> str:
    """What the report itself says about components and their modules."""
    try:
        sections = split_sections(shared.extracted, shared.pdf_bytes)
    except Exception:  # noqa: BLE001 - optional context
        return ""
    chosen = [s for s in sections if any(
        word in " ".join(s.headings).lower() for word in ("mapping", "component", "traceability"))]
    return "\n".join(" ".join([*s.headings, *s.lines]) for s in chosen)[:3000]


def _align(shared, client, components: list[str], modules: list[str]) -> Agent2SubStageOutcome:
    def numbered(items):
        return "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))
    title = (shared.registry.project_context.title.value or "").strip() or "Untitled Project"
    context = _mapping_text(shared)
    try:
        raw = client.chat_json(system_prompt=_SYSTEM, user_prompt=(
            f"Project: {title}\n\nArchitecture components:\n{numbered(components)}\n\n"
            f"Modules:\n{numbered(modules)}\n\n"
            + (f"From the report:\n{context}\n\n" if context else "")
            + 'Return {"alignments": [{"component_index": 1, "support_level": "strong|moderate|weak|none", '
              '"supporting_modules": [module numbers], "reasoning": "one or two sentences"}], '
              '"unmatched_modules": [numbers of modules that belong to no component]}. '
              "Include every component exactly once."))
    except LLMClientError as error:
        return Agent2SubStageOutcome(name="MA", status=S.FAILED, reason=f"LLM error during MA: {error}")
    alignments = [{**a, "objective_index": a.get("component_index"), "objective_text": None}
                  for a in raw.get("alignments") or [] if isinstance(a, dict)]
    result = agent2_runner._parse_ma_response({**raw, "alignments": alignments}, title, components, modules)
    result.analysis_warnings = [w.replace("Objective ", "Component ") for w in result.analysis_warnings]
    return Agent2SubStageOutcome(
        name="MA", status=S.PARTIAL if result.analysis_warnings else S.COMPLETED,
        reason=COMPONENT_BASIS, ma_result=result, warnings=list(result.analysis_warnings))


async def _check(shared, av_client, ma_client) -> Agent2RunOutcome:
    # The upload is explicitly an architecture check, so a missing
    # "System Architecture" heading does not stop the diagrams being read.
    [av] = await asyncio.gather(
        asyncio.to_thread(agent2_runner._av_sync_pipeline, shared, av_client), return_exceptions=True)
    av = agent2_runner._coerce_sub_outcome(av, "AV")
    components = diagram_components(av.av_result)
    modules = agent2_runner._parse_module_list(shared.registry.text(SectionKind.MODULES) or "")
    if not modules:
        ma = Agent2SubStageOutcome(name="MA", status=S.SKIPPED_MISSING_INPUTS, reason="Missing execution inputs: modules")
    elif not components:
        ma = Agent2SubStageOutcome(name="MA", status=S.SKIPPED_MISSING_INPUTS, reason=NO_COMPONENTS)
    else:
        [ma] = await asyncio.gather(
            asyncio.to_thread(_align, shared, ma_client, components, modules), return_exceptions=True)
        ma = agent2_runner._coerce_sub_outcome(ma, "MA")
    return Agent2RunOutcome(status=aggregate_statuses([av.status, ma.status]), av=av, ma=ma,
                            warnings=[*av.warnings, *ma.warnings])


_is_active: Callable[[], bool] = lambda: False


def install(active: Callable[[], bool]) -> None:
    """Run only this check whenever ``active()``."""
    global _is_active
    _is_active = active
    agent1, agent2 = orchestrator.run_agent1, orchestrator.run_agent2
    if getattr(agent2, "_checks_architecture", False):
        return

    async def run_agent1(shared, stage, *args):
        if _is_active():
            return Agent1RunOutcome(status=S.SKIPPED_MISSING_INPUTS, reason=NOT_REQUESTED)
        return await agent1(shared, stage, *args)

    async def run_agent2(shared, stage, av_client, ma_client):
        if _is_active():
            return await _check(shared, av_client, ma_client)
        return await agent2(shared, stage, av_client, ma_client)
    run_agent2._checks_architecture = True
    orchestrator.run_agent1, orchestrator.run_agent2 = run_agent1, run_agent2
