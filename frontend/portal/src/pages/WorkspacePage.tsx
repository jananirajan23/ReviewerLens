import { useState, type FormEvent } from 'react'
import { api, type ProjectFields } from '../api/endpoints'
import type { ProjectDetail } from '../api/types'
import { useUser } from '../auth'
import { ActionList } from '../components/actions'
import { ProjectHeading, StageTracker, SubmissionsTable, TeamPanel } from '../components/project'
import { SubmitReport } from '../components/SubmitReport'
import { ErrorState, Field, FormError, LoadedView, Loading, Panel } from '../components/ui'
import { useAction, useInterval, useLoad, useTitle } from '../lib/hooks'
import { isActive } from '../lib/labels'

function CreateTeam({ onCreated }: { onCreated: () => Promise<unknown> }) {
  const [name, setName] = useState('')
  const { busy, error, run } = useAction()
  return (
    <Panel title="Create your team">
      <form className="stack" onSubmit={(e: FormEvent) => {
        e.preventDefault()
        void run(async () => { await api.createTeam(name.trim()); await onCreated() })
      }}>
        <p>One member creates the team and adds the others. If a teammate has already created it, ask them to add you by email, then reload this page.</p>
        <Field label="Team name" required value={name} onChange={e => setName(e.target.value)} />
        <FormError error={error} />
        <div><button className="btn btn-primary" disabled={busy || !name.trim()}>{busy ? 'Creating…' : 'Create team'}</button></div>
      </form>
    </Panel>
  )
}

function ProjectForm({ project, onSaved, onCancel }: { project?: ProjectDetail; onSaved: () => Promise<unknown>; onCancel?: () => void }) {
  const [form, setForm] = useState({ title: project?.title ?? '', department: project?.department ?? '', program: project?.program ?? '' })
  const { busy, error, run } = useAction()
  const bind = (key: keyof typeof form) => ({
    value: form[key], onChange: (e: { target: { value: string } }) => setForm(f => ({ ...f, [key]: e.target.value })),
  })
  return (
    <form className="stack" onSubmit={(e: FormEvent) => {
      e.preventDefault()
      const fields: ProjectFields = { title: form.title.trim() }
      // When editing, an emptied field is still sent so that it is cleared.
      if (project || form.department.trim()) fields.department = form.department.trim()
      if (project || form.program.trim()) fields.program = form.program.trim()
      void run(async () => {
        await (project ? api.updateProject(project.id, fields) : api.createProject(fields))
        await onSaved()
      })
    }}>
      <Field label="Project title" required {...bind('title')} />
      <Field label="Department" optional {...bind('department')} hint="Faculty see projects by department and program, so use the official names." />
      <Field label="Program" optional {...bind('program')} />
      <FormError error={error} />
      <div className="row">
        <button className="btn btn-primary" disabled={busy || !form.title.trim()}>{busy ? 'Saving…' : project ? 'Save details' : 'Create project'}</button>
        {onCancel && <button type="button" className="btn" disabled={busy} onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  )
}

function Dashboard({ project, reloadWorkspace }: { project: ProjectDetail; reloadWorkspace: () => Promise<void> }) {
  const user = useUser()
  const submissions = useLoad(() => api.submissions(project.id), project.id)
  const actions = useLoad(() => api.actions(project.id), project.id)
  const [editing, setEditing] = useState(false)
  const reloadAll = () => Promise.all([reloadWorkspace(), submissions.reload(), actions.reload()])
  useInterval(reloadAll, 10_000, project.stages.some(s => isActive(s.latest_lifecycle)))

  return (
    <>
      <ProjectHeading project={project} />
      {project.status === 'draft' && (editing ? (
        <Panel title="Edit project details">
          <ProjectForm project={project} onCancel={() => setEditing(false)} onSaved={async () => { await reloadWorkspace(); setEditing(false) }} />
        </Panel>
      ) : (
        <p className="edit-link"><button type="button" className="btn btn-small" onClick={() => setEditing(true)}>Edit project details</button></p>
      ))}
      <StageTracker project={project} />
      <div className="columns">
        <div>
          <Panel title="Corrective actions">
            <LoadedView source={actions}>{data => <ActionList actions={data} projectId={project.id} onChanged={reloadAll} />}</LoadedView>
          </Panel>
          <SubmitReport project={project} />
        </div>
        <TeamPanel team={project.team} meId={user.id} onChanged={reloadWorkspace} />
      </div>
      <Panel title="Submissions and results">
        <LoadedView source={submissions}>{data => <SubmissionsTable submissions={data} />}</LoadedView>
      </Panel>
    </>
  )
}

export function WorkspacePage() {
  useTitle('My project')
  const user = useUser()
  const { data, error, reload } = useLoad(api.workspace)
  if (!data) return error ? <ErrorState error={error} onRetry={reload} /> : <Loading label="Loading your project" />
  if (data.project) return <Dashboard project={data.project} reloadWorkspace={reload} />
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Set up your project</h1>
          <p className="muted">
            {data.team
              ? 'Your team is ready. Next, describe the project.'
              : `Welcome, ${user.display_name}. Start with a team, even if you are working alone.`}
          </p>
        </div>
      </header>
      {data.team ? (
        <div className="columns">
          <Panel title="Create the project"><ProjectForm onSaved={reload} /></Panel>
          <TeamPanel team={data.team} meId={user.id} onChanged={reload} />
        </div>
      ) : <CreateTeam onCreated={reload} />}
    </>
  )
}
