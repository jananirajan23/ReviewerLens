// ─────────────────────────────────────────────────────────────────────────────
// Architecture Agent (Agent 2) types — mirrors backend Pydantic schemas exactly.
// No logic here: types only.
// ─────────────────────────────────────────────────────────────────────────────

export type DiagramDetectionStatus = 'architecture' | 'uncertain' | 'not_found'
export type VerificationStatus = 'consistent' | 'inconsistent' | 'insufficient_evidence' | 'llm_error'

// ── Component and Connection Evidence ────────────────────────────────────────

export interface ComponentEvidence {
  id: string
  raw_text: string
  normalized_text: string
  bbox: number[]  // [x1, y1, x2, y2]
  center: number[]  // [x, y]
  visual_region: string
  ocr_confidence: number
  component_confidence: number
}

export interface ConnectionEvidence {
  source: string
  target: string
  direction: 'forward' | 'bidirectional' | 'unknown'
  confidence: number
  evidence_type: string
}

export interface EvidenceQuality {
  ocr: number
  components: number
  connectivity: number
  overall: number
}

export interface StructuredEvidence {
  diagram: {
    page: number
    image_width: number
    image_height: number
  }
  components: ComponentEvidence[]
  connections: ConnectionEvidence[]
  extraction_summary: {
    total_components: number
    labeled_components: number
    unlabeled_components: number
    total_connections: number
    ocr_method: string
  }
  evidence_quality: EvidenceQuality
  extraction_warnings: string[]
}

// ── Verification Results ─────────────────────────────────────────────────────

export interface ComponentMatch {
  paper_name: string
  diagram_component: string | null
  confidence: number
  reasoning: string
}

export interface VerificationResult {
  status: VerificationStatus
  status_label: string // "CONSISTENT" | "INCONSISTENT" | "INSUFFICIENT EVIDENCE" | "LLM ERROR"
  status_reasoning: string // Clear explanation of why this status was assigned
  confidence: number
  matched_components: ComponentMatch[]
  potentially_missing: Array<{
    component: string
    reasoning: string
  }>
  potentially_extra: Array<{
    component: string
    text: string
    reasoning: string
  }>
  relationship_findings: Array<{
    finding: string
    evidence: string
  }>
  uncertain_findings: string[] // Architecture findings only, NOT LLM errors
  llm_reasoning: string
  evidence_assessment: string
  llm_error?: string // LLM/API error message if verification failed technically
}

// ── Diagram Detection and Analysis ───────────────────────────────────────────

export interface DiagramCandidate {
  diagram_id: string
  page: number
  detection_status: DiagramDetectionStatus
  confidence: number
  caption: string | null
  context: string | null
  detection_notes: string[]
}

export interface DiagramAnalysis {
  diagram_candidate: DiagramCandidate
  image_base64: string | null
  evidence: StructuredEvidence
  verification: VerificationResult
  analysis_warnings: string[]
}

// ── API Response ─────────────────────────────────────────────────────────────

export interface ArchitectureAnalysisResponse {
  filename: string
  total_pages: number
  diagrams_detected: number
  diagram_analyses: DiagramAnalysis[]
  pipeline_warnings: string[]
  processing_summary: {
    total_candidates?: number
    architecture_diagrams?: number
    successfully_analyzed?: number
    failed_analyses?: number
    average_evidence_quality?: number
    uncertain_candidates?: number
  }
}
