// ─────────────────────────────────────────────────────────────────────────────
// Literature Agent types — mirrors backend Pydantic schemas exactly.
// No logic here: types only.
// ─────────────────────────────────────────────────────────────────────────────

export type SupportLevel   = 'none' | 'weak' | 'moderate' | 'strong'
export type CoverageLevel  = 'missing' | 'weak' | 'moderate' | 'strong'
export type RecencyCategory =
  | 'recent' | 'foundational' | 'older_relevant' | 'potentially_outdated' | 'unknown'
export type ConfidenceLevel = 'low' | 'medium' | 'high'
export type EvidenceSource  =
  | 'project_input' | 'survey_text' | 'reference_entry'
  | 'paper_metadata' | 'paper_abstract' | 'model_inference'
export type SectionStatus  = 'found' | 'partial' | 'ambiguous' | 'not_found'
export type ContextStatus  = 'extracted' | 'inferred' | 'missing' | 'manual'

export interface Evidence {
  source: EvidenceSource
  content: string
  location?: string | null
  is_inference: boolean
}

export interface ComponentScores {
  relevance: number
  recency: number
  topic_coverage: number
  objective_alignment: number
  research_gap: number
  overall: number
}

export interface CitationMatch {
  raw_citation: string
  citation_type: string
  resolved_indices: number[]
  char_offset?: number | null
  surrounding_context?: string | null
}

export interface CitationExtractionResult {
  citations: CitationMatch[]
  total_found: number
  unique_reference_indices: number[]
}

export interface MappedReference {
  citation_raw: string
  status: 'matched' | 'unmatched' | 'ambiguous' | 'uncited'
  reference_index?: number | null
  reference_raw_text?: string | null
  ambiguity_note?: string | null
}

export interface ReferenceMappingResult {
  mapped: MappedReference[]
  uncited_references: { index?: number | null; raw_text: string }[]
  unmatched_citations: CitationMatch[]
  total_references: number
  total_cited: number
  total_uncited: number
  total_unmatched_citations: number
}

export interface PaperMetadata {
  title?: string | null
  authors?: string[] | null
  year?: number | null
  venue?: string | null
  doi?: string | null
  abstract?: string | null
  url?: string | null
  retrieval_source: string
  retrieval_success: boolean
  retrieval_note?: string | null
}

export interface PaperRelevanceResult {
  reference_index: number
  support_level: SupportLevel
  reasoning: string
  evidence: Evidence[]
  confidence: ConfidenceLevel
}

export interface PaperRecencyResult {
  reference_index: number
  year?: number | null
  category: RecencyCategory
  reasoning: string
}

export interface PaperContribution {
  reference_index: number
  contribution?: string | null
  limitation?: string | null
  relevance_to_project?: string | null
  is_inferred: boolean
}

export interface PaperAnalysisResult {
  reference_index: number
  reference_raw_text: string
  metadata?: PaperMetadata | null
  relevance?: PaperRelevanceResult | null
  recency?: PaperRecencyResult | null
  contribution?: PaperContribution | null
}

export interface TopicCoverageItem {
  topic: string
  coverage_level: CoverageLevel
  supporting_references: number[]
  reasoning: string
  evidence: Evidence[]
}

export interface TopicAnalysisResult {
  identified_topics: string[]
  coverage: TopicCoverageItem[]
  well_covered_topics: string[]
  weakly_covered_topics: string[]
  missing_topics: string[]
}

export interface ObjectiveAlignmentItem {
  objective_index: number
  objective_text: string
  support_level: SupportLevel
  supporting_references: number[]
  reasoning: string
  evidence: Evidence[]
}

export interface ObjectiveAlignmentResult {
  alignments: ObjectiveAlignmentItem[]
  strongly_supported: number[]
  weakly_supported: number[]
}

export interface ClaimedGapAssessment {
  claimed_gap_text: string
  support_level: SupportLevel
  reasoning: string
  evidence: Evidence[]
  confidence: ConfidenceLevel
}

export interface DerivedGap {
  description: string
  reasoning: string
  related_objectives: number[]
  related_topics: string[]
  evidence: Evidence[]
}

export interface ResearchGapResult {
  claimed_gap_assessment?: ClaimedGapAssessment | null
  derived_gaps: DerivedGap[]
}

export interface Recommendation {
  issue_summary: string
  why_it_matters: string
  suggested_action: string
  related_objective_indices: number[]
  related_topics: string[]
  priority: 'high' | 'medium' | 'low'
}

export interface LiteratureAnalysisResult {
  project_title: string
  citation_extraction: CitationExtractionResult
  reference_mapping: ReferenceMappingResult
  paper_analyses: PaperAnalysisResult[]
  topic_analysis: TopicAnalysisResult
  objective_alignment: ObjectiveAlignmentResult
  research_gap: ResearchGapResult
  recommendations: Recommendation[]
  scores: ComponentScores
  analysis_warnings: string[]
}

// ── Gate 3 additions ─────────────────────────────────────────────────────────

export interface SectionIdentificationResult {
  status: SectionStatus
  section_text?: string | null
  heading_found?: string | null
  start_page?: number | null
  end_page?: number | null
  confidence_note?: string | null
  method_used: string
}

export interface ProjectContextField {
  value?: string | null
  status: ContextStatus
  source_pages: number[]
  confidence_note?: string | null
}

export interface ProjectContext {
  title: ProjectContextField
  problem_statement: ProjectContextField
  objectives: ProjectContextField[]
  proposed_approach: ProjectContextField
  extraction_notes: string[]
}

export interface PdfAnalysisResponse {
  filename: string
  section_identification: SectionIdentificationResult
  project_context: ProjectContext
  analysis: LiteratureAnalysisResult
  pipeline_warnings: string[]
}
