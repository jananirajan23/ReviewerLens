import { useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { ProjectDetail, Stage } from '../api/types'
import { errorText, useAction } from '../lib/hooks'
import { STAGE_LABEL, formatSize } from '../lib/labels'
import { Empty, Field, FormError, Panel, Select, TextArea } from './ui'

const ADVICE: Record<string, string> = {
  DUPLICATE_SUBMISSION: 'This exact file has already been submitted. Upload the revised version of your report.',
  STAGE_NOT_UNLOCKED: 'This stage is not open yet. Finish the earlier stage and its corrective actions first.',
  INVALID_EXTENSION: 'Only PDF files are accepted. Export your report as a PDF and choose that file.',
  INVALID_PDF: 'This file could not be read as a PDF. It may be damaged or password protected. Export it again and retry.',
  FILE_TOO_LARGE: 'This PDF is too large. Compress its images or export at a lower image quality, then retry.',
}
const submitErrorText = (error: unknown) =>
  (error instanceof ApiError && ADVICE[error.code]) || errorText(error)

const OPTIONAL = { project_title: '', problem_statement: '', objectives: '', proposed_approach: '', claimed_research_gap: '' }

export function SubmitReport({ project }: { project: ProjectDetail }) {
  const navigate = useNavigate()
  const unlocked = project.stages.filter(s => s.unlocked)
  const [picked, setPicked] = useState<Stage | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [over, setOver] = useState(false)
  const [extra, setExtra] = useState(OPTIONAL)
  const { busy, error, setError, run } = useAction()
  const stage = unlocked.find(s => s.stage === (picked ?? project.current_stage)) ?? unlocked[unlocked.length - 1]

  if (project.status === 'approved' || project.status === 'archived') {
    return <Panel title="Submit a report"><Empty>This project is {project.status}, so it no longer takes submissions.</Empty></Panel>
  }
  if (!stage) return <Panel title="Submit a report"><Empty>No stage is open for submission right now.</Empty></Panel>

  function choose(next: File | undefined) {
    if (!next || busy) return
    if (!next.name.toLowerCase().endsWith('.pdf')) {
      setFile(null)
      return setError(ADVICE.INVALID_EXTENSION)
    }
    setError(null)
    setFile(next)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) return setError('Choose a PDF to submit.')
    await run(async () => {
      const form = new FormData()
      form.append('project_id', project.id)
      form.append('stage', stage.stage)
      form.append('file', file)
      for (const [key, value] of Object.entries(extra)) if (value.trim()) form.append(key, value.trim())
      navigate(`/runs/${(await api.submit(form)).run_id}`)
    }, submitErrorText)
  }

  const bind = (key: keyof typeof OPTIONAL) => ({
    value: extra[key], onChange: (value: string) => setExtra(x => ({ ...x, [key]: value })),
  })

  return (
    <Panel title="Submit a report">
      <form className="stack" onSubmit={submit}>
        <Select label="Stage" value={stage.stage} disabled={busy} onChange={v => setPicked(v as Stage)}>
          {unlocked.map(s => (
            <option key={s.stage} value={s.stage}>
              {STAGE_LABEL[s.stage]}{s.submission_count > 0 ? ` (attempt ${s.submission_count + 1})` : ''}
            </option>
          ))}
        </Select>
        <div className={`dropzone ${over ? 'dropzone-over' : ''}`}
          onDragOver={(e: DragEvent) => { e.preventDefault(); setOver(true) }}
          onDragLeave={() => setOver(false)}
          onDrop={(e: DragEvent) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]) }}>
          <input id="report-file" className="sr-only" type="file" accept=".pdf,application/pdf" disabled={busy}
            onChange={e => { choose(e.target.files?.[0]); e.target.value = '' }} />
          <label htmlFor="report-file" className="btn">{file ? 'Choose a different PDF' : 'Choose report PDF'}</label>
          <p className="wrap" aria-live="polite">
            {file
              ? <><strong>{file.name}</strong> <span className="muted">({formatSize(file.size)})</span></>
              : <span className="muted small">or drop the file here</span>}
          </p>
        </div>
        <details className="optional-details">
          <summary>Optional details</summary>
          <div className="stack">
            <p className="small muted">These are normally read from the report. Fill one in only if the report words it differently or leaves it out.</p>
            <Field label="Project title" value={extra.project_title} onChange={e => setExtra(x => ({ ...x, project_title: e.target.value }))} />
            <TextArea label="Problem statement" {...bind('problem_statement')} />
            <TextArea label="Objectives" hint="One objective per line." {...bind('objectives')} />
            <TextArea label="Proposed approach" {...bind('proposed_approach')} />
            <TextArea label="Claimed research gap" {...bind('claimed_research_gap')} />
          </div>
        </details>
        <FormError error={error} />
        <div><button className="btn btn-primary" disabled={busy || !file}>{busy ? 'Uploading…' : `Submit for ${STAGE_LABEL[stage.stage]} evaluation`}</button></div>
      </form>
    </Panel>
  )
}
