import { useState, type FormEvent } from 'react'
import { api, type ProjectFields } from '../api/endpoints'
import type { ProjectDetail } from '../api/types'
import { useUser } from '../auth'
import { ProjectFeedbackPanel, TeamPanel } from '../components/project'
import { ErrorState, Field, FormError, Loading, Panel } from '../components/ui'
import { useAction, useLoad, useTitle } from '../lib/hooks'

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

function ProjectDetails({ project, onSaved }: { project: ProjectDetail; onSaved: () => Promise<unknown> }) {
  const [editing, setEditing] = useState(false)
  if (editing) {
    return (
      <Panel title="Edit project details">
        <ProjectForm project={project} onCancel={() => setEditing(false)} onSaved={async () => { await onSaved(); setEditing(false) }} />
      </Panel>
    )
  }
  return (
    <Panel title="Project details" aside={project.status === 'draft' &&
      <button type="button" className="btn btn-small" onClick={() => setEditing(true)}>Edit</button>}>
      <dl className="facts">
        <div><dt>Title</dt><dd className="wrap">{project.title}</dd></div>
        <div><dt>Department</dt><dd className="wrap">{project.department || 'Not given'}</dd></div>
        <div><dt>Program</dt><dd className="wrap">{project.program || 'Not given'}</dd></div>
      </dl>
    </Panel>
  )
}

function MyProject({ project, reload }: { project: ProjectDetail; reload: () => Promise<void> }) {
  const user = useUser()
  return (
    <>
      <header className="page-head"><h1>My project</h1></header>
      <div className="columns">
        <div>
          <ProjectDetails project={project} onSaved={reload} />
          <ProjectFeedbackPanel projectId={project.id} empty="Faculty have not written any feedback yet." />
        </div>
        <TeamPanel team={project.team} meId={user.id} onChanged={reload} />
      </div>
    </>
  )
}

export function WorkspacePage() {
  useTitle('My project')
  const user = useUser()
  const { data, error, reload } = useLoad(api.workspace)
  if (!data) return error ? <ErrorState error={error} onRetry={reload} /> : <Loading label="Loading your project" />
  if (data.project) return <MyProject project={data.project} reload={reload} />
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
