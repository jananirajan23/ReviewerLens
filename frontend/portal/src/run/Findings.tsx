import { useEffect, useState, type FormEvent } from 'react'
import { useLocation } from 'react-router-dom'
import { api } from '../api/endpoints'
import type { Finding, FindingSource, Severity } from '../api/types'
import { ActionItem } from '../components/actions'
import { FeedbackForm, FeedbackThread } from '../components/feedback'
import { Badge, Empty, ErrorState, Field, FormError, Loading, Select, TextArea } from '../components/ui'
import { useAction, useLoad } from '../lib/hooks'
import { SEVERITIES, SEVERITY, SOURCE_LABEL, humanise } from '../lib/labels'
import { asText, asTexts } from '../lib/read'

function CreateAction({ finding, projectId, onDone, onCancel }: {
  finding: Finding; projectId: string; onDone: () => Promise<unknown>; onCancel: () => void
}) {
  const project = useLoad(() => api.project(projectId), projectId)
  const [instruction, setInstruction] = useState(asText(finding.detail.suggested_action))
  const [assignee, setAssignee] = useState('')
  const [due, setDue] = useState('')
  const { busy, error, run } = useAction()
  if (project.error) return <ErrorState error={project.error} onRetry={project.reload} />
  if (!project.data) return <Loading label="Loading team members" />

  const now = new Date()
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`

  return (
    <form className="stack" onSubmit={(e: FormEvent) => {
      e.preventDefault()
      void run(async () => {
        await api.createAction(finding.id, {
          instruction: instruction.trim(),
          assigned_to: assignee,
          // Due by the end of the chosen day in the reviewer's time zone.
          ...(due && { due_at: new Date(`${due}T23:59:59`).toISOString() }),
        })
        await onDone()
      })
    }}>
      <TextArea label="What should the team change?" required value={instruction} onChange={setInstruction} />
      <div className="form-grid">
        <Select label="Assign to" required value={assignee} onChange={setAssignee}>
          <option value="">Choose a team member</option>
          {project.data.team.members.map(m => <option key={m.id} value={m.id}>{m.display_name}</option>)}
        </Select>
        <Field label="Due date" optional type="date" min={today} value={due} onChange={e => setDue(e.target.value)} />
      </div>
      <FormError error={error} />
      <div className="row">
        <button className="btn btn-primary btn-small" disabled={busy || !instruction.trim() || !assignee}>{busy ? 'Creating…' : 'Create corrective action'}</button>
        <button type="button" className="btn btn-small" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}

/** Already shown elsewhere in the finding, or repeated in its summary. */
const SHOWN = ['category', 'reasoning', 'suggested_action', 'topic', 'objective_index', 'objective_indices', 'support_level', 'coverage_level']

/** Anything else the evaluation attached, such as related references or a page number. */
function extraDetails(detail: Finding['detail']): [label: string, value: string][] {
  return Object.entries(detail)
    .filter(([key]) => !SHOWN.includes(key) && !/(^|_)id$/.test(key))
    .map(([key, value]): [string, string] => [humanise(key), asText(value) || asTexts(value).join(', ')])
    .filter(([, value]) => value)
}

function FindingItem({ finding, projectId, canReview, onChanged }: {
  finding: Finding; projectId: string; canReview: boolean; onChanged: () => Promise<unknown>
}) {
  const [form, setForm] = useState<'feedback' | 'action' | null>(null)
  const { busy, error, run } = useAction()
  const reasoning = asText(finding.detail.reasoning)
  const suggested = asText(finding.detail.suggested_action)
  const done = async () => { await onChanged(); setForm(null) }

  return (
    <li id={`finding-${finding.id}`} tabIndex={-1} className={`finding finding-${finding.severity} ${finding.is_dismissed ? 'finding-dismissed' : ''}`}>
      <div className="finding-meta">
        <Badge {...SEVERITY[finding.severity]} />
        <span className="small muted">{SOURCE_LABEL[finding.source]} · {humanise(finding.detail.category)}</span>
        {finding.is_dismissed && <Badge label="Dismissed by faculty" tone="muted" />}
      </div>
      <h3 className="wrap">{finding.summary}</h3>
      {reasoning && <p className="prewrap">{reasoning}</p>}
      {suggested && <p className="prewrap"><strong>Suggested action:</strong> {suggested}</p>}
      {extraDetails(finding.detail).map(([label, value]) => <p key={label} className="small prewrap"><strong>{label}:</strong> {value}</p>)}

      {finding.feedback.length > 0 && (
        <div className="finding-block">
          <h4>Faculty feedback</h4>
          <FeedbackThread items={finding.feedback} />
        </div>
      )}
      {finding.corrective_actions.length > 0 && (
        <div className="finding-block">
          <h4>Corrective actions</h4>
          <ul className="plain-list">
            {finding.corrective_actions.map(a => <ActionItem key={a.id} action={a} projectId={projectId} onChanged={onChanged} showFinding={false} />)}
          </ul>
        </div>
      )}

      {canReview && form === null && (
        <div className="row finding-tools">
          {!finding.is_dismissed && <button type="button" className="btn btn-small" onClick={() => setForm('action')}>Create corrective action</button>}
          <button type="button" className="btn btn-small" onClick={() => setForm('feedback')}>Add feedback</button>
          <button type="button" className="btn btn-small" disabled={busy}
            onClick={() => run(async () => { await api.setDismissed(finding.id, !finding.is_dismissed); await onChanged() })}>
            {finding.is_dismissed ? 'Restore finding' : 'Dismiss finding'}
          </button>
        </div>
      )}
      <FormError error={error} />
      {form === 'feedback' && (
        <div className="inset">
          <FeedbackForm label="Feedback on this finding" onCancel={() => setForm(null)}
            onSubmit={async body => { await api.addFindingFeedback(finding.id, body); await done() }} />
        </div>
      )}
      {form === 'action' && (
        <div className="inset"><CreateAction finding={finding} projectId={projectId} onDone={done} onCancel={() => setForm(null)} /></div>
      )}
    </li>
  )
}

export function FindingsList({ findings, projectId, canReview, onChanged }: {
  findings: Finding[]; projectId: string; canReview: boolean; onChanged: () => Promise<unknown>
}) {
  const target = useLocation().hash.slice(1)
  const [source, setSource] = useState<FindingSource | ''>('')
  const [severity, setSeverity] = useState<Severity | ''>('')
  // A link to a dismissed finding must still show it.
  const [showDismissed, setShowDismissed] = useState(() => findings.some(f => f.is_dismissed && target === `finding-${f.id}`))

  useEffect(() => {
    const element = target.startsWith('finding-') ? document.getElementById(target) : null
    element?.scrollIntoView?.({ block: 'start' })
    element?.focus({ preventScroll: true })
  }, [target])

  const dismissed = findings.filter(f => f.is_dismissed).length
  const visible = findings
    .filter(f => (showDismissed || !f.is_dismissed) && (!source || f.source === source) && (!severity || f.severity === severity))
    .sort((a, b) => SEVERITIES.indexOf(a.severity) - SEVERITIES.indexOf(b.severity))

  return (
    <>
      <div className="filters">
        <Select label="Evaluation" value={source} onChange={v => setSource(v as FindingSource | '')}>
          <option value="">All evaluations</option>
          {(Object.keys(SOURCE_LABEL) as FindingSource[]).map(s => <option key={s} value={s}>{SOURCE_LABEL[s]}</option>)}
        </Select>
        <Select label="Severity" value={severity} onChange={v => setSeverity(v as Severity | '')}>
          <option value="">All severities</option>
          {SEVERITIES.map(s => <option key={s} value={s}>{SEVERITY[s].label}</option>)}
        </Select>
        {dismissed > 0 && (
          <label className="check">
            <input type="checkbox" checked={showDismissed} onChange={e => setShowDismissed(e.target.checked)} />
            Show dismissed ({dismissed})
          </label>
        )}
      </div>
      <p className="small muted" role="status">Showing {visible.length} of {findings.length} findings</p>
      {visible.length ? (
        <ul className="plain-list findings">
          {visible.map(f => <FindingItem key={f.id} finding={f} projectId={projectId} canReview={canReview} onChanged={onChanged} />)}
        </ul>
      ) : <Empty>No findings match these filters.</Empty>}
    </>
  )
}
