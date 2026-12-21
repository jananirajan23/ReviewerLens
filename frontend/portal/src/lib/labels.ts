import type {
  ActionStatus, AgentStatus, FindingSource, Lifecycle, ProjectStatus, Role, Severity, Stage,
} from '../api/types'

export type Tone = 'strong' | 'moderate' | 'weak' | 'none' | 'missing' | 'info' | 'warn' | 'muted'
type Labelled<K extends string> = Record<K, { label: string; tone: Tone }>

export const STAGES: Stage[] = ['R0', 'R1', 'R2', 'FINAL']
export const STAGE_LABEL: Record<Stage, string> = { R0: 'R0', R1: 'R1', R2: 'R2', FINAL: 'Final' }

export const ROLE_LABEL: Record<Role, string> = { student: 'Student', faculty: 'Faculty', admin: 'Administrator' }

export const PROJECT_STATUS: Labelled<ProjectStatus> = {
  draft: { label: 'Draft', tone: 'muted' },
  in_review: { label: 'In review', tone: 'info' },
  needs_revision: { label: 'Needs revision', tone: 'warn' },
  approved: { label: 'Approved', tone: 'strong' },
  archived: { label: 'Archived', tone: 'muted' },
}

export const LIFECYCLE: Labelled<Lifecycle> = {
  queued: { label: 'Waiting to start', tone: 'muted' },
  running: { label: 'Evaluating', tone: 'info' },
  completed: { label: 'Evaluation finished', tone: 'info' },
  failed: { label: 'Evaluation failed', tone: 'weak' },
}

export const AGENT_STATUS: Labelled<AgentStatus> = {
  completed: { label: 'Evaluated', tone: 'info' },
  partial: { label: 'Partly evaluated', tone: 'warn' },
  needs_manual_verification: { label: 'Needs manual check', tone: 'warn' },
  failed: { label: 'Failed', tone: 'weak' },
  skipped_missing_inputs: { label: 'Skipped: missing section', tone: 'warn' },
  not_applicable: { label: 'Not applicable', tone: 'muted' },
}

/** One label for a run: its lifecycle until it finishes, then the overall evaluation status. */
export function runStatus(lifecycle: Lifecycle, aggregate: AgentStatus | null) {
  return lifecycle === 'completed' && aggregate ? AGENT_STATUS[aggregate] : LIFECYCLE[lifecycle]
}
export const isActive = (lifecycle: Lifecycle | null | undefined) => lifecycle === 'queued' || lifecycle === 'running'

export const SOURCE_LABEL: Record<FindingSource, string> = {
  agent1: 'Literature survey',
  agent2av: 'Architecture',
  agent2ma: 'Module alignment',
}

export const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low', 'info']
export const SEVERITY: Labelled<Severity> = {
  critical: { label: 'Critical', tone: 'weak' },
  high: { label: 'High', tone: 'weak' },
  medium: { label: 'Medium', tone: 'moderate' },
  low: { label: 'Low', tone: 'none' },
  info: { label: 'Note', tone: 'info' },
}

export const ACTION_STATUS: Labelled<ActionStatus> = {
  open: { label: 'Open', tone: 'warn' },
  in_progress: { label: 'In progress', tone: 'info' },
  submitted: { label: 'Submitted for verification', tone: 'moderate' },
  resolved: { label: 'Resolved', tone: 'strong' },
  rejected: { label: 'Withdrawn', tone: 'muted' },
}
export const TRANSITION_LABEL: Record<ActionStatus, string> = {
  in_progress: 'Start work',
  submitted: 'Submit for verification',
  resolved: 'Mark resolved',
  rejected: 'Withdraw action',
  open: 'Reopen',
}
export const isClosed = (status: ActionStatus) => status === 'resolved' || status === 'rejected'

/** "stage.advanced" or "older_relevant" → "Stage advanced", "Older relevant". */
export function humanise(value: string): string {
  const text = value.replace(/[._-]+/g, ' ').trim()
  return text ? text[0].toUpperCase() + text.slice(1) : ''
}

const dateFormat = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const dateTimeFormat = new Intl.DateTimeFormat(undefined, {
  day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
})
const format = (f: Intl.DateTimeFormat, iso: string | null) => {
  const date = iso ? new Date(iso) : null
  return date && !Number.isNaN(date.getTime()) ? f.format(date) : '—'
}
export const formatDate = (iso: string | null) => format(dateFormat, iso)
export const formatDateTime = (iso: string | null) => format(dateTimeFormat, iso)

export function formatDuration(ms: number): string {
  const seconds = Math.round(ms / 1000)
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`
}
export const formatSize = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
