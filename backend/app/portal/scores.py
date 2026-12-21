"""Scores shown with a literature or architecture check.

They are calculated from the stored result, never asked of the AI. A part the
AI could not assess has no score, and then neither has the whole.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from app.core.config import settings
from app.persistence.architecture_check import COMPONENT_BASIS
from app.persistence.findings import _NOT_ASSESSED
from app.schemas.review import Agent1PreviewPayload
from app.services.scoring import compute_scores

_SUPPORT = {"strong": 100, "moderate": 67, "weak": 33, "none": 0}
_INCOMPLETE = "Part of the check did not finish, so there is no overall score. Run the review again."


class ScorePart(BaseModel):
    label: str
    score: Optional[int]
    weight: int  # percent
    explanation: str


class Score(BaseModel):
    overall: Optional[int]
    note: Optional[str]
    parts: list[ScorePart]


def _name(item: dict | str) -> str:
    if isinstance(item, dict):
        item = next((item[k] for k in ("paper_name", "component", "name", "text") if item.get(k)), "")
    return " ".join(str(item).split()).casefold()


def _total(parts: list[ScorePart], note: str = _INCOMPLETE) -> Score:
    complete = all(p.score is not None for p in parts)
    return Score(parts=parts, note=None if complete else note, overall=round(
        sum(p.score * p.weight for p in parts) / sum(p.weight for p in parts)) if complete else None)


def literature_score(payload: dict | None) -> Score | None:
    if not payload:
        return None
    result = Agent1PreviewPayload.model_validate(payload)
    scores = compute_scores(result.paper_analyses, result.topic_analysis,
                            result.objective_alignment, result.research_gap)
    failed = lambda items: any((i.reasoning or "").startswith(_NOT_ASSESSED) for i in items)  # noqa: E731
    claimed = result.research_gap.claimed_gap_assessment
    unread = [p for p in result.paper_analyses
              if p.relevance is None or "could not be completed" in (p.relevance.reasoning or "")]
    rows = (
        ("Relevance of the cited papers", scores.relevance, settings.score_weight_relevance,
         "How well each cited paper fits the project.", bool(unread)),
        ("Recency", scores.recency, settings.score_weight_recency,
         "How recent the cited papers are.", False),
        ("Topic coverage", scores.topic_coverage, settings.score_weight_topic_coverage,
         "Whether the survey covers the project's topics.", failed(result.topic_analysis.coverage)),
        ("Support for the objectives", scores.objective_alignment, settings.score_weight_objective_alignment,
         "Whether cited work supports each objective.", failed(result.objective_alignment.alignments)),
        ("Research gap", scores.research_gap, settings.score_weight_research_gap,
         "Falls with every gap found in the survey.", bool(claimed and failed([claimed]))),
    )
    return _total([ScorePart(label=label, score=None if missing else round(value), weight=round(weight * 100),
                             explanation=text) for label, value, weight, text, missing in rows])


def architecture_score(av: dict | None, ma: dict | None, ma_reason: str | None) -> Score | None:
    if ma_reason and ma_reason != COMPONENT_BASIS and ma:
        return None  # an earlier review, which compared modules with objectives
    shown = described = 0
    readable = bool((av or {}).get("diagram_analyses"))
    for analysis in (av or {}).get("diagram_analyses") or []:
        check = analysis.get("verification") or {}
        readable = readable and check.get("status") in ("consistent", "inconsistent")
        # The AI may list an undetected component both as unmatched and as missing.
        both = {_name(m) for m in check.get("matched_components") or [] if m.get("diagram_component")}
        named = {_name(item) for key in ("matched_components", "potentially_missing", "potentially_extra")
                 for item in check.get(key) or []}
        shown += len(both)
        described += len(both | named)
    diagram = round(100 * shown / described) if readable and described else None

    alignments = [a for a in (ma or {}).get("alignments") or [] if not a["reasoning"].startswith(_NOT_ASSESSED)]
    whole = bool(alignments) and len(alignments) == len(ma["objectives"])
    covered = round(sum(_SUPPORT[a["support_level"]] for a in alignments) / len(alignments)) if whole else None
    modules = (ma or {}).get("modules") or []
    linked = {i for a in alignments for i in a["supporting_modules"]}
    placed = round(100 * len(linked) / len(modules)) if whole and modules else None
    return _total([
        ScorePart(label="Diagram matches the report", score=diagram, weight=40,
                  explanation="Components that appear both in the diagram and in the text."),
        ScorePart(label="Components covered by modules", score=covered, weight=40,
                  explanation="How well the modules implement each architecture component."),
        ScorePart(label="Modules placed in the architecture", score=placed, weight=20,
                  explanation="Modules that belong to at least one component."),
    ], "There is no overall score because part of the check could not be done. See the feedback below.")
