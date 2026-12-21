/**
 * API contract for the ReviewerLens platform (backend/app/portal/).
 * All timestamps are ISO-8601 strings. All ids are UUID strings.
 */

export type Role = 'student' | 'faculty' | 'admin'
export type Stage = 'R0' | 'R1' | 'R2' | 'FINAL'
/** What was checked; 'full' is a review of every part, from before separate checks. */
export type ReviewKind = 'literature' | 'architecture' | 'full'
export type ProjectStatus = 'draft' | 'in_review' | 'needs_revision' | 'approved' | 'archived'
export type Lifecycle = 'queued' | 'running' | 'completed' | 'failed'
export type AgentStatus =
  | 'completed' | 'partial' | 'needs_manual_verification'
  | 'failed' | 'skipped_missing_inputs' | 'not_applicable'
export type FindingSource = 'agent1' | 'agent2av' | 'agent2ma'
export type Severity = 'info' | 'low' | 'medium' | 'high' | 'critical'
export type ActionStatus = 'open' | 'in_progress' | 'submitted' | 'resolved' | 'rejected'

/** Error body: { detail: { detail: string, error_code: string } }; FastAPI
 *  validation errors (422) instead carry detail: [{ loc, msg, type }]. */
export interface ApiErrorBody {
  detail: { detail: string; error_code: string } | { loc: (string | number)[]; msg: string }[]
}

export interface User {
  id: string
  email: string
  display_name: string
  role: Role
  is_active: boolean
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user: User
}

export interface TeamMember { id: string; email: string; display_name: string; joined_at: string }
export interface Team { id: string; name: string; created_by: string; members: TeamMember[] }

export interface StageState {
  stage: Stage
  order_index: number
  /** Which evaluations run at this stage. */
  agent1: boolean
  agent2_av: boolean
  agent2_ma: boolean
  unlocked: boolean
  /** Why it is locked; null when unlocked. */
  locked_reason: string | null
  submission_count: number
  latest_run_id: string | null
  latest_lifecycle: Lifecycle | null
  latest_aggregate: AgentStatus | null
  /** Corrective actions on this stage's findings still blocking later stages. */
  blocking_actions: number
}

export interface ProjectSummary {
  id: string
  title: string
  status: ProjectStatus
  current_stage: Stage
  department: string | null
  program: string | null
  team_id: string
  team_name: string
  open_actions: number
  latest_submission_at: string | null
  created_at: string
}

export interface ProjectDetail extends ProjectSummary {
  team: Team
  stages: StageState[]
  /** Next stage faculty can advance to, and whether the rules allow it now. */
  next_stage: Stage | null
  can_advance: boolean
  can_approve: boolean
  /** Why can_advance / can_approve is false; null when permitted. */
  progression_note: string | null
}

export interface Workspace { team: Team | null; project: ProjectDetail | null }

export interface SubmissionSummary {
  id: string
  project_id: string
  stage: Stage
  attempt_no: number
  original_filename: string
  file_size_bytes: number
  submitted_at: string
  submitted_by_name: string
  ingestion_status: 'pending' | 'succeeded' | 'failed'
  run_id: string
  lifecycle_status: Lifecycle
  aggregate_status: AgentStatus | null
  findings_count: number
  kind: ReviewKind
  score: number | null
}

export interface ProjectFeedback {
  id: string
  author_name: string
  body: string
  created_at: string
  run_id: string
  kind: ReviewKind
  original_filename: string
  /** The finding it is about, or null for feedback on the whole report. */
  finding_summary: string | null
}

/** Parts and overall are 0-100, or null when they could not be assessed. */
export interface Score {
  overall: number | null
  note: string | null
  parts: { label: string; score: number | null; weight: number; explanation: string }[]
}

export interface SubmissionAccepted { submission_id: string; run_id: string; poll_url: string }

export interface AgentResult<P> {
  status: AgentStatus
  applicable: boolean
  reason: string | null
  warnings: string[]
  payload_schema_version: string
  payload: P | null
}

export type SupportLevel = 'none' | 'weak' | 'moderate' | 'strong'

/** Backend: app/schemas/review.py Agent1PreviewPayload (types in app/schemas/literature.py). */
export interface Agent1Payload {
  project_title: string
  citation_extraction: Record<string, unknown>
  reference_mapping: Record<string, unknown>
  paper_analyses: {
    reference_index: number
    reference_raw_text: string
    metadata: Record<string, unknown> | null
    relevance: { support_level: SupportLevel; reasoning: string } | null
    recency: { year: number | null; category: string; reasoning: string } | null
    contribution: { contribution: string | null; limitation: string | null; relevance_to_project: string | null; is_inferred: boolean } | null
  }[]
  topic_analysis: {
    identified_topics: string[]
    coverage: { topic: string; coverage_level: 'missing' | 'weak' | 'moderate' | 'strong'; supporting_references: number[]; reasoning: string }[]
  }
  objective_alignment: {
    alignments: { objective_index: number; objective_text: string; support_level: SupportLevel; supporting_references: number[]; reasoning: string }[]
  }
  research_gap: {
    claimed_gap_assessment: { claimed_gap_text: string; support_level: SupportLevel; reasoning: string } | null
    derived_gaps: { description: string; reasoning: string; related_objectives: number[]; related_topics: string[] }[]
  }
  recommendations: { issue_summary: string; why_it_matters: string; suggested_action: string; priority: string }[]
  analysis_warnings: string[]
}

/** Backend: Agent2AvPayload; diagram_analyses items are app/schemas/architecture.py DiagramAnalysis
 *  (same shape as DiagramAnalysis in src/modules/architecture/types, image_base64 is null). */
export interface Agent2AvPayload {
  diagrams_detected: number
  diagram_analyses: Record<string, unknown>[]
  pipeline_warnings: string[]
  processing_summary: Record<string, unknown>
}

/** Backend: ModuleAlignmentResult. Module indices are 1-based into `modules`. */
export interface Agent2MaPayload {
  project_title: string
  objectives: string[]
  modules: string[]
  alignments: { objective_index: number; objective_text: string; support_level: SupportLevel; supporting_modules: number[]; reasoning: string }[]
  unmatched_modules: number[]
  analysis_warnings: string[]
}

export interface ReviewRun {
  id: string
  submission_id: string
  project_id: string
  project_title: string
  stage: Stage
  attempt_no: number
  original_filename: string
  lifecycle_status: Lifecycle
  aggregate_status: AgentStatus | null
  processing_warnings: string[]
  queued_at: string
  started_at: string | null
  completed_at: string | null
  duration_ms: number | null
  last_error: string | null
  can_retry: boolean
  /** null until the run has completed. */
  agent1: AgentResult<Agent1Payload> | null
  agent2_av: (AgentResult<Agent2AvPayload> & { diagrams_detected: number }) | null
  agent2_ma: AgentResult<Agent2MaPayload> | null
  findings_count: number
  kind: ReviewKind
  score: Score | null
}

export interface Feedback {
  id: string
  run_id: string | null
  finding_id: string | null
  author_name: string
  author_id: string
  body: string
  created_at: string
}

export interface CorrectiveAction {
  id: string
  finding_id: string
  finding_summary: string
  finding_severity: Severity
  finding_source: FindingSource
  run_id: string
  stage: Stage
  /** The faculty instruction (from the linked feedback). */
  instruction: string | null
  assigned_to: string
  assigned_to_name: string
  status: ActionStatus
  resolution_submission_id: string | null
  due_at: string | null
  closed_at: string | null
  created_at: string
  /** Statuses the current user may move this action to now. */
  allowed_transitions: ActionStatus[]
}

export interface Finding {
  id: string
  run_id: string
  source: FindingSource
  severity: Severity
  summary: string
  /** Always has `category`; usually `reasoning` and/or `suggested_action` strings. */
  detail: { category: string; reasoning?: string; suggested_action?: string; [k: string]: unknown }
  is_dismissed: boolean
  created_at: string
  feedback: Feedback[]
  corrective_actions: CorrectiveAction[]
}

export interface TimelineEvent {
  id: string
  action: string
  actor_name: string | null
  created_at: string
  submission_id: string | null
  run_id: string | null
  details: Record<string, unknown> | null
}

export interface FacultyScope {
  id: string
  faculty_id: string
  faculty_name: string
  faculty_email: string
  department: string | null
  program: string | null
}

/*
 * Endpoints (JSON unless noted; Bearer access token on everything except auth/*):
 *
 * POST   /api/auth/register            { email, password, display_name }          → 201 TokenResponse (always a student)
 * POST   /api/auth/login               { email, password }                        → TokenResponse
 * POST   /api/auth/refresh             (HttpOnly cookie, no body)                 → TokenResponse
 * POST   /api/auth/logout              (HttpOnly cookie, no body)                 → 204
 * GET    /api/auth/me                                                             → User
 * POST   /api/auth/change-password     { current_password, new_password }         → TokenResponse
 *        Passwords: 10–128 characters.
 *
 * GET    /api/my/workspace             student only                               → Workspace
 * POST   /api/teams                    { name }                                   → 201 Team
 * POST   /api/teams/{id}/members       { email }                                  → Team
 * DELETE /api/teams/{id}/members/{user_id}                                        → 204
 * POST   /api/projects                 { title, department?, program? }           → 201 ProjectDetail
 * PATCH  /api/projects/{id}            { title?, department?, program? } students, draft only → ProjectDetail
 * GET    /api/projects                 ?status= &stage=  (role-scoped)            → ProjectSummary[]
 * GET    /api/projects/{id}                                                       → ProjectDetail
 * GET    /api/projects/{id}/submissions                                           → SubmissionSummary[]
 * GET    /api/projects/{id}/corrective-actions                                    → CorrectiveAction[]
 * GET    /api/projects/{id}/timeline                                              → TimelineEvent[]
 * POST   /api/projects/{id}/advance    faculty/admin                              → ProjectDetail
 * POST   /api/projects/{id}/approve    faculty/admin                              → ProjectDetail
 *
 * POST   /api/submissions              multipart: project_id, stage, file, and optional
 *                                      project_title, problem_statement, objectives (newline-separated),
 *                                      proposed_approach, claimed_research_gap    → 202 SubmissionAccepted
 *        error_codes: DUPLICATE_SUBMISSION 409, STAGE_NOT_UNLOCKED 409,
 *        INVALID_EXTENSION / INVALID_PDF 400, FILE_TOO_LARGE 413
 * GET    /api/submissions/{id}/file                                               → application/pdf
 * GET    /api/review-runs/{id}         polling channel                            → ReviewRun
 * POST   /api/review-runs/{id}/retry   when can_retry                             → ReviewRun
 * GET    /api/review-runs/{id}/findings                                           → Finding[]
 * GET    /api/review-runs/{id}/feedback      run-level feedback                   → Feedback[]
 * POST   /api/review-runs/{id}/feedback      { body } faculty/admin               → 201 Feedback
 * POST   /api/findings/{id}/feedback         { body } faculty/admin               → 201 Feedback
 * PATCH  /api/findings/{id}                  { is_dismissed } faculty/admin       → Finding
 * POST   /api/findings/{id}/corrective-actions
 *                                            { instruction, assigned_to, due_at? } faculty/admin → 201 CorrectiveAction
 * PATCH  /api/corrective-actions/{id}        { status, resolution_submission_id? } → CorrectiveAction
 *
 * GET    /api/admin/users                                                         → User[]
 * POST   /api/admin/users              { email, display_name, role, password }    → 201 User
 * PATCH  /api/admin/users/{id}         { is_active?, role?, new_password? }       → User
 * GET    /api/admin/faculty-scopes                                                → FacultyScope[]
 * POST   /api/admin/faculty-scopes     { faculty_id, department?, program? }      → 201 FacultyScope
 * DELETE /api/admin/faculty-scopes/{id}                                           → 204
 */
