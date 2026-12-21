import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/endpoints'
import type { ActionStatus, CorrectiveAction } from '../api/types'
import { useAction, useLoad } from '../lib/hooks'
import {
  ACTION_STATUS, SEVERITY, SOURCE_LABEL, STAGE_LABEL, TRANSITION_LABEL, formatDate, isClosed,
} from '../lib/labels'
import { Badge, ConfirmButton, Empty, ErrorState, FormError, Loading, Select } from './ui'

function SubmitForVerification({ action, projectId, onDone, onCancel }: {
  action: CorrectiveAction; projectId: string; onDone: () => Promise<unknown>; onCancel: () => void
}) {
  const submissions = useLoad(() => api.submissions(projectId), projectId)
  const [chosen, setChosen] = useState('')
  const { busy, error, run } = useAction()
  if (submissions.error) return <ErrorState error={submissions.error} onRetry={submissions.reload} />
  if (!submissions.data) return <Loading label="Loading submissions" />
  // The report that raised the finding cannot also be the one that fixes it.
  const candidates = submissions.data.filter(s => s.run_id !== action.run_id)
  return (
    <form className="inset stack" onSubmit={async e => {
      e.preventDefault()
      await run(async () => {
        await api.moveAction(action.id, { status: 'submitted', ...(chosen && { resolution_submission_id: chosen }) })
        await onDone()
      })
    }}>
      <Select label="Submission that resolves this (optional)" value={chosen} onChange={setChosen}
        hint="Choose the revised report so faculty can check the change directly.">
        <option value="">No specific submission</option>
        {candidates.map(s => (
          <option key={s.id} value={s.id}>{STAGE_LABEL[s.stage]}, attempt {s.attempt_no}: {s.original_filename}</option>
        ))}
      </Select>
      <FormError error={error} />
      <div className="row">
        <button className="btn btn-primary btn-small" disabled={busy}>{busy ? 'Submitting…' : 'Submit for verification'}</button>
        <button type="button" className="btn btn-small" disabled={busy} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  )
}

export function ActionItem({ action, projectId, onChanged, showFinding = true }: {
  action: CorrectiveAction; projectId: string; onChanged: () => Promise<unknown>; showFinding?: boolean
}) {
  const [submitting, setSubmitting] = useState(false)
  const { busy, error, run } = useAction()
  const closed = isClosed(action.status)
  const overdue = !closed && action.due_at !== null && new Date(action.due_at).getTime() < Date.now()

  const move = async (status: ActionStatus) => {
    await api.moveAction(action.id, { status })
    await onChanged()
  }

  return (
    <li className="action">
      <div className="split">
        <p className="action-text grow wrap">{action.instruction ?? 'No instruction recorded.'}</p>
        <Badge {...ACTION_STATUS[action.status]} />
      </div>
      {showFinding && (
        <p className="small wrap">
          Finding: <Link to={`/runs/${action.run_id}#finding-${action.finding_id}`}>{action.finding_summary}</Link>
          <span className="muted"> ({STAGE_LABEL[action.stage]}, {SOURCE_LABEL[action.finding_source].toLowerCase()}, {SEVERITY[action.finding_severity].label.toLowerCase()})</span>
        </p>
      )}
      <p className="small muted">
        Assigned to {action.assigned_to_name}
        {action.due_at && <> · <span className={overdue ? 'blocking' : ''}>Due {formatDate(action.due_at)}{overdue && ' (overdue)'}</span></>}
        {action.closed_at && <> · Closed {formatDate(action.closed_at)}</>}
        {action.resolution_submission_id && <> · Revised report attached</>}
      </p>
      {action.allowed_transitions.length > 0 && !submitting && (
        <div className="row">
          {action.allowed_transitions.map(status =>
            status === 'rejected' ? (
              <ConfirmButton key={status} className="btn btn-small" label={TRANSITION_LABEL.rejected} confirmLabel="Withdraw action"
                title="Withdraw this corrective action?" message="The team will no longer be asked to complete it, and it will stop blocking later stages."
                onConfirm={() => move('rejected')} />
            ) : (
              <button key={status} type="button" className="btn btn-small" disabled={busy}
                onClick={() => (status === 'submitted' ? setSubmitting(true) : void run(() => move(status)))}>
                {TRANSITION_LABEL[status]}
              </button>
            ),
          )}
        </div>
      )}
      {submitting && (
        <SubmitForVerification action={action} projectId={projectId} onCancel={() => setSubmitting(false)}
          onDone={async () => { await onChanged(); setSubmitting(false) }} />
      )}
      <FormError error={error} />
    </li>
  )
}

export function ActionList({ actions, projectId, onChanged }: {
  actions: CorrectiveAction[]; projectId: string; onChanged: () => Promise<unknown>
}) {
  const [showClosed, setShowClosed] = useState(false)
  const closed = actions.filter(a => isClosed(a.status))
  const visible = showClosed ? actions : actions.filter(a => !isClosed(a.status))
  return (
    <>
      {closed.length > 0 && (
        <label className="check">
          <input type="checkbox" checked={showClosed} onChange={e => setShowClosed(e.target.checked)} />
          Show resolved and withdrawn ({closed.length})
        </label>
      )}
      {visible.length
        ? <ul className="plain-list">{visible.map(a => <ActionItem key={a.id} action={a} projectId={projectId} onChanged={onChanged} />)}</ul>
        : <Empty>No open corrective actions.</Empty>}
    </>
  )
}
