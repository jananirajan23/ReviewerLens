"""
Project Context Extractor — ReviewerLens Gate 3.

Extracts project title, problem statement, objectives, and proposed
approach from an ExtractedDocument.

Stage 1 — Deterministic heading search.
Stage 2 — LLM fallback for missing fields (first 6 000 chars only).

Public interface
────────────────
    extract_project_context(document, llm_client=None) -> ProjectContext
"""
from __future__ import annotations
import logging
import re
from typing import Optional

from app.schemas.document import ExtractedDocument
from app.schemas.extraction import ContextFieldStatus, ProjectContext, ProjectContextField
from app.services.llm_client import LLMClient, LLMClientError

logger = logging.getLogger(__name__)

_TITLE_HEADINGS    = ["title", "project title"]
_PROBLEM_HEADINGS  = ["problem statement", "problem definition", "motivation",
                      "introduction", "background", "overview"]
_OBJ_HEADINGS      = ["objectives", "project objectives", "research objectives",
                      "aims", "aims and objectives", "goals", "goal"]
_APPROACH_HEADINGS = ["proposed approach", "proposed solution", "methodology",
                      "approach", "solution", "proposed system", "system design",
                      "technical approach", "design"]
_GAP_HEADINGS      = [
    "research gap",
    "research gaps",
    "identified research gap",
    "identified gap",
    "gap in research",
    "gap in the literature",
    "gap analysis",
    "literature gap",
    "knowledge gap",
]

# Combined set of all known headings — used as section boundary stop conditions
_ALL_KNOWN_HEADINGS = (
    _TITLE_HEADINGS + _PROBLEM_HEADINGS + _OBJ_HEADINGS + _APPROACH_HEADINGS
    + _GAP_HEADINGS + [
        "literature review", "literature survey", "related work", "related works",
        "methodology", "results", "conclusion", "references", "bibliography",
        "discussion", "evaluation", "implementation", "system overview",
        "architecture", "abstract",
    ]
)

_EXTRACT_CHARS = 1_200
_LLM_CHARS     = 6_000

# A line that *starts* a new list item: "1.", "1)", "a.", "iv)", "•", "-", "*".
# Matched against the stripped line; requires trailing whitespace so it does
# not fire on ordinary prose ("A. Smith argued...", decimals, etc.).
_LIST_MARKER_RE = re.compile(
    r"^(?:\d{1,3}[\.\)]|[ivxlcIVXLC]{1,5}[\.\)]|[a-hA-H][\.\)]|[•▪◦‣·∙]|[-*])\s+"
)

_LLM_SYSTEM = (
    "You are a document analyser extracting structured fields from an academic "
    "final-year project report. Extract ONLY information present in the text. "
    "Do NOT fabricate. Return ONLY valid JSON."
)
_LLM_USER = (
    "Document text (first {n} characters):\n\n{text}\n\n"
    "Extract these fields:\n"
    "- project_title\n- problem_statement\n- objectives (list of strings)\n"
    "- proposed_approach\n- research_gap\n\n"
    'Return: {{"project_title": "<str or null>", "problem_statement": "<str or null>", '
    '"objectives": ["..."], "proposed_approach": "<str or null>", '
    '"research_gap": "<str or null>"}}'
)


def extract_project_context(
    document: ExtractedDocument,
    llm_client: Optional[LLMClient] = None,
) -> ProjectContext:
    full = document.extracted_text
    notes: list[str] = []

    title_f    = _extract_title(document)
    problem_f  = _by_headings(full, _PROBLEM_HEADINGS)
    obj_fs     = _extract_objectives(full)
    approach_f = _by_headings(full, _APPROACH_HEADINGS)
    gap_f      = _by_headings(full, _GAP_HEADINGS)

    missing_any = (
        title_f.status == ContextFieldStatus.MISSING
        or problem_f.status == ContextFieldStatus.MISSING
        or len(obj_fs) == 0
        or approach_f.status == ContextFieldStatus.MISSING
    )

    if missing_any and llm_client is not None:
        llm_data = _llm_extract(full, llm_client)
        if llm_data:
            if title_f.status == ContextFieldStatus.MISSING and llm_data.get("project_title"):
                title_f = _inferred(llm_data["project_title"])
            if problem_f.status == ContextFieldStatus.MISSING and llm_data.get("problem_statement"):
                problem_f = _inferred(llm_data["problem_statement"])
            if len(obj_fs) == 0:
                for o in (llm_data.get("objectives") or []):
                    if isinstance(o, str) and o.strip():
                        obj_fs.append(_inferred(o.strip()))
            if approach_f.status == ContextFieldStatus.MISSING and llm_data.get("proposed_approach"):
                approach_f = _inferred(llm_data["proposed_approach"])
            # Fill Research Gap from LLM only when heading-based extraction missed it
            if gap_f.status == ContextFieldStatus.MISSING and llm_data.get("research_gap"):
                gap_f = _inferred(llm_data["research_gap"])
        else:
            notes.append("LLM context extraction returned no data.")
    elif missing_any:
        notes.append("Some context fields could not be extracted and can be entered manually.")

    return ProjectContext(
        title=title_f,
        problem_statement=problem_f,
        objectives=obj_fs,
        proposed_approach=approach_f,
        research_gap=gap_f,
        extraction_notes=notes,
    )


# ── helpers ──────────────────────────────────────────────────────────────────

def _extract_title(document: ExtractedDocument) -> ProjectContextField:
    f = _by_headings(document.extracted_text, _TITLE_HEADINGS)
    if f.status == ContextFieldStatus.EXTRACTED and f.value:
        return ProjectContextField(
            value=f.value.splitlines()[0].strip(),
            status=ContextFieldStatus.EXTRACTED,
        )
    for page in document.pages:
        for line in page.text.splitlines():
            s = line.strip()
            if len(s) >= 5 and not s.lower().startswith(("page ", "figure ")):
                return ProjectContextField(
                    value=s, status=ContextFieldStatus.INFERRED,
                    source_pages=[page.page_number],
                    confidence_note="Inferred from first substantial text line.",
                )
    return _missing("title")


# Some heading aliases are short, generic words ("design", "approach",
# "solution") that legitimately start ordinary sentences too — e.g. an
# objective reading "Design a robust classification algorithm…". A bare
# `startswith` match would misread that as hitting the "Design" / "System
# Design" heading and truncate the section to nothing. A heading line may
# carry a few trailing words ("Design Overview", "Approach and Rationale"),
# but not a full sentence, so `startswith` matches are only trusted when
# what follows the heading word is short.
_HEADING_TRAILING_MAX = 20


def _matches_heading(normalized: str, headings: list[str]) -> bool:
    for h in headings:
        if normalized == h:
            return True
        if normalized.startswith(h) and len(normalized) - len(h) <= _HEADING_TRAILING_MAX:
            return True
    return False


def _by_headings(text: str, headings: list[str]) -> ProjectContextField:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        n = re.sub(r"^[\divxlcIVXLC]+[\.\)]\s*", "", s.lower()).rstrip(":.- ")
        if _matches_heading(n, headings):
            collected: list[str] = []
            chars = 0
            for sub in lines[i + 1:]:
                sub_s = sub.strip()
                sub_n = re.sub(r"^[\divxlcIVXLC]+[\.\)]\s*", "", sub_s.lower()).rstrip(":.- ")
                # Stop ONLY at a recognised section heading (not numbered list items)
                if _matches_heading(sub_n, _ALL_KNOWN_HEADINGS):
                    break
                collected.append(sub)
                chars += len(sub)
                if chars >= _EXTRACT_CHARS:
                    break
            content = "\n".join(collected).strip()
            if content:
                return ProjectContextField(value=content[:_EXTRACT_CHARS],
                                           status=ContextFieldStatus.EXTRACTED)
    return _missing("")


def _extract_objectives(text: str) -> list[ProjectContextField]:
    """
    Split the objectives block into individual objectives.

    PDF text extraction breaks a paragraph at every *visual* line, not at
    sentence or objective boundaries — a single numbered objective that
    wraps across two PDF lines becomes two lines of plain text with no
    marker on the second line.  To avoid splitting one logical objective
    into several, a new objective starts only at a recognised list marker
    (``1.``, ``2)``, ``a.``, ``iv)``, ``•`` …); any line without a marker is
    treated as the wrapped continuation of the previous one and merged
    into it.

    When the block contains no list markers at all (objectives written as
    plain, unmarked paragraphs), blank lines are used as the paragraph
    boundary instead, so each paragraph becomes one objective.
    """
    block = _by_headings(text, _OBJ_HEADINGS)
    if block.status == ContextFieldStatus.MISSING or not block.value:
        return []

    lines = block.value.splitlines()
    has_markers = any(_LIST_MARKER_RE.match(line.strip()) for line in lines if line.strip())

    raw_items = _split_marked_items(lines) if has_markers else _split_unmarked_paragraphs(lines)

    return [
        ProjectContextField(value=item, status=ContextFieldStatus.EXTRACTED)
        for item in raw_items if len(item) >= 10
    ]


def _split_marked_items(lines: list[str]) -> list[str]:
    """Group lines into items delimited by a leading list marker."""
    items: list[str] = []
    current: list[str] = []

    for line in lines:
        s = line.strip()
        if not s:
            continue
        m = _LIST_MARKER_RE.match(s)
        if m:
            if current:
                items.append(" ".join(current).strip())
            current = [s[m.end():].strip()]
        elif current:
            # Wrapped continuation of the previous marked item.
            current.append(s)
        # A stray unmarked line before the first marker (e.g. an intro
        # sentence) is not itself an objective — ignore it.
    if current:
        items.append(" ".join(current).strip())
    return items


def _split_unmarked_paragraphs(lines: list[str]) -> list[str]:
    """Group lines into items delimited by blank-line paragraph breaks."""
    items: list[str] = []
    current: list[str] = []

    for line in lines:
        s = line.strip()
        if not s:
            if current:
                items.append(" ".join(current).strip())
                current = []
            continue
        current.append(s)
    if current:
        items.append(" ".join(current).strip())
    return items


def _llm_extract(text: str, llm_client: LLMClient) -> Optional[dict]:
    ctx = text[:_LLM_CHARS]
    try:
        return llm_client.chat_json(
            system_prompt=_LLM_SYSTEM,
            user_prompt=_LLM_USER.format(n=len(ctx), text=ctx),
        )
    except LLMClientError as exc:
        logger.warning("LLM context extraction failed: %s", exc)
        return None


def _is_heading(line: str) -> bool:
    if not line or len(line) > 100:
        return False
    if re.match(r"^(\d+|[IVXivx]+)[\.\)]\s+\S", line):
        return True
    if line.isupper() and len(line) >= 3:
        return True
    return False


def _missing(field: str) -> ProjectContextField:
    return ProjectContextField(
        value=None, status=ContextFieldStatus.MISSING,
        confidence_note=f"'{field}' could not be extracted." if field else None,
    )


def _inferred(value: str) -> ProjectContextField:
    return ProjectContextField(
        value=value, status=ContextFieldStatus.INFERRED,
        confidence_note="Extracted by LLM — please verify.",
    )
