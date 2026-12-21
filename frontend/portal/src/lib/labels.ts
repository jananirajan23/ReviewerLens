import type {
  AgentStatus, FindingSource, Lifecycle, ReviewKind, Role, Severity,
} from '../api/types'

export type Tone = 'strong' | 'moderate' | 'weak' | 'none' | 'missing' | 'info' | 'warn' | 'muted'
type Labelled<K extends string> = Record<K, { label: string; tone: Tone }>

export const KIND_LABEL: Record<ReviewKind, string> = {
  literature: 'Literature survey', architecture: 'Architecture diagrams', full: 'Full report',
}

export const ROLE_LABEL: Record<Role, string> = { student: 'Student', faculty: 'Faculty', admin: 'Administrator' }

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

/** "older_relevant" → "Older relevant". */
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
