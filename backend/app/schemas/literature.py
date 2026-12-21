"""
Literature Agent schemas — ReviewerLens Gate 2.

This module defines every Pydantic model used as input to or output from
the Literature Survey Verification Agent.

Organisation
────────────
SECTION A — Input models
    ReferenceEntry          one item from the student's reference list
    LiteratureAnalysisInput the full request payload

SECTION B — Intermediate / shared models
    EvidenceSource          the type of evidence (enum)
    Evidence                a traceable piece of supporting information
    CitationMatch           single citation occurrence in the survey text
    CitationExtractionResult all citations found in the survey
    ReferenceMapStatus      outcome of mapping one citation to a reference
    MappedReference         result of mapping a single citation
    ReferenceMappingResult  full mapping outcome for the whole survey
    PaperMetadata           metadata retrieved for one paper
    MetadataRetrievalResult metadata outcome for one reference

SECTION C — Analysis result models
    ConfidenceLevel         low / medium / high
    SupportLevel            none / weak / moderate / strong
    RecencyCategory         recent / foundational / relevant / outdated
    CoverageLevel           missing / weak / moderate / strong
    PaperRelevanceResult    relevance assessment for one paper
    PaperRecencyResult      recency assessment for one paper
    PaperContribution       contribution / limitation for one paper
    PaperAnalysisResult     combined per-paper analysis
    TopicCoverageItem       coverage of one project topic
    TopicAnalysisResult     full topic coverage report
    ObjectiveAlignmentItem  alignment of literature to one objective
    ObjectiveAlignmentResult full objective alignment report
    ClaimedGapAssessment    assessment of the student's claimed research gap
    DerivedGap              a gap identified by ReviewerLens
    ResearchGapResult       full research-gap analysis
    Recommendation          one actionable improvement suggestion
    ComponentScores         per-dimension numerical scores (0–100)
    LiteratureAnalysisResult the full agent output

Design notes
────────────
* All enums are str-enums so they serialise to readable strings in JSON.
* Optional fields default to None rather than being omitted; this makes
  the schema self-documenting and avoids surprises when serialising.
* No semantic fields from Gate 1 document schemas are imported here;
  this module is deliberately self-contained.
* The `Evidence` model is the traceability anchor.  Every significant
  finding should reference at least one Evidence instance.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# ══════════════════════════════════════════════════════════════════════════════
# SECTION A — Input models
# ══════════════════════════════════════════════════════════════════════════════


class ReferenceEntry(BaseModel):
    """
    One entry in the student's reference list.

    The student supplies references as free text.  We keep both the raw
    string and an optional index so we can map citations like [3] back to
    the third reference entry.
    """

    index: Optional[int] = Field(
        None,
        ge=1,
        description=(
            "1-based position of this reference in the student's list, "
            "if the list is numbered.  Used to resolve numeric citations."
        ),
    )
    raw_text: str = Field(
        ...,
        min_length=1,
        description="The full reference string exactly as supplied by the student.",
    )
    doi: Optional[str] = Field(
        None,
        description="DOI extracted or provided for this reference, if available.",
    )


class LiteratureAnalysisInput(BaseModel):
    """
    Complete input payload for the Literature Survey Verification Agent.

    The student (or the system processing their document) supplies all
    fields.  ReviewerLens uses this as the sole source of project context.

    Field design decisions
    ──────────────────────
    * `objectives` is a list of strings rather than one block of text.
      This is because the agent must analyse each objective individually
      (Section 9 of the Gate 2 spec).  Splitting them at input time is
      cleaner than asking the LLM to split them during analysis.

    * `claimed_research_gap` is Optional because not all students explicitly
      state a gap.  When absent, the agent still performs a derived-gap
      analysis but skips the claimed-gap assessment.

    * `literature_survey` is the raw text of the survey section.  It may
      contain inline citations in any of the supported formats.

    * `references` is a list of ReferenceEntry objects.  At minimum the
      student must supply at least one reference for analysis to proceed.
    """

    project_title: str = Field(
        ...,
        min_length=1,
        description="Full title of the student's capstone project.",
    )
    problem_statement: str = Field(
        ...,
        min_length=10,
        description="The problem being addressed by the project.",
    )
    objectives: list[str] = Field(
        ...,
        min_length=1,
        description=(
            "Individual project objectives, each as a separate string.  "
            "At least one objective is required."
        ),
    )
    proposed_approach: str = Field(
        ...,
        min_length=10,
        description="The student's proposed solution or technical approach.",
    )
    literature_survey: str = Field(
        ...,
        min_length=10,
        description=(
            "The full text of the student's literature survey section.  "
            "Must contain inline citations for analysis to be meaningful."
        ),
    )
    claimed_research_gap: Optional[str] = Field(
        None,
        description=(
            "The research gap explicitly stated by the student, if any.  "
            "When provided, the agent will assess whether the gap is supported "
            "by the supplied literature."
        ),
    )
    references: list[ReferenceEntry] = Field(
        ...,
        min_length=1,
        description="The student's reference list.  At least one entry is required.",
    )

    @field_validator("objectives")
    @classmethod
    def objectives_not_empty_strings(cls, v: list[str]) -> list[str]:
        for obj in v:
            if not obj.strip():
                raise ValueError("Each objective must be a non-empty string.")
        return v


# ══════════════════════════════════════════════════════════════════════════════
# SECTION B — Intermediate / shared models
# ══════════════════════════════════════════════════════════════════════════════


class EvidenceSource(str, Enum):
    """
    Identifies where a piece of evidence originates.

    Keeping this explicit prevents the agent from presenting inferences
    as direct statements from a paper.
    """

    PROJECT_INPUT = "project_input"        # student-supplied project fields
    SURVEY_TEXT = "survey_text"            # the student's literature survey
    REFERENCE_ENTRY = "reference_entry"   # the student's reference list
    PAPER_METADATA = "paper_metadata"     # retrieved from an external API
    PAPER_ABSTRACT = "paper_abstract"     # abstract retrieved from an API
    MODEL_INFERENCE = "model_inference"   # LLM reasoning / inference


class Evidence(BaseModel):
    """
    A traceable piece of evidence used to support a finding.

    Design rule: if a finding cannot be backed by at least one Evidence
    instance, the finding should express uncertainty rather than asserting
    a conclusion.
    """

    source: EvidenceSource = Field(
        ...,
        description="Where this evidence comes from.",
    )
    content: str = Field(
        ...,
        min_length=1,
        description=(
            "The actual evidence text: a direct quote, paraphrase, or "
            "description of what was observed.  Must not be fabricated."
        ),
    )
    location: Optional[str] = Field(
        None,
        description=(
            "Optional pointer to the source location, e.g. "
            "'literature_survey paragraph 2', 'reference index 5', "
            "'Semantic Scholar paper ID abc123'."
        ),
    )
    is_inference: bool = Field(
        False,
        description=(
            "True when this evidence is a model inference rather than a "
            "direct observation.  Must be set honestly."
        ),
    )


class CitationMatch(BaseModel):
    """
    One citation occurrence found inside the literature survey text.

    A single citation token (e.g. '[1, 2]') may resolve to multiple
    reference indices, so `resolved_indices` is a list.
    """

    raw_citation: str = Field(
        ...,
        description="The citation exactly as it appears in the text, e.g. '[1]', '(Smith, 2024)'.",
    )
    citation_type: str = Field(
        ...,
        description="Type of citation pattern: 'numeric', 'author_year', or 'unknown'.",
    )
    resolved_indices: list[int] = Field(
        default_factory=list,
        description=(
            "1-based reference indices this citation resolves to.  "
            "Empty when the citation could not be resolved."
        ),
    )
    char_offset: Optional[int] = Field(
        None,
        ge=0,
        description="Character offset of the start of this citation in the survey text.",
    )
    surrounding_context: Optional[str] = Field(
        None,
        description="Short excerpt of surrounding text for provenance.",
    )


class CitationExtractionResult(BaseModel):
    """All citations found in the literature survey."""

    citations: list[CitationMatch] = Field(
        default_factory=list,
        description="Every citation occurrence extracted from the survey text.",
    )
    total_found: int = Field(
        ...,
        ge=0,
        description="Total number of citation occurrences found.",
    )
    unique_reference_indices: list[int] = Field(
        default_factory=list,
        description="Sorted list of unique reference indices that were cited at least once.",
    )


class ReferenceMapStatus(str, Enum):
    """Outcome of mapping one citation to the reference list."""

    MATCHED = "matched"           # citation maps to exactly one reference
    UNMATCHED = "unmatched"       # citation has no corresponding reference
    AMBIGUOUS = "ambiguous"       # citation could match more than one reference
    UNCITED = "uncited"           # reference exists but is never cited


class MappedReference(BaseModel):
    """Mapping result for a single citation–reference pair."""

    citation_raw: str = Field(..., description="The raw citation string.")
    status: ReferenceMapStatus = Field(..., description="Outcome of the mapping attempt.")
    reference_index: Optional[int] = Field(
        None,
        description="The matched reference index (1-based), when status is MATCHED.",
    )
    reference_raw_text: Optional[str] = Field(
        None,
        description="The raw text of the matched reference entry.",
    )
    ambiguity_note: Optional[str] = Field(
        None,
        description="Explanation when status is AMBIGUOUS.",
    )


class ReferenceMappingResult(BaseModel):
    """Complete reference-mapping outcome for the entire survey."""

    mapped: list[MappedReference] = Field(default_factory=list)
    uncited_references: list[ReferenceEntry] = Field(
        default_factory=list,
        description="References that appear in the list but were never cited.",
    )
    unmatched_citations: list[CitationMatch] = Field(
        default_factory=list,
        description="Citations that could not be matched to any reference.",
    )
    total_references: int = Field(..., ge=0)
    total_cited: int = Field(..., ge=0)
    total_uncited: int = Field(..., ge=0)
    total_unmatched_citations: int = Field(..., ge=0)


class PaperMetadata(BaseModel):
    """
    Metadata retrieved for one paper from an external source.

    All fields except `retrieval_source` are Optional because external
    APIs may not have complete information.  Missing fields must be
    represented as None — never fabricated.
    """

    title: Optional[str] = Field(None, description="Paper title from the external source.")
    authors: Optional[list[str]] = Field(None, description="List of author names.")
    year: Optional[int] = Field(None, description="Publication year.")
    venue: Optional[str] = Field(None, description="Journal or conference name.")
    doi: Optional[str] = Field(None, description="Digital Object Identifier.")
    abstract: Optional[str] = Field(None, description="Paper abstract, if available.")
    url: Optional[str] = Field(None, description="URL to the paper or its record.")
    retrieval_source: str = Field(
        ...,
        description="Which service provided this metadata, e.g. 'semantic_scholar'.",
    )
    retrieval_success: bool = Field(
        ...,
        description="True when metadata was successfully retrieved.",
    )
    retrieval_note: Optional[str] = Field(
        None,
        description="Explanation when retrieval was unsuccessful or partial.",
    )


class MetadataRetrievalResult(BaseModel):
    """Metadata retrieval outcome for one reference entry."""

    reference_index: int = Field(..., ge=1)
    reference_raw_text: str = Field(...)
    metadata: Optional[PaperMetadata] = Field(
        None,
        description="Retrieved metadata, or None if retrieval was not attempted or failed.",
    )


# ══════════════════════════════════════════════════════════════════════════════
# SECTION C — Analysis result models
# ══════════════════════════════════════════════════════════════════════════════


class ConfidenceLevel(str, Enum):
    """Confidence in a finding, expressed as a level."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class SupportLevel(str, Enum):
    """How strongly the evidence supports a claim."""

    NONE = "none"
    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"


class RecencyCategory(str, Enum):
    """
    Categorical recency classification for a paper.

    Avoids a simple "old = bad" rule.  A foundational paper from 1990
    may be more important than a recent paper on a peripheral topic.
    """

    RECENT = "recent"                   # published within ~5 years
    FOUNDATIONAL = "foundational"       # older; widely cited, core to the field
    OLDER_RELEVANT = "older_relevant"   # older but still applicable
    POTENTIALLY_OUTDATED = "potentially_outdated"  # older and possibly superseded
    UNKNOWN = "unknown"                 # year unavailable


class CoverageLevel(str, Enum):
    """Coverage level for a project topic."""

    MISSING = "missing"
    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"


class PaperRelevanceResult(BaseModel):
    """Relevance assessment for one paper relative to the student's project."""

    reference_index: int = Field(..., ge=1)
    support_level: SupportLevel = Field(..., description="How relevant this paper is.")
    reasoning: str = Field(..., description="Explanation of the relevance assessment.")
    evidence: list[Evidence] = Field(
        default_factory=list,
        description="Evidence items supporting this assessment.",
    )
    confidence: ConfidenceLevel = Field(
        ConfidenceLevel.MEDIUM,
        description="Confidence in this assessment.",
    )


class PaperRecencyResult(BaseModel):
    """Recency assessment for one paper."""

    reference_index: int = Field(..., ge=1)
    year: Optional[int] = Field(None, description="Publication year used for assessment.")
    category: RecencyCategory = Field(..., description="Recency classification.")
    reasoning: str = Field(..., description="Why this category was assigned.")


class PaperContribution(BaseModel):
    """
    What a paper contributes and where it falls short.

    Fields are Optional because the information may not be available from
    metadata/abstract alone.  is_inferred must be set honestly.
    """

    reference_index: int = Field(..., ge=1)
    contribution: Optional[str] = Field(
        None,
        description="What this paper contributes, if determinable.",
    )
    limitation: Optional[str] = Field(
        None,
        description="A known limitation of this paper, if determinable.",
    )
    relevance_to_project: Optional[str] = Field(
        None,
        description="How the contribution or limitation relates to the student's project.",
    )
    is_inferred: bool = Field(
        False,
        description=(
            "True when contribution/limitation was inferred by the model "
            "rather than stated explicitly in the paper's own text."
        ),
    )


class PaperAnalysisResult(BaseModel):
    """Combined per-paper analysis."""

    reference_index: int = Field(..., ge=1)
    reference_raw_text: str = Field(...)
    metadata: Optional[PaperMetadata] = Field(None)
    relevance: Optional[PaperRelevanceResult] = Field(None)
    recency: Optional[PaperRecencyResult] = Field(None)
    contribution: Optional[PaperContribution] = Field(None)


class TopicCoverageItem(BaseModel):
    """Coverage assessment for one project topic."""

    topic: str = Field(..., description="The project topic or technical area.")
    coverage_level: CoverageLevel = Field(..., description="How well the literature covers it.")
    supporting_references: list[int] = Field(
        default_factory=list,
        description="Reference indices of papers that address this topic.",
    )
    reasoning: str = Field(..., description="Explanation of the coverage assessment.")
    evidence: list[Evidence] = Field(default_factory=list)


class TopicAnalysisResult(BaseModel):
    """Full topic coverage report."""

    identified_topics: list[str] = Field(
        ...,
        description="Topics identified from the project's problem statement, objectives, and approach.",
    )
    coverage: list[TopicCoverageItem] = Field(
        ...,
        description="Coverage assessment for each identified topic.",
    )
    well_covered_topics: list[str] = Field(default_factory=list)
    weakly_covered_topics: list[str] = Field(default_factory=list)
    missing_topics: list[str] = Field(default_factory=list)


class ObjectiveAlignmentItem(BaseModel):
    """Alignment assessment for one project objective."""

    objective_index: int = Field(
        ...,
        ge=1,
        description="1-based index corresponding to the objective in the input list.",
    )
    objective_text: str = Field(..., description="The objective text.")
    support_level: SupportLevel = Field(
        ...,
        description="How strongly the literature supports this objective.",
    )
    supporting_references: list[int] = Field(
        default_factory=list,
        description="Reference indices of papers relevant to this objective.",
    )
    reasoning: str = Field(..., description="Explanation of the alignment assessment.")
    evidence: list[Evidence] = Field(default_factory=list)


class ObjectiveAlignmentResult(BaseModel):
    """Full objective alignment report — one item per objective."""

    alignments: list[ObjectiveAlignmentItem] = Field(...)
    strongly_supported: list[int] = Field(
        default_factory=list,
        description="Objective indices with strong literature support.",
    )
    weakly_supported: list[int] = Field(
        default_factory=list,
        description="Objective indices with weak or no literature support.",
    )


class ClaimedGapAssessment(BaseModel):
    """
    Assessment of the research gap explicitly claimed by the student.

    Only produced when `claimed_research_gap` is provided in the input.
    """

    claimed_gap_text: str = Field(..., description="The student's exact claimed gap text.")
    support_level: SupportLevel = Field(
        ...,
        description="Whether the literature supports the claimed gap.",
    )
    reasoning: str = Field(
        ...,
        description="Explanation of the assessment.  Must not auto-agree with the student.",
    )
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: ConfidenceLevel = Field(ConfidenceLevel.MEDIUM)


class DerivedGap(BaseModel):
    """
    A research gap identified by ReviewerLens independently of any student claim.

    Must include an evidence trail — not just an assertion.
    """

    description: str = Field(
        ...,
        description="Description of the identified gap.",
    )
    reasoning: str = Field(
        ...,
        description="Why this gap was identified: what is missing from the literature.",
    )
    related_objectives: list[int] = Field(
        default_factory=list,
        description="Objective indices that relate to this gap.",
    )
    related_topics: list[str] = Field(
        default_factory=list,
        description="Project topics that are not adequately covered.",
    )
    evidence: list[Evidence] = Field(default_factory=list)


class ResearchGapResult(BaseModel):
    """Full research-gap analysis, keeping claimed and derived gaps separate."""

    claimed_gap_assessment: Optional[ClaimedGapAssessment] = Field(
        None,
        description="Present only when the student supplied a claimed gap.",
    )
    derived_gaps: list[DerivedGap] = Field(
        default_factory=list,
        description="Gaps identified by ReviewerLens independently.",
    )


class Recommendation(BaseModel):
    """
    One actionable improvement recommendation.

    Recommendations must be traceable to specific findings.
    Generic advice like 'add more papers' is not acceptable.
    """

    issue_summary: str = Field(
        ...,
        description="Brief description of the weakness or gap this addresses.",
    )
    why_it_matters: str = Field(
        ...,
        description="Why this issue is relevant to the project's quality.",
    )
    suggested_action: str = Field(
        ...,
        description="Specific, actionable improvement the student can make.",
    )
    related_objective_indices: list[int] = Field(
        default_factory=list,
        description="Objectives this recommendation is relevant to.",
    )
    related_topics: list[str] = Field(
        default_factory=list,
        description="Topics this recommendation addresses.",
    )
    priority: str = Field(
        "medium",
        description="Suggested priority: 'high' | 'medium' | 'low'.",
    )


class ComponentScores(BaseModel):
    """
    Per-dimension scores on a 0–100 scale.

    All values are set by the deterministic scoring engine.
    The LLM does not set these directly.
    """

    relevance: float = Field(..., ge=0.0, le=100.0)
    recency: float = Field(..., ge=0.0, le=100.0)
    topic_coverage: float = Field(..., ge=0.0, le=100.0)
    objective_alignment: float = Field(..., ge=0.0, le=100.0)
    research_gap: float = Field(..., ge=0.0, le=100.0)
    overall: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Weighted composite of all component scores.",
    )


class LiteratureAnalysisResult(BaseModel):
    """
    Complete output of the Literature Survey Verification Agent.

    This is the primary contract between Gate 2 and the eventual
    faculty-facing presentation layer (Gate 3).

    Every significant field traces back to evidence rather than
    presenting unsupported conclusions.
    """

    # ── Input echo ────────────────────────────────────────────────────────────
    project_title: str = Field(..., description="Echoed from input for context.")

    # ── Pipeline results ──────────────────────────────────────────────────────
    citation_extraction: CitationExtractionResult = Field(...)
    reference_mapping: ReferenceMappingResult = Field(...)
    paper_analyses: list[PaperAnalysisResult] = Field(
        ...,
        description="One entry per reference that was analysed.",
    )
    topic_analysis: TopicAnalysisResult = Field(...)
    objective_alignment: ObjectiveAlignmentResult = Field(...)
    research_gap: ResearchGapResult = Field(...)
    recommendations: list[Recommendation] = Field(default_factory=list)

    # ── Scoring ───────────────────────────────────────────────────────────────
    scores: ComponentScores = Field(...)

    # ── Pipeline diagnostics ──────────────────────────────────────────────────
    analysis_warnings: list[str] = Field(
        default_factory=list,
        description=(
            "Non-fatal issues encountered during analysis, e.g. "
            "'metadata unavailable for 3 references'."
        ),
    )
