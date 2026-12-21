import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints'
import { openPdf } from '../api/client'
import type { SubmissionSummary, Team } from '../api/types'
import { useAction, useLoad } from '../lib/hooks'
import { KIND_LABEL, formatDateTime, formatSize, runStatus } from '../lib/labels'
import { Badge, ConfirmButton, Empty, Field, FormError, LoadedView, Panel, TableWrap } from './ui'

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

export function ResultsTable({ results, showKind }: { results: SubmissionSummary[]; showKind?: boolean }) {
  const rows = [...results].sort((a, b) => b.submitted_at.localeCompare(a.submitted_at))
  return (
    <TableWrap label="Results">
      <table>
        <thead>
          <tr>
            {showKind && <th scope="col">Checked</th>}
            <th scope="col">Report</th><th scope="col">Uploaded</th><th scope="col">Status</th>
            <th scope="col">Score</th><th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.id}>
              {showKind && <td>{KIND_LABEL[r.kind]}</td>}
              <td><span className="filename">{r.original_filename}</span><span className="small muted block">{formatSize(r.file_size_bytes)}</span></td>
              <td>{formatDateTime(r.submitted_at)}<span className="small muted block">{r.submitted_by_name}</span></td>
              <td><Badge {...runStatus(r.lifecycle_status, r.aggregate_status)} /></td>
              <td className="nowrap">{r.score === null ? '—' : <><strong>{r.score}</strong> / 100</>}</td>
              <td>
                <div className="row">
                  <Link to={`/runs/${r.run_id}`}>View result<span className="sr-only"> for {r.original_filename}</span></Link>
                  <PdfButton submissionId={r.id} filename={r.original_filename} label="PDF" />
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableWrap>
  )
}

export function ProjectFeedbackPanel({ projectId, empty }: { projectId: string; empty: string }) {
  const feedback = useLoad(() => api.feedback(projectId), projectId)
  return (
    <Panel title="Faculty feedback">
      <LoadedView source={feedback}>
        {items => items.length ? (
          <ul className="plain-list">
            {items.map(f => (
              <li key={f.id}>
                <p className="small muted"><strong>{f.author_name}</strong>, <time dateTime={f.created_at}>{formatDateTime(f.created_at)}</time></p>
                <p className="prewrap">{f.body}</p>
                {f.finding_summary && <p className="small wrap"><strong>About:</strong> {f.finding_summary}</p>}
                <p className="small wrap"><Link to={`/runs/${f.run_id}`}>{KIND_LABEL[f.kind]}: {f.original_filename}</Link></p>
              </li>
            ))}
          </ul>
        ) : <Empty>{empty}</Empty>}
      </LoadedView>
    </Panel>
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
