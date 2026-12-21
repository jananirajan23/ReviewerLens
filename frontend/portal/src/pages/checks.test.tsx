import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ProjectDetail, Role } from '../api/types'
import { json, makeRun, renderPortal, stubApi, tokens } from '../testing'

const team = { id: 'team-1', name: 'Team A', created_by: 'student-1', members: [
  { id: 'student-1', email: 'student@example.test', display_name: 'Test student', joined_at: '2026-01-01T00:00:00Z' }] }
const project = { id: 'project-1', title: 'Crop monitoring', team_id: 'team-1', team_name: 'Team A', team, department: 'CSE',
  program: null, status: 'in_review', stages: [], latest_submission_at: null } as unknown as ProjectDetail
const result = (over: object) => ({
  id: 'sub-1', run_id: 'run-1', project_id: 'project-1', original_filename: 'report.pdf', file_size_bytes: 2048, attempt_no: 1,
  submitted_at: '2026-01-10T09:00:00Z', submitted_by_name: 'Test student', ingestion_status: 'succeeded',
  lifecycle_status: 'completed', aggregate_status: 'completed', findings_count: 1, stage: 'R0', kind: 'literature', score: 72, ...over,
})
const RESULTS = [result({}), result({ id: 'sub-2', run_id: 'run-2', original_filename: 'design.pdf', kind: 'architecture', score: null })]
const FEEDBACK = [{ id: 'f-1', author_name: 'Dr. Rao', body: 'Cite newer papers.', created_at: '2026-01-11T09:00:00Z', run_id: 'run-1',
  kind: 'literature', original_filename: 'report.pdf', finding_summary: 'Two papers are outdated' }]

function open(path: string, role: Role = 'student', extra: Parameters<typeof stubApi>[0] = {}) {
  const api = stubApi({
    'POST /api/auth/refresh': () => json(tokens(role)),
    'GET /api/my/workspace': () => json({ team, project }),
    'GET /api/projects/project-1': () => json(project),
    'GET /api/projects/project-1/submissions': () => json(RESULTS),
    'GET /api/projects/project-1/feedback': () => json(FEEDBACK),
    ...extra,
  })
  renderPortal(path)
  return api
}

beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()))
afterEach(() => vi.unstubAllGlobals())

describe('my project', () => {
  it('shows only the project, the team and faculty feedback', async () => {
    open('/')
    expect(await screen.findByText('Cite newer papers.')).toBeInTheDocument()
    expect(screen.getByText('Two papers are outdated')).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 2 }).map(h => h.textContent)).toEqual(['Project details', 'Faculty feedback', 'Team'])
    expect(document.body).not.toHaveTextContent(/\bR[012]\b|stage|corrective/i)
  })
})

describe('checking a report', () => {
  it.each([
    ['literature', 'report.pdf', 'design.pdf', '72 / 100'],
    ['architecture', 'design.pdf', 'report.pdf', '—'],
  ])('lists earlier %s results only', async (kind, shown, hidden, score) => {
    open(`/${kind}`)
    const table = await screen.findByRole('table')
    expect(within(table).getByText(shown)).toBeInTheDocument()
    expect(within(table).queryByText(hidden)).not.toBeInTheDocument()
    expect(within(table).getByText((_, el) => el?.tagName === 'TD' && el.textContent === score)).toBeInTheDocument()
  })

  it('uploads the PDF for the chosen check and opens its result', async () => {
    const api = open('/architecture', 'student', {
      'POST /api/projects/project-1/checks': () => json({ submission_id: 'sub-1', run_id: 'run-1', poll_url: '' }, 202),
      'GET /api/review-runs/run-1': () => json(makeRun({ kind: 'architecture', lifecycle_status: 'queued', aggregate_status: null })),
    })
    await userEvent.upload(await screen.findByLabelText('Choose report PDF'), new File(['%PDF-'], 'mine.pdf', { type: 'application/pdf' }))
    await userEvent.click(screen.getByRole('button', { name: 'Check report' }))
    expect(await screen.findByRole('heading', { name: 'Architecture diagrams result' })).toBeInTheDocument()
    const form = api.calls.find(c => c.key.endsWith('/checks'))?.init.body as FormData
    expect(form.get('kind')).toBe('architecture')
    expect((form.get('file') as File).name).toBe('mine.pdf')
  })

  it('asks for a project first', async () => {
    open('/literature', 'student', { 'GET /api/my/workspace': () => json({ team: null, project: null }) })
    expect(await screen.findByRole('link', { name: 'Go to My project' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Check report' })).not.toBeInTheDocument()
  })
})

describe('results', () => {
  const show = (over: Parameters<typeof makeRun>[0]) => open('/runs/run-1', 'student', {
    'GET /api/review-runs/run-1': () => json(makeRun(over)),
    'GET /api/review-runs/run-1/findings': () => json([]),
    'GET /api/review-runs/run-1/feedback': () => json([]),
  })

  it('shows the score with its parts, and none that was not assessed', async () => {
    show({ kind: 'literature', score: { overall: null, note: 'Run the review again.', parts: [
      { label: 'Recency', score: 80, weight: 15, explanation: 'How recent.' }, { label: 'Topic coverage', score: null, weight: 20, explanation: 'Topics.' }] } })
    expect(await screen.findByText('No overall score')).toBeInTheDocument()
    expect(screen.getByText('80')).toBeInTheDocument()
    expect(screen.getByText('Not assessed')).toBeInTheDocument()
    expect(screen.getByText('Run the review again.')).toBeInTheDocument()
    const details = screen.getByRole('region', { name: 'Details' })
    expect(within(details).queryByText('Module alignment')).not.toBeInTheDocument()
  })

  it('compares the components of the diagram with the modules', async () => {
    const row = (objective_index: number, objective_text: string, support_level: 'strong' | 'none', supporting_modules: number[]) =>
      ({ objective_index, objective_text, support_level, supporting_modules, reasoning: 'Because.' })
    show({ kind: 'architecture', agent2_ma: {
      status: 'completed', applicable: true, reason: null, warnings: [], payload_schema_version: 'phase2.agent2ma.components.v1',
      payload: { project_title: '', objectives: ['Gateway', 'Dashboard'], modules: ['Ingestion: Reads data.', 'Billing'], unmatched_modules: [],
        analysis_warnings: [], alignments: [row(1, 'Gateway', 'strong', [1]), row(2, 'Dashboard', 'none', [])] },
    } })
    const table = await screen.findByRole('table')
    expect(within(table).getByRole('columnheader', { name: 'Architecture component' })).toBeInTheDocument()
    expect(within(table).getByRole('row', { name: /1\. Gateway Yes Ingestion/ })).toBeInTheDocument()
    expect(within(table).getByRole('row', { name: /2\. Dashboard No module None/ })).toBeInTheDocument()
    expect(screen.getByText('Billing')).toBeInTheDocument() // listed as missing from the diagram
  })
})

describe('faculty', () => {
  it('see a project with its results and feedback, without stages', async () => {
    open('/projects/project-1', 'faculty')
    const table = await screen.findByRole('table')
    expect(within(table).getByText('Literature survey')).toBeInTheDocument()
    expect(within(table).getByText('Architecture diagrams')).toBeInTheDocument()
    expect(await screen.findByText('Cite newer papers.')).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/\bR[012]\b|stage|approve/i)
  })
})
