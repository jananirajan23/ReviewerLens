import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api/endpoints'
import type { ProjectStatus } from '../api/types'
import { ActionList } from '../components/actions'
import { ProjectHeading, StageTracker, SubmissionsTable, TeamPanel, Timeline } from '../components/project'
import { Badge, ConfirmButton, Empty, ErrorState, Field, LoadedView, Loading, Panel, Select, TableWrap } from '../components/ui'
import { useInterval, useLoad, useTitle } from '../lib/hooks'
import { PROJECT_STATUS, STAGES, STAGE_LABEL, formatDate, isActive } from '../lib/labels'

export function ProjectsPage() {
  useTitle('Projects')
  const [params, setParams] = useSearchParams()
  const status = params.get('status') ?? ''
  const stage = params.get('stage') ?? ''
  const [text, setText] = useState('')
  const query = text.trim().toLowerCase()
  const projects = useLoad(() => api.projects({ status, stage }), `${status}|${stage}`)

  const setFilter = (name: string, value: string) => setParams(prev => {
    const next = new URLSearchParams(prev)
    if (value) next.set(name, value)
    else next.delete(name)
    return next
  }, { replace: true })

  return (
    <>
      <header className="page-head"><h1>Projects</h1></header>
      <div className="filters">
        <Field label="Search" type="search" placeholder="Title, team, department" value={text} onChange={e => setText(e.target.value)} />
        <Select label="Status" value={status} onChange={v => setFilter('status', v)}>
          <option value="">All statuses</option>
          {(Object.keys(PROJECT_STATUS) as ProjectStatus[]).map(s => <option key={s} value={s}>{PROJECT_STATUS[s].label}</option>)}
        </Select>
        <Select label="Current stage" value={stage} onChange={v => setFilter('stage', v)}>
          <option value="">All stages</option>
          {STAGES.map(s => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}
        </Select>
      </div>
      <LoadedView source={projects}>
        {data => {
          const rows = data
            .filter(p => !query || [p.title, p.team_name, p.department, p.program].some(v => v?.toLowerCase().includes(query)))
            .sort((a, b) => (b.latest_submission_at ?? '').localeCompare(a.latest_submission_at ?? ''))
          if (!rows.length) {
            return (
              <Empty>
                {query || status || stage
                  ? 'No projects match these filters.'
                  : 'No projects are available to you yet. An administrator assigns faculty access by department and program.'}
              </Empty>
            )
          }
          return (
            <TableWrap label="Projects">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Project</th><th scope="col">Department and program</th><th scope="col">Stage</th>
                    <th scope="col">Status</th><th scope="col">Open actions</th><th scope="col">Last submission</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map(p => (
                    <tr key={p.id}>
                      <td><Link to={`/projects/${p.id}`}><strong>{p.title}</strong></Link><span className="small muted block">{p.team_name}</span></td>
                      <td>{p.department || '—'}{p.program && <span className="small muted block">{p.program}</span>}</td>
                      <td>{STAGE_LABEL[p.current_stage]}</td>
                      <td><Badge {...PROJECT_STATUS[p.status]} /></td>
                      <td>{p.open_actions}</td>
                      <td className="nowrap">{formatDate(p.latest_submission_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
          )
        }}
      </LoadedView>
    </>
  )
}

export function ProjectPage() {
  const { id = '' } = useParams()
  const project = useLoad(() => api.project(id), id)
  const submissions = useLoad(() => api.submissions(id), id)
  const actions = useLoad(() => api.actions(id), id)
  const timeline = useLoad(() => api.timeline(id), id)
  useTitle(project.data?.title ?? 'Project')
  const reloadAll = () => Promise.all([project, submissions, actions, timeline].map(l => l.reload()))
  useInterval(reloadAll, 10_000, !!project.data?.stages.some(s => isActive(s.latest_lifecycle)))

  const p = project.data
  if (!p) return project.error ? <ErrorState error={project.error} onRetry={project.reload} /> : <Loading label="Loading project" />

  const decide = async (decision: () => Promise<unknown>) => { await decision(); await reloadAll() }
  const finished = p.status === 'approved' || p.status === 'archived'
  const noteId = p.progression_note ? 'progression-note' : undefined

  return (
    <>
      <p className="crumb"><Link to="/projects">Projects</Link></p>
      <ProjectHeading project={p} />
      <StageTracker project={p} />
      {!finished && (
        <Panel title="Progression">
          {p.progression_note && <p id={noteId} className="progression-note">{p.progression_note}</p>}
          <div className="row">
            {p.next_stage && (
              <ConfirmButton className="btn btn-primary" label={`Advance to ${STAGE_LABEL[p.next_stage]}`} disabled={!p.can_advance} describedBy={noteId}
                title={`Advance to ${STAGE_LABEL[p.next_stage]}?`} confirmLabel="Advance project"
                message={`This closes your review of ${STAGE_LABEL[p.current_stage]} and opens ${STAGE_LABEL[p.next_stage]} for the team’s next submission.`}
                onConfirm={() => decide(() => api.advance(p.id))} />
            )}
            <ConfirmButton className={p.next_stage ? 'btn' : 'btn btn-primary'} label="Approve project" disabled={!p.can_approve} describedBy={noteId}
              title="Approve this project?" confirmLabel="Approve project"
              message="This records your final approval and completes the review."
              onConfirm={() => decide(() => api.approve(p.id))} />
          </div>
        </Panel>
      )}
      <Panel title="Submissions and results">
        <LoadedView source={submissions}>{data => <SubmissionsTable submissions={data} />}</LoadedView>
      </Panel>
      <Panel title="Corrective actions">
        <LoadedView source={actions}>{data => <ActionList actions={data} projectId={id} onChanged={reloadAll} />}</LoadedView>
      </Panel>
      <div className="columns">
        <Panel title="Activity">
          <LoadedView source={timeline}>{data => <Timeline events={data} />}</LoadedView>
        </Panel>
        <TeamPanel team={p.team} />
      </div>
    </>
  )
}
