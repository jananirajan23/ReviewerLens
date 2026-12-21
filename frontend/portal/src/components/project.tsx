import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints'
import { openPdf } from '../api/client'
import type { ProjectDetail, StageState, SubmissionSummary, Team, TimelineEvent } from '../api/types'
import { useAction } from '../lib/hooks'
import {
  PROJECT_STATUS, STAGE_LABEL, formatDateTime, formatSize, humanise, isActive, runStatus,
} from '../lib/labels'
import { Badge, ConfirmButton, Empty, Field, FormError, Panel, TableWrap } from './ui'

export function ProjectHeading({ project }: { project: ProjectDetail }) {
  const facts = [project.team_name, project.department, project.program].filter(Boolean).join(' · ')
  return (
    <header className="page-head">
      <div>
        <h1>{project.title}</h1>
        <p className="muted">{facts}</p>
      </div>
      <Badge {...PROJECT_STATUS[project.status]} />
    </header>
  )
}

const evaluationsAt = (s: StageState) =>
  [s.agent1 && 'Literature survey', s.agent2_av && 'Architecture', s.agent2_ma && 'Module alignment']
    .filter(Boolean).join(', ')

export function StageTracker({ project }: { project: ProjectDetail }) {
  const stages = [...project.stages].sort((a, b) => a.order_index - b.order_index)
  return (
    <ol className="stages" aria-label="Review stages">
      {stages.map(s => {
        const current = s.stage === project.current_stage
        return (
          <li key={s.stage} className={`stage ${s.unlocked ? '' : 'stage-locked'} ${current ? 'stage-current' : ''}`}
            aria-current={current ? 'step' : undefined}>
            <div className="stage-top">
              <h3>{STAGE_LABEL[s.stage]}</h3>
              <span className="stage-flag">{current ? 'Current stage' : s.unlocked ? 'Unlocked' : 'Locked'}</span>
            </div>
            <p className="small muted">Checks: {evaluationsAt(s)}</p>
            {s.latest_lifecycle
              ? <div className="stage-status"><Badge {...runStatus(s.latest_lifecycle, s.latest_aggregate)} /></div>
              : s.unlocked && <p className="small">No submission yet</p>}
            {!s.unlocked && s.locked_reason && <p className="small">{s.locked_reason}</p>}
            {s.blocking_actions > 0 && (
              <p className="small blocking">
                {s.blocking_actions} corrective {s.blocking_actions === 1 ? 'action blocks' : 'actions block'} later stages
              </p>
            )}
            {s.latest_run_id && (
              <Link className="small" to={`/runs/${s.latest_run_id}`}>
                {isActive(s.latest_lifecycle) ? 'Follow evaluation' : 'View latest result'}
                <span className="sr-only"> for {STAGE_LABEL[s.stage]}</span>
              </Link>
            )}
          </li>
        )
      })}
    </ol>
  )
}

export function PdfButton({ submissionId, filename, label = 'Open PDF' }: { submissionId: string; filename: string; label?: string }) {
  const { busy, error, run } = useAction()
  return (
    <>
      <button type="button" className="btn btn-small" disabled={busy} title={filename}
        onClick={() => run(() => openPdf(`/api/submissions/${submissionId}/file`, filename))}>
        {busy ? 'Opening…' : label}<span className="sr-only">: {filename}</span>
      </button>
      {error && <span className="inline-error" role="alert">{error}</span>}
    </>
  )
}

export function SubmissionsTable({ submissions }: { submissions: SubmissionSummary[] }) {
  if (!submissions.length) return <Empty>No reports have been submitted yet.</Empty>
  const rows = [...submissions].sort((a, b) => b.submitted_at.localeCompare(a.submitted_at))
  return (
    <TableWrap label="Submissions">
      <table>
        <thead>
          <tr>
            <th scope="col">Stage</th><th scope="col">Report</th><th scope="col">Submitted</th>
            <th scope="col">Evaluation</th><th scope="col">Findings</th><th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map(s => (
            <tr key={s.id}>
              <td className="nowrap">{STAGE_LABEL[s.stage]}, attempt {s.attempt_no}</td>
              <td><span className="filename">{s.original_filename}</span><span className="small muted block">{formatSize(s.file_size_bytes)}</span></td>
              <td>{formatDateTime(s.submitted_at)}<span className="small muted block">{s.submitted_by_name}</span></td>
              <td>
                <Badge {...runStatus(s.lifecycle_status, s.aggregate_status)} />
                {s.ingestion_status === 'failed' && <span className="small muted block">The PDF could not be read</span>}
              </td>
              <td>{s.lifecycle_status === 'completed' ? s.findings_count : '—'}</td>
              <td>
                <div className="row">
                  <Link to={`/runs/${s.run_id}`}>View result</Link>
                  <PdfButton submissionId={s.id} filename={s.original_filename} label="PDF" />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  )
}

/** With `meId` (a student in the team) members can be added; the creator removes others, anyone else can leave. */
export function TeamPanel({ team, meId, onChanged }: { team: Team; meId?: string; onChanged?: () => Promise<unknown> }) {
  const [email, setEmail] = useState('')
  const { busy, error, run } = useAction()

  async function add(e: FormEvent) {
    e.preventDefault()
    const added = await run(async () => {
      await api.addMember(team.id, email.trim())
      await onChanged?.()
    })
    if (added) setEmail('')
  }

  return (
    <Panel title="Team" aside={<span className="muted small">{team.name}</span>}>
      <ul className="plain-list">
        {team.members.map(m => (
          <li key={m.id} className="split">
            <div className="grow">
              <strong>{m.display_name}</strong>{m.id === team.created_by && <span className="muted small"> (team creator)</span>}
              <span className="small muted block wrap">{m.email}</span>
            </div>
            {meId && m.id !== team.created_by && (m.id === meId || meId === team.created_by) && (
              <ConfirmButton className="btn btn-small" onConfirm={async () => { await api.removeMember(team.id, m.id); await onChanged?.() }}
                {...(m.id === meId
                  ? { label: 'Leave', title: 'Leave this team?', confirmLabel: 'Leave team', message: 'You will lose access to this team’s project and results.' }
                  : { label: 'Remove', title: `Remove ${m.display_name}?`, confirmLabel: 'Remove member', message: 'They will lose access to this team’s project and results.' })} />
            )}
          </li>
        ))}
      </ul>
      {meId && (
        <form onSubmit={add} className="stack form-divider">
          <Field label="Add a member by email" type="email" required value={email} onChange={e => setEmail(e.target.value)}
            hint="They need a ReviewerLens student account first." />
          <FormError error={error} />
          <div><button className="btn" disabled={busy || !email.trim()}>{busy ? 'Adding…' : 'Add member'}</button></div>
        </form>
      )}
    </Panel>
  )
}

function eventFacts(details: Record<string, unknown> | null): string {
  return Object.entries(details ?? {})
    .filter(([k, v]) => !/(^|_)ids?$/.test(k) && ['string', 'number', 'boolean'].includes(typeof v) && v !== '')
    .map(([k, v]) => `${humanise(k)}: ${typeof v === 'boolean' ? (v ? 'yes' : 'no') : typeof v === 'string' && /^[a-z]+(_[a-z]+)+$/.test(v) ? humanise(v) : v}`)
    .join(' · ')
}

export function Timeline({ events }: { events: TimelineEvent[] }) {
  if (!events.length) return <Empty>No activity recorded yet.</Empty>
  return (
    <ol className="timeline">
      {[...events].sort((a, b) => b.created_at.localeCompare(a.created_at)).map(e => {
        const facts = eventFacts(e.details)
        return (
          <li key={e.id}>
            <div><strong>{humanise(e.action)}</strong>{e.run_id && <> · <Link to={`/runs/${e.run_id}`}>View result</Link></>}</div>
            <div className="small muted">{e.actor_name ?? 'System'}, <time dateTime={e.created_at}>{formatDateTime(e.created_at)}</time></div>
            {facts && <div className="small wrap">{facts}</div>}
          </li>
        )
      })}
    </ol>
  )
}
