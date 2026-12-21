import { useState, type DragEvent, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { api, type CheckKind } from '../api/endpoints'
import type { ProjectDetail } from '../api/types'
import { ResultsTable } from '../components/project'
import { Empty, ErrorState, FormError, LoadedView, Loading, Notice, Panel } from '../components/ui'
import { errorText, useAction, useInterval, useLoad, useTitle } from '../lib/hooks'
import { KIND_LABEL, formatSize, isActive } from '../lib/labels'

const ADVICE: Record<string, string> = {
  INVALID_EXTENSION: 'Only PDF files are accepted. Export your report as a PDF and choose that file.',
  INVALID_PDF: 'This file could not be read as a PDF. It may be damaged or password protected. Export it again and retry.',
  FILE_TOO_LARGE: 'This PDF is too large. Compress its images or export at a lower image quality, then retry.',
}
const uploadError = (error: unknown) => (error instanceof ApiError && ADVICE[error.code]) || errorText(error)

const INTRO: Record<CheckKind, string> = {
  literature: 'Upload your report to get a score for its literature survey, and feedback on papers, topics, objectives and research gap.',
  architecture: 'Upload your report to get a score for its architecture diagram, and to check that your modules cover every component in it.',
}

function Upload({ project, kind }: { project: ProjectDetail; kind: CheckKind }) {
  const navigate = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [over, setOver] = useState(false)
  const { busy, error, setError, run } = useAction()

  function choose(next: File | undefined) {
    if (!next || busy) return
    const isPdf = next.name.toLowerCase().endsWith('.pdf')
    setFile(isPdf ? next : null)
    setError(isPdf ? null : ADVICE.INVALID_EXTENSION)
  }

  return (
    <Panel title="Upload a report">
      <form className="stack" onSubmit={(e: FormEvent) => {
        e.preventDefault()
        if (file) void run(async () => navigate(`/runs/${(await api.check(project.id, kind, file)).run_id}`), uploadError)
      }}>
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
        <FormError error={error} />
        <div><button className="btn btn-primary" disabled={busy || !file}>{busy ? 'Uploading…' : 'Check report'}</button></div>
      </form>
    </Panel>
  )
}

function PreviousResults({ project, kind }: { project: ProjectDetail; kind: CheckKind }) {
  const results = useLoad(() => api.submissions(project.id), project.id)
  const mine = results.data?.filter(r => r.kind === kind) ?? []
  useInterval(results.reload, 10_000, mine.some(r => isActive(r.lifecycle_status)))
  return (
    <Panel title="Previous results">
      <LoadedView source={results}>
        {() => mine.length ? <ResultsTable results={mine} /> : <Empty>Nothing has been checked yet.</Empty>}
      </LoadedView>
    </Panel>
  )
}

export function CheckPage({ kind }: { kind: CheckKind }) {
  useTitle(KIND_LABEL[kind])
  const { data, error, reload } = useLoad(api.workspace)
  if (!data) return error ? <ErrorState error={error} onRetry={reload} /> : <Loading label="Loading your project" />
  return (
    <>
      <header className="page-head">
        <div><h1>{KIND_LABEL[kind]}</h1><p className="muted">{INTRO[kind]}</p></div>
      </header>
      {data.project ? (
        <>
          <Upload project={data.project} kind={kind} />
          <PreviousResults project={data.project} kind={kind} />
        </>
      ) : <Notice title="Set up your project first"><Link to="/">Go to My project</Link> to create your team and project, then come back here.</Notice>}
    </>
  )
}
