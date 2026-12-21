"""
Agent 2 runner — Phase 1B.

Two independent sub-stages:

    AV  — Architecture Verification. Uses existing Agent 2 pipeline
          (DiagramDetector, ArchitectureExtractor, EvidenceBuilder,
          ArchitectureVerifier).
    MA  — Module Alignment. NEW code that maps proposed modules to
          project objectives via one LLM call (module_alignment_prompts).

Independence is explicit: each sub-stage is scheduled on its own worker
thread via asyncio.to_thread; one failing does not prevent the other.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Any

from app.schemas.architecture import (
    DiagramAnalysis,
    DiagramDetectionStatus,
    VerificationStatus,
)
from app.schemas.literature import SupportLevel
from app.services.architecture_evidence import EvidenceBuilder
from app.services.architecture_extraction import ArchitectureExtractor
from app.services.architecture_ocr import ArchitectureOCRError
from app.services.architecture_verification import ArchitectureVerifier
from app.services.diagram_detection import DiagramDetectionError, DiagramDetector
from app.services.llm_client import LLMClient, LLMClientError

from app.agents.prompts.module_alignment_prompts import (
    MODULE_ALIGNMENT_SYSTEM,
    module_alignment_user,
)

from app.review.aggregation import aggregate_statuses
from app.review.run_status import AgentRunStatus
from app.review.section_registry import SectionKind
from app.review.shared_document import SharedDocument
from app.review.stage_requirements import agent2_av_inputs, agent2_ma_inputs
from app.review.stages import ReviewStage, is_agent2_applicable
from app.schemas.review import (
    Agent2AvPayload,
    Agent2RunOutcome,
    Agent2SubStageOutcome,
    ModuleAlignmentItem,
    ModuleAlignmentResult,
)

logger = logging.getLogger(__name__)


TESSERACT_CMD = os.environ.get(
    "TESSERACT_CMD",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
)


# ── Entry point ───────────────────────────────────────────────────────────────


async def run_agent2(
    shared: SharedDocument,
    stage: ReviewStage,
    av_client: LLMClient,
    ma_client: LLMClient,
) -> Agent2RunOutcome:
    """Run AV and MA independently. Each sub-stage catches its own
    exceptions and converts them to a FAILED outcome."""
    if not is_agent2_applicable(stage):
        na = AgentRunStatus.NOT_APPLICABLE
        return Agent2RunOutcome(
            status=na,
            av=Agent2SubStageOutcome(
                name="AV", status=na,
                reason=f"Agent 2 AV is not applicable at {stage.value}.",
            ),
            ma=Agent2SubStageOutcome(
                name="MA", status=na,
                reason=f"Agent 2 MA is not applicable at {stage.value}.",
            ),
            warnings=[],
        )

    # Schedule both sub-stages. return_exceptions=True keeps one failing from
    # preventing the other from completing.
    av_result, ma_result = await asyncio.gather(
        _run_av(shared, av_client),
        _run_ma(shared, ma_client),
        return_exceptions=True,
    )
    av_out = _coerce_sub_outcome(av_result, "AV")
    ma_out = _coerce_sub_outcome(ma_result, "MA")
    agg = aggregate_statuses([av_out.status, ma_out.status])
    warnings = list(av_out.warnings) + list(ma_out.warnings)
    return Agent2RunOutcome(status=agg, av=av_out, ma=ma_out, warnings=warnings)


# ── AV ────────────────────────────────────────────────────────────────────────


async def _run_av(
    shared: SharedDocument,
    llm_client: LLMClient,
) -> Agent2SubStageOutcome:
    availability = agent2_av_inputs(shared.registry)
    if not availability.can_execute:
        missing = ", ".join(k.value for k in availability.missing_execution)
        return Agent2SubStageOutcome(
            name="AV",
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason=f"Missing execution inputs: {missing}",
        )

    try:
        return await asyncio.to_thread(_av_sync_pipeline, shared, llm_client)
    except Exception as exc:
        logger.exception("Agent 2 AV raised: %s", exc)
        return Agent2SubStageOutcome(
            name="AV",
            status=AgentRunStatus.FAILED,
            reason=f"{type(exc).__name__}: {exc}",
        )


def _av_sync_pipeline(
    shared: SharedDocument,
    llm_client: LLMClient,
) -> Agent2SubStageOutcome:
    """Synchronous AV pipeline — identical to the existing Agent 2 endpoint,
    but runs through our shared document and returns a sub-stage outcome
    rather than an HTTPException."""
    warnings: list[str] = []

    # 1. Diagram detection (cached in SharedDocument — one call per review).
    try:
        candidates = shared.diagram_candidates()
    except DiagramDetectionError as exc:
        return Agent2SubStageOutcome(
            name="AV",
            status=AgentRunStatus.FAILED,
            reason=f"Diagram detection failed: {exc}",
        )

    architecture_diagrams = [
        c for c in candidates
        if c.detection_status == DiagramDetectionStatus.ARCHITECTURE
    ]

    if not architecture_diagrams:
        warnings.append(
            "No architecture diagrams were confidently identified in this PDF."
        )
        payload = Agent2AvPayload(
            diagrams_detected=0,
            diagram_analyses=[],
            pipeline_warnings=warnings,
            processing_summary={
                "total_candidates": len(candidates),
                "architecture_diagrams": 0,
                "uncertain_candidates": len([
                    c for c in candidates
                    if c.detection_status == DiagramDetectionStatus.UNCERTAIN
                ]),
            },
        )
        # Treat "no diagrams" as SKIPPED_MISSING_INPUTS at the AV sub-stage
        # (the stage was applicable; we checked; the diagram just isn't there).
        return Agent2SubStageOutcome(
            name="AV",
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason=(
                "No architecture diagrams were confidently identified; "
                "AV cannot proceed."
            ),
            warnings=warnings,
            av_result=payload,
        )

    # 2. Initialise OCR / evidence builder / verifier.
    try:
        extractor = ArchitectureExtractor(tesseract_cmd=TESSERACT_CMD)
    except ArchitectureOCRError as exc:
        return Agent2SubStageOutcome(
            name="AV",
            status=AgentRunStatus.FAILED,
            reason=f"OCR unavailable: {exc}",
            warnings=warnings,
        )

    evidence_builder = EvidenceBuilder()
    verifier = ArchitectureVerifier(llm_client=llm_client)

    # 3. Per-diagram: extract image → OCR/CV → build evidence → verify.
    diagram_analyses: list[dict[str, Any]] = []
    detector = DiagramDetector()  # only used for extract_diagram_image
    paper_text = shared.extracted.extracted_text
    saw_llm_error = False

    for candidate in architecture_diagrams:
        try:
            np_image = detector.extract_diagram_image(
                shared.pdf_bytes, candidate,
            )
        except Exception as exc:
            logger.warning("Diagram image extraction failed on page %s: %s",
                           candidate.page, exc)
            continue

        if np_image is None:
            logger.warning(
                "Diagram image extraction returned no image on page %s",
                candidate.page,
            )
            continue

        try:
            import numpy as np
            if not isinstance(np_image, np.ndarray):
                raise TypeError(
                    f"extract_diagram_image returned {type(np_image).__name__}, "
                    "expected numpy.ndarray"
                )
            if np_image.size == 0:
                raise ValueError("extracted image is empty")
            if np_image.ndim == 2:
                np_image = np.stack([np_image] * 3, axis=-1)
            elif np_image.ndim == 3 and np_image.shape[2] == 4:
                np_image = np_image[:, :, :3]
            elif np_image.ndim != 3 or np_image.shape[2] != 3:
                raise ValueError(
                    f"unexpected image shape {np_image.shape}"
                )
        except Exception as exc:
            logger.warning("Diagram image normalisation failed on page %s: %s",
                           candidate.page, exc)
            continue

        components, connections = extractor.extract(np_image, page=candidate.page)
        evidence = evidence_builder.build_evidence(
            components=components,
            connections=connections,
            page=candidate.page,
            image_width=int(np_image.shape[1]),
            image_height=int(np_image.shape[0]),
        )
        verification = verifier.verify(
            evidence=evidence,
            paper_text=paper_text,
            diagram_caption=candidate.caption,
        )
        if verification.status == VerificationStatus.LLM_ERROR:
            saw_llm_error = True

        diagram_analyses.append(
            DiagramAnalysis(
                diagram_candidate=candidate,
                image_base64=None,  # frontend can request separately if needed
                evidence=evidence,
                verification=verification,
                analysis_warnings=[],
            ).model_dump()
        )

    payload = Agent2AvPayload(
        diagrams_detected=len(architecture_diagrams),
        diagram_analyses=diagram_analyses,
        pipeline_warnings=warnings,
        processing_summary={
            "total_candidates": len(candidates),
            "architecture_diagrams": len(architecture_diagrams),
            "uncertain_candidates": len([
                c for c in candidates
                if c.detection_status == DiagramDetectionStatus.UNCERTAIN
            ]),
        },
    )

    if not diagram_analyses:
        # We had architecture candidates but every one failed image extraction.
        return Agent2SubStageOutcome(
            name="AV",
            status=AgentRunStatus.FAILED,
            reason="All detected architecture diagrams failed image extraction.",
            warnings=warnings,
            av_result=payload,
        )

    status = AgentRunStatus.PARTIAL if saw_llm_error else AgentRunStatus.COMPLETED
    return Agent2SubStageOutcome(
        name="AV",
        status=status,
        warnings=warnings,
        av_result=payload,
    )


# ── MA ────────────────────────────────────────────────────────────────────────


async def _run_ma(
    shared: SharedDocument,
    llm_client: LLMClient,
) -> Agent2SubStageOutcome:
    availability = agent2_ma_inputs(shared.registry)
    if not availability.can_execute:
        missing = ", ".join(k.value for k in availability.missing_execution)
        return Agent2SubStageOutcome(
            name="MA",
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason=f"Missing execution inputs: {missing}",
        )

    modules = _parse_module_list(
        shared.registry.text(SectionKind.MODULES) or ""
    )
    objectives = [
        (o.value or "").strip()
        for o in shared.registry.project_context.objectives
        if o.value and o.value.strip()
    ]
    if not modules:
        return Agent2SubStageOutcome(
            name="MA",
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason="Modules section present but no module list items parsed.",
        )
    if not objectives:
        return Agent2SubStageOutcome(
            name="MA",
            status=AgentRunStatus.SKIPPED_MISSING_INPUTS,
            reason="No objectives available for module alignment.",
        )

    try:
        return await asyncio.to_thread(
            _ma_sync_pipeline, shared, llm_client, modules, objectives,
        )
    except Exception as exc:
        logger.exception("Agent 2 MA raised: %s", exc)
        return Agent2SubStageOutcome(
            name="MA",
            status=AgentRunStatus.FAILED,
            reason=f"{type(exc).__name__}: {exc}",
        )


def _ma_sync_pipeline(
    shared: SharedDocument,
    llm_client: LLMClient,
    modules: list[str],
    objectives: list[str],
) -> Agent2SubStageOutcome:
    context = shared.registry.project_context
    title = (context.title.value or "").strip() or "Untitled Project"
    ps = (context.problem_statement.value or "").strip() or None
    pa = (context.proposed_approach.value or "").strip() or None

    try:
        raw = llm_client.chat_json(
            system_prompt=MODULE_ALIGNMENT_SYSTEM,
            user_prompt=module_alignment_user(
                project_title=title,
                objectives=objectives,
                modules=modules,
                problem_statement=ps,
                proposed_approach=pa,
            ),
        )
    except LLMClientError as exc:
        return Agent2SubStageOutcome(
            name="MA",
            status=AgentRunStatus.FAILED,
            reason=f"LLM error during MA: {exc}",
        )

    result = _parse_ma_response(raw, title, objectives, modules)
    status = (
        AgentRunStatus.COMPLETED
        if not result.analysis_warnings
        else AgentRunStatus.PARTIAL
    )
    return Agent2SubStageOutcome(
        name="MA",
        status=status,
        ma_result=result,
        warnings=list(result.analysis_warnings),
    )


# ── Parsing helpers ───────────────────────────────────────────────────────────


_MODULE_LINE_RE = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+)?)[\.\)]|M\d+[\.\)]?|[-*•])\s+(?P<body>.+)$"
)


def _parse_module_list(section_text: str) -> list[str]:
    """Parse a numbered/bulleted module list from a section body."""
    modules: list[str] = []
    for raw in section_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _MODULE_LINE_RE.match(line)
        if m:
            body = m.group("body").strip()
            if body:
                modules.append(body)
    return modules


def _parse_ma_response(
    raw: dict,
    project_title: str,
    objectives: list[str],
    modules: list[str],
) -> ModuleAlignmentResult:
    warnings: list[str] = []
    items: list[ModuleAlignmentItem] = []

    for entry in raw.get("alignments") or []:
        if not isinstance(entry, dict):
            continue
        idx = entry.get("objective_index")
        try:
            idx_int = int(idx)
        except (TypeError, ValueError):
            continue
        if not (1 <= idx_int <= len(objectives)):
            continue
        obj_text = entry.get("objective_text") or objectives[idx_int - 1]
        support = _safe_support_level(entry.get("support_level"))
        supporting = [
            int(x) for x in (entry.get("supporting_modules") or [])
            if str(x).strip().isdigit()
        ]
        # Clamp to range.
        supporting = [i for i in supporting if 1 <= i <= len(modules)]
        reasoning = entry.get("reasoning") or "No reasoning provided."

        items.append(
            ModuleAlignmentItem(
                objective_index=idx_int,
                objective_text=obj_text,
                support_level=support,
                supporting_modules=supporting,
                reasoning=reasoning,
            )
        )

    # Fill in missing objectives.
    seen = {item.objective_index for item in items}
    for i, text in enumerate(objectives, start=1):
        if i not in seen:
            warnings.append(f"Objective {i} missing from MA response.")
            items.append(
                ModuleAlignmentItem(
                    objective_index=i,
                    objective_text=text,
                    support_level=SupportLevel.WEAK,
                    supporting_modules=[],
                    reasoning="Alignment not returned by the LLM for this objective.",
                )
            )
    items.sort(key=lambda it: it.objective_index)

    unmatched = [
        int(x) for x in (raw.get("unmatched_modules") or [])
        if str(x).strip().isdigit()
    ]
    unmatched = [i for i in unmatched if 1 <= i <= len(modules)]

    strongly = [it.objective_index for it in items if it.support_level == SupportLevel.STRONG]
    weakly = [
        it.objective_index for it in items
        if it.support_level in (SupportLevel.WEAK, SupportLevel.NONE)
    ]

    return ModuleAlignmentResult(
        project_title=project_title,
        objectives=objectives,
        modules=modules,
        alignments=items,
        unmatched_modules=unmatched,
        strongly_supported_objectives=strongly,
        weakly_supported_objectives=weakly,
        analysis_warnings=warnings,
    )


def _safe_support_level(raw) -> SupportLevel:
    if raw is None:
        return SupportLevel.WEAK
    try:
        return SupportLevel(str(raw).lower().strip())
    except ValueError:
        return SupportLevel.WEAK


# ── Exception coercion ────────────────────────────────────────────────────────


def _coerce_sub_outcome(value, name: str) -> Agent2SubStageOutcome:
    """Convert an exception value (from asyncio.gather(return_exceptions=True))
    into a FAILED sub-outcome; passes through a real sub-outcome value."""
    if isinstance(value, Agent2SubStageOutcome):
        return value
    if isinstance(value, BaseException):
        logger.exception(
            "Agent 2 %s task raised: %s", name, value, exc_info=value,
        )
        return Agent2SubStageOutcome(
            name=name,
            status=AgentRunStatus.FAILED,
            reason=f"{type(value).__name__}: {value}",
        )
    # Should not happen, but keep the shape valid rather than crashing.
    return Agent2SubStageOutcome(
        name=name,
        status=AgentRunStatus.FAILED,
        reason=f"Unexpected sub-stage return type: {type(value).__name__}",
    )
