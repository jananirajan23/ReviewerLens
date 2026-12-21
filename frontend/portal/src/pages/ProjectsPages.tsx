import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/endpoints'
import { ProjectFeedbackPanel, ResultsTable, TeamPanel } from '../components/project'
import { Empty, ErrorState, Field, LoadedView, Loading, Panel, TableWrap } from '../components/ui'
import { useInterval, useLoad, useTitle } from '../lib/hooks'
import { formatDate, isActive } from '../lib/labels'

export function ProjectsPage() {
  useTitle('Projects')
  const [text, setText] = useState('')
  const query = text.trim().toLowerCase()
  const projects = useLoad(api.projects)
  return (
    <>
      <header className="page-head"><h1>Projects</h1></header>
      <div className="filters">
        <Field label="Search" type="search" placeholder="Title, team, department" value={text} onChange={e => setText(e.target.value)} />
      </div>
      <LoadedView source={projects}>
        {data => {
          const rows = data
            .filter(p => !query || [p.title, p.team_name, p.department, p.program].some(v => v?.toLowerCase().includes(query)))
            .sort((a, b) => (b.latest_submission_at ?? '').localeCompare(a.latest_submission_at ?? ''))
          if (!rows.length) {
            return (
              <Empty>
                {query
                  ? 'No projects match this search.'
                  : 'No projects are available to you yet. An administrator assigns faculty access by department and program.'}
              </Empty>
            )
          }
          return (
            <TableWrap label="Projects">
              <table>
                <thead>
                  <tr><th scope="col">Project</th><th scope="col">Department and program</th><th scope="col">Last upload</th></tr>
                </thead>
                <tbody>
                  {rows.map(p => (
                    <tr key={p.id}>
                      <td><Link to={`/projects/${p.id}`}><strong>{p.title}</strong></Link><span className="small muted block">{p.team_name}</span></td>
                      <td>{p.department || '—'}{p.program && <span className="small muted block">{p.program}</span>}</td>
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
  const results = useLoad(() => api.submissions(id), id)
  useTitle(project.data?.title ?? 'Project')
  useInterval(results.reload, 10_000, !!results.data?.some(r => isActive(r.lifecycle_status)))

  const p = project.data
  if (!p) return project.error ? <ErrorState error={project.error} onRetry={project.reload} /> : <Loading label="Loading project" />
  return (
    <>
      <p className="crumb"><Link to="/projects">Projects</Link></p>
      <header className="page-head">
        <div>
          <h1>{p.title}</h1>
          <p className="muted">{[p.team_name, p.department, p.program].filter(Boolean).join(' · ')}</p>
        </div>
      </header>
      <Panel title="Results">
        <LoadedView source={results}>
          {data => data.length ? <ResultsTable results={data} showKind /> : <Empty>The team has not uploaded a report yet.</Empty>}
        </LoadedView>
      </Panel>
      <div className="columns">
        <ProjectFeedbackPanel projectId={p.id} empty="No feedback yet. Open a result above to write some." />
        <TeamPanel team={p.team} />
      </div>
    </>
  )
}
