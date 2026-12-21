import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ExpandableSection } from '@/shared/components/ExpandableSection'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { ReviewRun } from '../api/types'
import { useUser } from '../auth'
import { FeedbackForm, FeedbackThread } from '../components/feedback'
import { PdfButton } from '../components/project'
import { ScoreCard } from '../components/ScoreCard'
import { Badge, ConfirmButton, Empty, ErrorState, LoadedView, Loading, Notice, Panel } from '../components/ui'
import { errorText, useLoad, useTitle } from '../lib/hooks'
import { KIND_LABEL, formatDateTime, formatDuration, isActive, runStatus } from '../lib/labels'
import { AgentSections } from './AgentSections'
import { FindingsList } from './Findings'

const POLL_MS = 3_000
const POLL_AFTER_ERROR_MS = 10_000

/** Loads the run and keeps polling only while it is queued or running. */
function useRun(id: string) {
  const [run, setRun] = useState<ReviewRun | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [round, setRound] = useState(0)

  useEffect(() => {
    let stopped = false
    let timer: number | undefined
    const poll = async () => {
      try {
        const next = await api.run(id)
        if (stopped) return
        setRun(next)
        setError(null)
        if (isActive(next.lifecycle_status)) timer = window.setTimeout(poll, POLL_MS)
      } catch (e) {
        if (stopped) return
        setError(e)
        const temporary = !(e instanceof ApiError) || e.status === 0 || e.status === 429 || e.status >= 500
        if (temporary) timer = window.setTimeout(poll, POLL_AFTER_ERROR_MS)
      }
    }
    void poll()
    return () => {
      stopped = true
      window.clearTimeout(timer)
    }
  }, [id, round])

  const refresh = useCallback(() => setRound(n => n + 1), [])
  return { run, setRun, error, refresh }
}

function RunFeedback({ runId, canReview }: { runId: string; canReview: boolean }) {
  const feedback = useLoad(() => api.runFeedback(runId), runId)
  return (
    <Panel title="Faculty feedback">
      <LoadedView source={feedback}>
        {items => items.length ? <FeedbackThread items={items} /> : <Empty>No overall feedback yet.</Empty>}
      </LoadedView>
      {canReview && (
        <div className="form-divider">
          <FeedbackForm label="Overall feedback for the team" onSubmit={async body => { await api.addRunFeedback(runId, body); await feedback.reload() }} />
        </div>
      )}
    </Panel>
  )
}

function FindingsPanel({ run, canReview }: { run: ReviewRun; canReview: boolean }) {
  const findings = useLoad(() => api.findings(run.id), `${run.id}|${run.completed_at}`)
  const complete = run.aggregate_status === 'completed'
  return (
    <Panel title="Feedback">
      <LoadedView source={findings}>
        {items => items.length ? (
          <FindingsList findings={items} canReview={canReview} onChanged={findings.reload} />
        ) : (
          <Empty>
            {complete
              ? 'No problems were found.'
              : 'No problems were recorded, but part of the check did not finish. See the details below.'}
          </Empty>
        )}
      </LoadedView>
    </Panel>
  )
}

/** A completed run can also be retried, when a check failed for a technical reason. */
function RetryButton({ run, onRetried }: { run: ReviewRun; onRetried: (run: ReviewRun) => void }) {
  return (
    <ConfirmButton className="btn btn-small" label="Run review again" title="Run this review again?" confirmLabel="Run review again"
      message={run.lifecycle_status === 'completed'
        ? 'The same report is evaluated again, and the new results replace the current ones.'
        : 'The same report is evaluated again from the start.'}
      onConfirm={async () => onRetried(await api.retryRun(run.id))} />
  )
}

export function RunPage() {
  const { id = '' } = useParams()
  // Keyed so that nothing from one run is ever shown on another.
  return <RunView key={id} id={id} />
}

function RunView({ id }: { id: string }) {
  const user = useUser()
  const canReview = user.role !== 'student'
  const { run, setRun, error, refresh } = useRun(id)
  useTitle(run ? `${KIND_LABEL[run.kind]} result` : 'Result')

  if (!run) return error ? <ErrorState error={error} onRetry={refresh} /> : <Loading label="Loading review result" />
  const active = isActive(run.lifecycle_status)
  const finished = run.lifecycle_status === 'completed'

  return (
    <>
      <p className="crumb">{canReview ? <Link to={`/projects/${run.project_id}`}>{run.project_title}</Link> 
        : run.kind === 'full' ? <Link to="/">My project</Link> : <Link to={`/${run.kind}`}>{KIND_LABEL[run.kind]}</Link>}</p>
      <header className="page-head">
        <div>
          <h1>{KIND_LABEL[run.kind]} result</h1>
          <p className="muted wrap">{!canReview && `${run.project_title} · `}{run.original_filename}</p>
        </div>
        <div role="status"><Badge {...runStatus(run.lifecycle_status, run.aggregate_status)} /></div>
      </header>
      <div className="run-bar">
        <p className="small muted">
          Queued {formatDateTime(run.queued_at)}
          {run.completed_at && <> · Finished {formatDateTime(run.completed_at)}</>}
          {run.duration_ms !== null && <> · Took {formatDuration(run.duration_ms)}</>}
        </p>
        <div className="row">
          <PdfButton submissionId={run.submission_id} filename={run.original_filename} />
          {run.can_retry && <RetryButton run={run} onRetried={next => { setRun(next); refresh() }} />}
        </div>
      </div>

      {error !== null && <Notice tone="warn" title="Showing the last known status">{errorText(error)}</Notice>}
      {active && (
        <Notice title={run.lifecycle_status === 'queued' ? 'Waiting to start' : 'Evaluation in progress'}>
          This can take a few minutes. The page updates by itself, and the evaluation continues if you leave.
        </Notice>
      )}
      {run.lifecycle_status === 'failed' && (
        <Notice tone="error" title="The evaluation failed">
          {run.last_error ?? 'No reason was recorded.'} This is a processing problem, not a judgement of the report.
        </Notice>
      )}

      {finished && run.score && <ScoreCard score={run.score} />}
      {finished && <FindingsPanel run={run} canReview={canReview} />}
      {!active && <RunFeedback runId={run.id} canReview={canReview} />}
      {finished && <AgentSections run={run} />}
      {run.processing_warnings.length > 0 && (
        <div className="section-gap">
          <ExpandableSection title="Processing notes" subtitle="Limits the system noticed while reading the report">
            <ul className="bullets">{run.processing_warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
          </ExpandableSection>
        </div>
      )}
    </>
  )
}
