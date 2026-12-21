import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { api } from '../api/endpoints'
import type { Finding, FindingSource, Severity } from '../api/types'
import { FeedbackForm, FeedbackThread } from '../components/feedback'
import { Badge, Empty, FormError, Select } from '../components/ui'
import { useAction } from '../lib/hooks'
import { SEVERITIES, SEVERITY, SOURCE_LABEL, humanise } from '../lib/labels'
import { asText, asTexts } from '../lib/read'

/** Already shown elsewhere in the finding, or repeated in its summary. */
const SHOWN = ['category', 'reasoning', 'suggested_action', 'topic', 'objective_index', 'objective_indices', 'support_level', 'coverage_level']

/** Anything else the evaluation attached, such as related references or a page number. */
function extraDetails(detail: Finding['detail']): [label: string, value: string][] {
  return Object.entries(detail)
    .filter(([key]) => !SHOWN.includes(key) && !/(^|_)id$/.test(key))
    .map(([key, value]): [string, string] => [humanise(key), asText(value) || asTexts(value).join(', ')])
    .filter(([, value]) => value)
}

function FindingItem({ finding, canReview, onChanged }: {
  finding: Finding; canReview: boolean; onChanged: () => Promise<unknown>
}) {
  const [writing, setWriting] = useState(false)
  const { busy, error, run } = useAction()
  const reasoning = asText(finding.detail.reasoning)
  const suggested = asText(finding.detail.suggested_action)
  const done = async () => { await onChanged(); setWriting(false) }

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
      {canReview && !writing && (
        <div className="row finding-tools">
          <button type="button" className="btn btn-small" onClick={() => setWriting(true)}>Add feedback</button>
          <button type="button" className="btn btn-small" disabled={busy}
            onClick={() => run(async () => { await api.setDismissed(finding.id, !finding.is_dismissed); await onChanged() })}>
            {finding.is_dismissed ? 'Restore finding' : 'Dismiss finding'}
          </button>
        </div>
      )}
      <FormError error={error} />
      {writing && (
        <div className="inset">
          <FeedbackForm label="Feedback on this finding" onCancel={() => setWriting(false)}
            onSubmit={async body => { await api.addFindingFeedback(finding.id, body); await done() }} />
        </div>
      )}
    </li>
  )
}

export function FindingsList({ findings, canReview, onChanged }: {
  findings: Finding[]; canReview: boolean; onChanged: () => Promise<unknown>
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

  const sources = (Object.keys(SOURCE_LABEL) as FindingSource[]).filter(s => findings.some(f => f.source === s))
  const dismissed = findings.filter(f => f.is_dismissed).length
  const visible = findings
    .filter(f => (showDismissed || !f.is_dismissed) && (!source || f.source === source) && (!severity || f.severity === severity))
    .sort((a, b) => SEVERITIES.indexOf(a.severity) - SEVERITIES.indexOf(b.severity))

  return (
    <>
      <div className="filters">
        {sources.length > 1 && (
          <Select label="Evaluation" value={source} onChange={v => setSource(v as FindingSource | '')}>
            <option value="">All evaluations</option>
            {sources.map(s => <option key={s} value={s}>{SOURCE_LABEL[s]}</option>)}
          </Select>
        )}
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
          {visible.map(f => <FindingItem key={f.id} finding={f} canReview={canReview} onChanged={onChanged} />)}
        </ul>
      ) : <Empty>No findings match these filters.</Empty>}
    </>
  )
}
