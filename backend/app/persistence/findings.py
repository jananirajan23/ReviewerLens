"""Turn one review's typed result into persistable findings.

Pure and deterministic: no I/O, no clock, no LLM. Three rules shape the output:

* Never blame the student for our own gaps. Agents fill holes with WEAK
  placeholders when the LLM fails or a section was not extracted; those become
  a single ``info`` finding asking for a manual check.
* Never expose scores, confidences or raw exception text.
* Aggregate list-like problems, so a reviewer gets one finding, not thirty.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from app.persistence.architecture_check import COMPONENT_BASIS, NO_COMPONENTS, NOT_REQUESTED
from app.review.run_status import AgentRunStatus
from app.schemas.literature import (
    CoverageLevel,
    RecencyCategory,
    ReferenceMapStatus,
    SupportLevel,
)
from app.schemas.review import (
    Agent1PreviewPayload,
    Agent1RunOutcome,
    Agent2AvPayload,
    Agent2SubStageOutcome,
    CombinedReviewResult,
    ModuleAlignmentResult,
)

AGENT1, AV, MA = "agent1", "agent2av", "agent2ma"
SUMMARY_MAX = 512

_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_SUPPORT_SEVERITY = {SupportLevel.NONE: "high", SupportLevel.WEAK: "medium"}
_COVERAGE_SEVERITY = {CoverageLevel.MISSING: "medium", CoverageLevel.WEAK: "low"}

# Reasoning written by our own fallback code rather than by the LLM. The tests
# run the real fallbacks, so a reworded one fails there.
_NOT_ASSESSED = (
    "Alignment assessment was not returned",
    "Alignment not returned by the LLM",
    "Objective alignment analysis could not be completed",
    "Topic analysis could not be completed",
    "Research gap analysis could not be completed",
)
# Common part of agent1_runner's _PLACEHOLDER_* constants.
_PLACEHOLDER_TEXT = "not provided by the document"
_NO_REASONING = "No reasoning provided."
_CONTEXT_WARNING = "Contextual input missing:"
_CORE_CONTEXT = {"problem_statement", "objectives", "proposed_approach"}

_SECTION_LABELS = {
    "literature": "literature survey section",
    "references": "reference list",
    "architecture": "system architecture section",
    "modules": "modules section",
    "title": "project title",
    "problem_statement": "problem statement",
    "objectives": "project objectives",
    "proposed_approach": "proposed approach",
    "research_gap": "research gap",
}
_TASKS = {
    AGENT1: "literature review evaluation",
    AV: "architecture diagram check",
    MA: "module alignment check",
}
# Marker in the runner's skip reason -> (missing input, summary, suggested action).
_SKIP_REASONS = (
    ("Literature survey text is too short", "literature",
     "The literature survey section has too little readable text to evaluate.",
     "Expand the literature survey section and make sure its text is selectable, not an image."),
    ("No references parsed", "references",
     "No entries could be read from the report's reference list.",
     "Provide a clearly headed References section with one numbered entry per source."),
    (NO_COMPONENTS, "architecture_components",
     "No components could be read from the architecture diagram.",
     "Use an embedded image with clear, horizontal component names."),
    ("No architecture diagrams", "architecture_diagram",
     "No architecture diagram could be identified in the report.",
     "Include the system architecture diagram as an embedded image with a descriptive "
     "figure caption."),
    ("no module list items", "modules",
     "The modules section was found, but no individual modules could be read from it.",
     "List the proposed modules as a numbered or bulleted list."),
    ("No objectives available", "objectives",
     "The project objectives could not be found in the report.",
     "Add a clearly headed Objectives section with one objective per numbered item."),
)

_UNCITED_RE = re.compile(
    r"\buncited\b.*\breferences?\b|\breferences?\b.*\b(?:uncited|(?:never|not) cited)\b", re.I)
_UNMATCHED_RE = re.compile(
    r"\bunmatched\b.*\bcitations?\b|\bcitations?\b.*\bunmatched\b", re.I)
_CLAIMED_GAP_RE = re.compile(r"\bclaimed (?:research )?gap\b", re.I)


@dataclass(frozen=True)
class FindingDraft:
    source: str       # 'agent1' | 'agent2av' | 'agent2ma'
    severity: str     # 'info' | 'low' | 'medium' | 'high' | 'critical'
    summary: str      # 1..512 chars
    detail: dict      # JSON-safe; always has 'category'
    fingerprint: str  # stable across runs for the same underlying problem


def derive_findings(result: CombinedReviewResult) -> list[FindingDraft]:
    """Findings for one review, most severe first, unique by (source, fingerprint)."""
    ma = result.agent2.ma
    drafts = [
        *(_outcome(AGENT1, result.agent1, result.agent1.result, _agent1)
          if result.agent1.reason != NOT_REQUESTED else ()),
        *_outcome(AV, result.agent2.av, result.agent2.av.av_result, _architecture),
        *_outcome(MA, ma, ma.ma_result, _component_modules if ma.reason == COMPONENT_BASIS else _modules),
    ]
    drafts.sort(key=lambda d: _SEVERITY_RANK[d.severity])
    return _unique(drafts)


# ── Building blocks ──────────────────────────────────────────────────────────


def _clean(value: Any) -> Any:
    """JSON-safe copy. NUL and lone surrogates (seen in PDF/OCR text) are
    dropped because PostgreSQL rejects them in text and jsonb."""
    if isinstance(value, Enum):
        value = value.value
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return str(value).replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")


def _text(value: Any, limit: int | None = None) -> str:
    """One-line string for summaries and keys; '' for None and non-scalars."""
    if value is None or isinstance(value, (dict, list, tuple)):
        return ""
    text = " ".join(str(_clean(value)).split())
    if limit and len(text) > limit:
        text = text[:limit - 1].rstrip() + "…"
    return text


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return list(value) if isinstance(value, (list, tuple)) else []


def _quote(text: Any) -> str:
    return f"“{_text(text, 200)}”"


def _join(items: Iterable[Any], limit: int = 5) -> str:
    names = [_text(i, 60) for i in items]
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(names[:limit]) + more


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _fingerprint(category: str, key: Any) -> str:
    text = _text(key)
    normalised = re.sub(r"[\W_]+", " ", text.casefold()).strip() or text
    return hashlib.sha256(f"{category}|{normalised}".encode()).hexdigest()[:32]


def _draft(
    source: str, severity: str, category: str, key: Any, summary: str, **detail: Any,
) -> FindingDraft:
    """``key`` identifies the problem within its category; '' for categories
    emitted at most once per run, so the finding stays traceable across
    revisions even when the listed items change."""
    if detail.get("reasoning") == _NO_REASONING:
        del detail["reasoning"]
    kept = {k: v for k, v in _clean(detail).items() if v not in (None, "", [])}
    return FindingDraft(
        source, severity, _text(summary, SUMMARY_MAX), {"category": category, **kept},
        _fingerprint(category, key),
    )


def _unique(drafts: list[FindingDraft]) -> list[FindingDraft]:
    """Drop exact repeats. Different findings that share a key (e.g. the LLM
    echoed the same text for two objectives) are kept under a derived one."""
    seen: dict[tuple[str, str], list[str]] = {}
    out = []
    for draft in drafts:
        summaries = seen.setdefault((draft.source, draft.fingerprint), [])
        if draft.summary in summaries:
            continue
        summaries.append(draft.summary)
        if len(summaries) > 1:
            draft = replace(draft, fingerprint=_fingerprint(
                "repeat", f"{draft.fingerprint} {len(summaries)}"))
        out.append(draft)
    return out


# ── Run status ───────────────────────────────────────────────────────────────


def _outcome(
    source: str,
    outcome: Agent1RunOutcome | Agent2SubStageOutcome,
    payload: Any,
    derive: Callable[[Any, list[str]], list[FindingDraft]],
) -> list[FindingDraft]:
    status, task = outcome.status, _TASKS[source]
    if status == AgentRunStatus.NOT_APPLICABLE:
        return []
    if status == AgentRunStatus.SKIPPED_MISSING_INPUTS:
        return [_skipped(source, outcome.reason or "", payload)]
    if status == AgentRunStatus.FAILED:
        return [_draft(
            source, "info", "evaluation_failed", "",
            f"The {task} could not run for a technical reason and needs manual review.",
            reasoning="This is a limitation of the automated review, not a problem "
                      "with the report.",
            suggested_action="Review this part of the report manually or run the review again.",
        )]
    drafts = derive(payload, outcome.warnings) if payload is not None else []
    if status == AgentRunStatus.NEEDS_MANUAL_VERIFICATION:
        drafts.append(_draft(
            source, "info", "manual_verification", "",
            f"The {task} needs manual verification by the reviewer.",
        ))
    return drafts


def _skipped(source: str, reason: str, payload: Any) -> FindingDraft:
    not_run = f"The {_TASKS[source]} was not carried out."
    for marker, missing, summary, action in _SKIP_REASONS:
        if marker.lower() in reason.lower():
            summary_stats = _dict(getattr(payload, "processing_summary", None))
            return _draft(
                source, "high", "missing_input", missing, f"{summary} {not_run}",
                missing_inputs=[missing], suggested_action=action,
                possible_diagram_images=summary_stats.get("uncertain_candidates") or None,
            )
    _, _, listed = reason.partition("Missing execution inputs:")
    # The runner joins a set, so its order varies between processes.
    kinds = sorted(k.strip() for k in listed.split(",") if k.strip())
    what = (" and ".join(_SECTION_LABELS.get(k, k.replace("_", " ")) for k in kinds)
            or "required report section or diagram")
    return _draft(
        source, "high", "missing_input", " ".join(kinds),
        f"The {what} could not be found in the report or had too little readable "
        f"content. {not_run}",
        missing_inputs=kinds,
        reasoning=None if kinds else reason,
        suggested_action=f"Add or expand the {what} under a clear heading, then resubmit.",
    )


# ── Shared by Agent 1 and MA: per-objective support ──────────────────────────


def _objectives(
    source: str, category: str, items: Iterable[Any], wording: dict[SupportLevel, str],
    action: str, refs_field: str, texts: list[str] | None = None,
) -> tuple[dict[int, FindingDraft], list[int]]:
    """({objective index: finding}, [indices the LLM never assessed])."""
    levels = list(SupportLevel)  # declared weakest first
    worst: dict[int, Any] = {}   # the LLM may repeat an objective
    for item in items:
        held = worst.get(item.objective_index)
        if held is None or levels.index(item.support_level) < levels.index(held.support_level):
            worst[item.objective_index] = item

    severities = {**_SUPPORT_SEVERITY, SupportLevel.MODERATE: "low"}
    found: dict[int, FindingDraft] = {}
    unassessed: list[int] = []
    for index, item in sorted(worst.items()):
        text = texts[index - 1] if texts and index <= len(texts) else item.objective_text
        if item.reasoning.startswith(_NOT_ASSESSED) or _PLACEHOLDER_TEXT in text:
            unassessed.append(index)
        elif item.support_level in wording:
            found[index] = _draft(
                source, severities[item.support_level], category, text or index,
                wording[item.support_level].format(index) + (f": {_quote(text)}" if text else "."),
                objective_index=index, objective_text=text,
                support_level=item.support_level, reasoning=item.reasoning,
                suggested_action=action, **{refs_field: getattr(item, refs_field)},
            )
    return found, unassessed


def _unassessed_objectives(source: str, what: str, indices: list[int]) -> FindingDraft:
    return _draft(
        source, "info", "objectives_not_assessed", "",
        f"{what} could not be assessed automatically for "
        f"{'objective' if len(indices) == 1 else 'objectives'} {_join(indices, 10)}; "
        "please check manually.",
        objective_indices=indices,
        reasoning="The automated analysis returned no assessment. This is not a problem "
                  "with the report.",
    )


# ── Agent 1: literature review ───────────────────────────────────────────────


def _agent1(payload: Agent1PreviewPayload, warnings: list[str]) -> list[FindingDraft]:
    missing = sorted({
        w.removeprefix(_CONTEXT_WARNING).strip()
        for w in warnings if w.startswith(_CONTEXT_WARNING)
    })
    # Then the LLM's judgements rest almost entirely on placeholder text.
    no_context = _CORE_CONTEXT <= set(missing)

    def sev(severity: str) -> str:
        return "info" if no_context else severity

    out: list[FindingDraft] = []
    if missing:
        labels = _join((_SECTION_LABELS.get(k, k) for k in missing), len(missing))
        tail = (" Literature support for the objectives was not assessed."
                if "objectives" in missing else "")
        out.append(_draft(
            AGENT1, "info", "limited_context", "",
            f"Some project information could not be identified automatically ({labels}), "
            f"so the literature review was assessed with limited context.{tail}",
            missing_inputs=missing,
            suggested_action="Check that these parts appear in the report under clear headings.",
        ))

    objectives, unassessed = _objectives(
        AGENT1, "objective_literature_support", payload.objective_alignment.alignments,
        {SupportLevel.NONE: "No supporting literature was identified for objective {}",
         SupportLevel.WEAK: "Objective {} is only weakly supported by the literature survey"},
        "Discuss published work that directly addresses this objective.",
        "supporting_references",
    )
    if "objectives" in missing:  # the only "objective" was a placeholder
        unassessed += objectives
        objectives = {}
    elif unassessed:
        out.append(_unassessed_objectives(AGENT1, "Literature support", unassessed))
    out += objectives.values()

    topics: dict[str, FindingDraft] = {}
    levels = list(CoverageLevel)  # declared weakest first
    for item in sorted(payload.topic_analysis.coverage,
                       key=lambda c: levels.index(c.coverage_level)):
        topic = _text(item.topic)
        if item.reasoning.startswith(_NOT_ASSESSED):
            out.append(_draft(
                AGENT1, "info", "topics_not_assessed", "",
                "Topic coverage of the literature survey could not be assessed "
                "automatically; please check manually.",
            ))
        elif (item.coverage_level in _COVERAGE_SEVERITY and topic
              and topic.casefold() not in topics and _PLACEHOLDER_TEXT not in topic):
            wording = ("is not covered" if item.coverage_level == CoverageLevel.MISSING
                       else "is only weakly covered")
            topics[topic.casefold()] = _draft(
                AGENT1, sev(_COVERAGE_SEVERITY[item.coverage_level]), "topic_coverage", topic,
                f"The topic {_quote(topic)} {wording} by the literature survey.",
                topic=topic, coverage_level=item.coverage_level,
                reference_indices=item.supporting_references, reasoning=item.reasoning,
                suggested_action="Review and cite recent work on this topic, or explain "
                                 "why it is out of scope.",
            )
    out += topics.values()

    claimed = payload.research_gap.claimed_gap_assessment
    claimed_finding = None
    claimed_unassessed = claimed is not None and claimed.reasoning.startswith(_NOT_ASSESSED)
    if claimed_unassessed:
        out.append(_draft(
            AGENT1, "info", "research_gap_not_assessed", "",
            "The claimed research gap could not be assessed automatically; "
            "please check manually.",
        ))
    elif claimed and claimed.support_level in _SUPPORT_SEVERITY:
        wording = ("is not supported" if claimed.support_level == SupportLevel.NONE
                   else "is only weakly supported")
        claimed_finding = _draft(
            AGENT1, sev(_SUPPORT_SEVERITY[claimed.support_level]), "claimed_research_gap", "",
            f"The claimed research gap {wording} by the cited literature: "
            f"{_quote(claimed.claimed_gap_text)}",
            claimed_gap=claimed.claimed_gap_text, support_level=claimed.support_level,
            reasoning=claimed.reasoning,
            suggested_action="Cite work that demonstrates this gap, or restate the gap.",
        )
        out.append(claimed_finding)

    gaps: list[FindingDraft] = []
    for gap in payload.research_gap.derived_gaps:
        if _text(gap.description) and _PLACEHOLDER_TEXT not in gap.description:
            gaps.append(_draft(
                AGENT1, sev("low" if gap.related_objectives else "info"), "derived_gap",
                gap.description, f"Possible gap in the literature: {_text(gap.description)}",
                description=gap.description, reasoning=gap.reasoning,
                objective_indices=gap.related_objectives, topics=gap.related_topics,
            ))

    unmatched, uncited = _citations(payload)
    out += [d for d in (unmatched, uncited) if d]

    old = [p for p in payload.paper_analyses
           if p.recency and p.recency.category == RecencyCategory.POTENTIALLY_OUTDATED]
    if old:
        listed = _join(f"[{p.reference_index}] ({p.recency.year or 'year unknown'})" for p in old)
        out.append(_draft(
            AGENT1, "low", "potentially_outdated_references", "",
            f"{_count(len(old), 'older reference')} may be outdated: {listed}.",
            reference_indices=[p.reference_index for p in old],
            references=[{"index": p.reference_index, "year": p.recency.year,
                         "text": p.reference_raw_text} for p in old],
            suggested_action="Confirm that these works are still relevant (e.g. foundational) "
                             "or add more recent sources.",
        ))

    # Recommendations restate the weaknesses above. Fold those into the finding
    # they restate (so their advice is kept) and emit only what is new.
    special = (  # (pattern, finding it restates, drop when there is no such finding)
        (_UNCITED_RE, uncited, True),  # its count may be wrong: see _citations
        (_UNMATCHED_RE, unmatched, False),
        (_CLAIMED_GAP_RE, claimed_finding, claimed_unassessed),
    )
    for rec in sorted(payload.recommendations,
                      key=lambda r: _SEVERITY_RANK.get(r.priority, _SEVERITY_RANK["medium"])):
        issue = _text(rec.issue_summary)
        if not issue or _PLACEHOLDER_TEXT in issue:
            continue
        match = next(((d, drop) for rx, d, drop in special if rx.search(issue)), None)
        related = [_text(t).casefold() for t in rec.related_topics]
        indices = set(rec.related_objective_indices)
        targets: list[FindingDraft] = []
        if match:
            if match[0]:
                targets = [match[0]]
            elif match[1]:
                continue
        elif related:
            if all(t in topics for t in related):
                targets = [topics[t] for t in related]
        elif indices:
            if indices <= set(unassessed):
                continue
            if indices <= set(objectives):
                targets = [objectives[i] for i in sorted(indices)]
        if not match and not targets:
            # The LLM rarely repeats a topic's exact name, so compare the words.
            targets = ([d for name, d in topics.items() if _same_point(issue, name)]
                       or [d for d in objectives.values() if _same_point(issue, d.detail["objective_text"])])
        gaps = [g for g in gaps if not _same_point(issue, g.detail["description"])]
        if targets:
            for target in targets:
                _attach(target, rec)
            continue
        out.append(_draft(
            AGENT1, sev(rec.priority if rec.priority in ("high", "medium", "low") else "medium"),
            "recommendation", issue, issue,
            reasoning=rec.why_it_matters, suggested_action=rec.suggested_action,
            objective_indices=rec.related_objective_indices, topics=rec.related_topics,
        ))
    return out + gaps


# Phase 1 joins the label and the caption line: "Figure 1. Figure 1. Overview".
_REPEATED_LABEL = re.compile(r"^(\w+\.? \d+[.:]?\s+)(?:\1)+", re.I)
_FILLER = frozenset(
    "a an and any are as at be been between by does for from has have in into is it its lack lacking lacks "
    "limited meet meeting meets missing no not of on or over possible that the this to under using weak "
    "weakly with without yet coverage covered evidence evaluated insufficient documented existing "
    "literature survey study studies cited provide provides".split())


def _same_point(a: str, b: str) -> bool:
    """Whether the shorter text says little that the longer one does not."""
    first, second = ({w[:6] for w in re.findall(r"[a-z0-9]+", text.casefold())
                      if w not in _FILLER and len(w) > 1} for text in (a, b))
    small = min(len(first), len(second))
    return small >= 2 and len(first & second) / small >= 0.7


def _attach(target: FindingDraft, rec: Any) -> None:
    """Add the recommendation to ``target``; the first one replaces the generic action."""
    advice = _clean({"issue": rec.issue_summary, "reasoning": rec.why_it_matters,
                     "suggested_action": rec.suggested_action})
    if "recommendations" not in target.detail:
        target.detail["suggested_action"] = advice["suggested_action"]
    target.detail.setdefault("recommendations", []).append(advice)


def _citations(
    payload: Agent1PreviewPayload,
) -> tuple[FindingDraft | None, FindingDraft | None]:
    """(citations without a reference, references without a citation)."""
    mapping, extraction = payload.reference_mapping, payload.citation_extraction
    ambiguous = [m for m in mapping.mapped if m.status == ReferenceMapStatus.AMBIGUOUS]

    # "[2, 99]" with no reference 99 is AMBIGUOUS upstream, not UNMATCHED.
    raws = list(dict.fromkeys(
        [c.raw_citation for c in mapping.unmatched_citations]
        + [m.citation_raw for m in ambiguous
           if "not present in the reference list" in (m.ambiguity_note or "")]))
    unmatched = _draft(
        AGENT1, "medium", "unmatched_citations", "",
        f"{_count(len(raws), 'in-text citation')} could not be fully matched to the "
        f"reference list: {_join(raws)}.",
        citations=raws,
        examples=[{"citation": c.raw_citation, "context": c.surrounding_context}
                  for c in mapping.unmatched_citations[:5]],
        suggested_action="Add the missing entries to the reference list or correct the citations.",
    ) if raws else None

    if extraction.total_found == 0 and mapping.total_references > 0:
        return unmatched, _draft(
            AGENT1, "medium", "no_citations_detected", "",
            "No in-text citations were detected in the literature survey, although the "
            f"report lists {_count(mapping.total_references, 'reference')}.",
            suggested_action="Cite each reference where it is discussed, e.g. [1] or (Author, 2024).",
        )

    # The mapper credits a grouped citation such as "[1, 2]" to its first
    # reference only (likewise ambiguous author-year ones), so its "uncited"
    # list wrongly includes the others.
    cited = set(extraction.unique_reference_indices)
    for m in ambiguous:
        cited.add(m.reference_index)
        for group in re.findall(r"indices \[([\d, ]+)\]", m.ambiguity_note or ""):
            cited.update(int(i) for i in re.findall(r"\d+", group))
    refs = [r for r in mapping.uncited_references if r.index is None or r.index not in cited]
    if not refs:
        return unmatched, None
    listed = _join(f"[{r.index}]" if r.index else _text(r.raw_text) for r in refs)
    return unmatched, _draft(
        AGENT1, "low", "uncited_references", "",
        f"{_count(len(refs), 'reference')} {'is' if len(refs) == 1 else 'are'} listed but "
        f"not cited in the literature survey: {listed}.",
        reference_indices=[r.index for r in refs if r.index],
        references=[{"index": r.index, "text": r.raw_text} for r in refs],
        suggested_action="Cite these works where they are relevant or remove them from the list.",
    )


# ── Agent 2 AV: architecture diagrams (untyped dicts) ────────────────────────


def _entries(raw: Any, *name_keys: str, why: str = "reasoning") -> list[dict[str, str]]:
    """Normalise an LLM-supplied list to [{'name', 'reasoning'}], skipping junk."""
    out = []
    for entry in _list(raw):
        fields = entry if isinstance(entry, dict) else {name_keys[0]: entry}
        name = next((t for k in name_keys if (t := _text(fields.get(k)))), "")
        if name and name.casefold() not in {"none", "null", "n/a", "unknown"}:
            out.append({"name": name, "reasoning": _text(fields.get(why))})
    return out


def _reasons(entries: list[dict[str, str]]) -> str:
    return "\n".join(f"{e['name']}: {e['reasoning']}" for e in entries if e["reasoning"])


def _architecture(payload: Agent2AvPayload, _warnings: list[str]) -> list[FindingDraft]:
    out: list[FindingDraft] = []
    for number, analysis in enumerate(map(_dict, payload.diagram_analyses), start=1):
        out += _diagram(number, analysis)
    # The runner silently skips diagrams whose image it cannot extract.
    unread = payload.diagrams_detected - len(payload.diagram_analyses)
    if unread > 0:
        out.append(_draft(
            AV, "info", "diagrams_not_read", "",
            f"{_count(unread, 'detected architecture diagram')} could not be read for a "
            "technical reason; please check manually.",
        ))
    return out


def _diagram(number: int, analysis: dict) -> list[FindingDraft]:
    candidate = _dict(analysis.get("diagram_candidate"))
    check = _dict(analysis.get("verification"))
    page, caption = _text(candidate.get("page")), _REPEATED_LABEL.sub(r"\1", _text(candidate.get("caption")))
    diagram_id = _text(candidate.get("diagram_id")) or f"diagram {number}"
    where = "the architecture diagram " + (f"on page {page}" if page else f"no. {number}")
    if caption:
        where += f" (“{_text(caption, 80)}”)"
    status = _text(check.get("status")).lower()

    def add(severity: str, category: str, summary: str, **detail: Any) -> FindingDraft:
        return _draft(AV, severity, category, diagram_id, summary, diagram_id=diagram_id,
                      page=int(page) if page.isdecimal() else None, caption=caption, **detail)

    if status not in {"consistent", "inconsistent", "insufficient_evidence"}:
        return [add(
            "info", "verification_incomplete",
            f"The automated check of {where} could not be completed; please check it manually.",
            reasoning="This is a limitation of the automated review, not a problem with "
                      "the report.",
        )]

    reasoning = _text(check.get("status_reasoning"))
    uncertain = [t for f in _list(check.get("uncertain_findings")) if (t := _text(f))]
    out: list[FindingDraft] = []
    if status == "inconsistent":
        out.append(add(
            "high", "diagram_inconsistent",
            f"T{where[1:]} appears inconsistent with the report's description.",
            reasoning=reasoning, uncertain_findings=uncertain,
            suggested_action="Revise the diagram or the architecture description so that they agree.",
        ))
    elif status == "insufficient_evidence":
        out.append(add(
            "low", "diagram_insufficient_evidence",
            f"There was not enough readable evidence to verify {where}; please check it manually.",
            reasoning=reasoning, uncertain_findings=uncertain,
            suggested_action="Check the diagram manually; a higher-resolution image with legible "
                             "labels would help.",
        ))

    evidence = _dict(analysis.get("evidence"))
    labels = {_text(c.get("id")): _text(c.get("raw_text"))
              for c in map(_dict, _list(evidence.get("components")))}
    absent = _entries(check.get("potentially_missing"), "component", "name", "paper_name")
    extra = _entries(check.get("potentially_extra"), "text", "component", "name")
    for item in extra:  # a bare id such as "C7" means nothing to a reader
        item["name"] = labels.get(item["name"]) or item["name"]
    relations = _entries(check.get("relationship_findings"), "finding", "description",
                         why="evidence")

    if absent:
        out.append(add(
            # Unreadable diagram: "not detected" says little about the student's work.
            "low" if status == "insufficient_evidence" else "medium", "components_not_detected",
            f"{_count(len(absent), 'expected component')} not detected in {where}: "
            f"{_join(i['name'] for i in absent)}. This may be a text-recognition limitation.",
            components=absent, reasoning=_reasons(absent),
            suggested_action="Check whether these components appear in the diagram; add or "
                             "relabel them if they do not.",
        ))
    if extra:
        out.append(add(
            "low", "components_not_described",
            f"{_count(len(extra), 'component')} in {where} not detected in the report's "
            f"description: {_join(i['name'] for i in extra)}.",
            components=extra, reasoning=_reasons(extra),
            suggested_action="Describe these components in the text or remove them from the diagram.",
        ))
    if relations:
        out.append(add(
            # For a consistent diagram the LLM often just confirms relationships here.
            {"inconsistent": "medium", "insufficient_evidence": "low"}.get(status, "info"),
            "component_relationships",
            f"{_count(len(relations), 'observation')} about component relationships in {where} "
            f"to review: {_text(relations[0]['name'], 250)}",
            observations=[{"finding": r["name"], "evidence": r["reasoning"]} for r in relations],
            reasoning=_reasons(relations),
        ))
    return out


# ── Agent 2 MA: module alignment ─────────────────────────────────────────────


def _component_modules(payload: ModuleAlignmentResult, _warnings: list[str]) -> list[FindingDraft]:
    """Module alignment of an architecture check: see architecture_check.py."""
    wording = {SupportLevel.NONE: ("high", "No module covers the architecture component {}."),
               SupportLevel.WEAK: ("medium", "The architecture component {} is only weakly covered by the modules."),
               SupportLevel.MODERATE: ("low", "The architecture component {} is only partly covered by the modules.")}
    out, unassessed, used = [], [], set()
    for item in payload.alignments:
        name = payload.objectives[item.objective_index - 1]
        used |= set(item.supporting_modules)
        if item.reasoning.startswith(_NOT_ASSESSED):
            unassessed.append(name)
        elif item.support_level in wording:
            severity, summary = wording[item.support_level]
            out.append(_draft(
                MA, severity, "component_module_support", name, summary.format(_quote(name)),
                component=name, support_level=item.support_level, reasoning=item.reasoning,
                supporting_modules=[payload.modules[i - 1].split(": ")[0] for i in item.supporting_modules],
                suggested_action="Add a module for this component, or describe which module implements it."))
    if unassessed:
        out.append(_draft(
            MA, "info", "objectives_not_assessed", "",
            f"Module coverage could not be assessed automatically for: {_join(unassessed)}."))
    loose = [m.split(": ")[0] for i, m in enumerate(payload.modules, 1) if i not in used]
    if loose:
        out.append(_draft(
            MA, "medium", "modules_without_component", "",
            f"{_count(len(loose), 'module')} could not be placed in the architecture diagram: {_join(loose)}.",
            modules=loose,
            suggested_action="Show where each module belongs in the architecture diagram, or remove it."))
    return out


def _modules(payload: ModuleAlignmentResult, _warnings: list[str]) -> list[FindingDraft]:
    objectives, unassessed = _objectives(
        MA, "objective_module_support", payload.alignments,
        {SupportLevel.NONE: "No proposed module was found to address objective {}",
         SupportLevel.WEAK: "Objective {} is only weakly covered by the proposed modules",
         SupportLevel.MODERATE: "Objective {} is only partly covered by the proposed modules"},
        "Add or extend a module to address this objective, or revise the objective.",
        "supporting_modules", payload.objectives,
    )
    out = list(objectives.values())
    if unassessed:
        out.append(_unassessed_objectives(MA, "Module coverage", unassessed))

    # Trust "supporting" when the LLM lists a module as both supporting and unmatched.
    used = {i for a in payload.alignments for i in a.supporting_modules}
    loose = [i for i in sorted(set(payload.unmatched_modules) - used)
             if 1 <= i <= len(payload.modules)]
    if loose:
        names = [payload.modules[i - 1].split(": ")[0] for i in loose]
        out.append(_draft(
            MA, "low", "unmatched_modules", "",
            f"{_count(len(loose), 'proposed module')} could not be linked to any project "
            f"objective: {_join(names)}.",
            module_indices=loose, modules=names,
            suggested_action="Explain which objective each module serves, or remove it.",
        ))
    return out
