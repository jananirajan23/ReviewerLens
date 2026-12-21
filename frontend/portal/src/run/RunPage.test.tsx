import { act, fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AgentStatus, Finding, ReviewRun, Role } from '../api/types'
import { json, makeFinding, makeRun, renderPortal, stubApi, tokens } from '../testing'

const RUN = 'GET /api/review-runs/run-1'
const noPayload = (status: AgentStatus, reason: string) => ({
  status, applicable: status !== 'not_applicable', reason, warnings: [], payload_schema_version: '1', payload: null,
})

function open(role: Role, run: () => ReviewRun, findings: Finding[] = [], extra: Parameters<typeof stubApi>[0] = {}) {
  const api = stubApi({
    'POST /api/auth/refresh': () => json(tokens(role)),
    [RUN]: () => json(run()),
    'GET /api/review-runs/run-1/findings': () => json(findings),
    'GET /api/review-runs/run-1/feedback': () => json([]),
    ...extra,
  })
  renderPortal('/runs/run-1')
  return api
}
const advance = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()))
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('polling', () => {
  it('polls while the evaluation runs and stops when it completes', async () => {
    vi.useFakeTimers()
    let run = makeRun({ lifecycle_status: 'running', aggregate_status: null, completed_at: null, duration_ms: null })
    const api = open('student', () => run)
    await advance(0)
    expect(screen.getByText('Evaluation in progress')).toBeInTheDocument()
    expect(api.count('GET /api/review-runs/run-1/findings')).toBe(0)
    await advance(3_000)
    expect(api.count(RUN)).toBe(2)

    run = makeRun()
    await advance(3_000)
    expect(api.count(RUN)).toBe(3)
    expect(screen.getByRole('heading', { name: 'Findings' })).toBeInTheDocument()
    await advance(60_000)
    expect(api.count(RUN)).toBe(3)
  })

  it('does not poll a run that has already failed', async () => {
    vi.useFakeTimers()
    const api = open('student', () => makeRun({ lifecycle_status: 'failed', aggregate_status: null, last_error: 'The model service timed out.' }))
    await advance(60_000)
    expect(api.count(RUN)).toBe(1)
    expect(screen.getByRole('alert')).toHaveTextContent('The model service timed out.')
  })
})

describe('running a review again', () => {
  it('is offered on a completed run, warns that results are replaced, then polls until the new result', async () => {
    let run = makeRun({ can_retry: true })
    const queued = makeRun({ lifecycle_status: 'queued', aggregate_status: null, completed_at: null, duration_ms: null })
    const api = open('student', () => run, [makeFinding({ summary: 'Old finding' })], {
      'POST /api/review-runs/run-1/retry': () => { run = queued; return json(queued) },
    })
    await screen.findByText('Old finding')
    await userEvent.click(screen.getByRole('button', { name: 'Run review again' }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('the new results replace the current ones')
    vi.useFakeTimers()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Run review again' }))
    await advance(0)
    expect(screen.getByRole('status')).toHaveTextContent('Waiting to start')
    expect(screen.queryByText('Old finding')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Evaluations' })).not.toBeInTheDocument()

    const before = api.count(RUN)
    run = makeRun({ completed_at: '2026-01-10T10:00:00Z' })
    await advance(3_000)
    expect(api.count(RUN)).toBe(before + 1)
    expect(api.count('GET /api/review-runs/run-1/findings')).toBe(2)
    await advance(30_000)
    expect(api.count(RUN)).toBe(before + 1)
  })

  it('is not offered when the server does not allow it', async () => {
    open('student', () => makeRun({ lifecycle_status: 'failed', aggregate_status: null, can_retry: false }))
    await screen.findByText('The evaluation failed')
    expect(screen.queryByRole('button', { name: 'Run review again' })).not.toBeInTheDocument()
  })
})

describe('evaluation sections', () => {
  it('states why an evaluation was skipped, failed or not applicable', async () => {
    open('student', () => makeRun({
      agent1: noPayload('skipped_missing_inputs', 'No literature survey section was found.'),
      agent2_av: { ...noPayload('failed', 'Text recognition is unavailable.'), diagrams_detected: 0 },
      agent2_ma: noPayload('not_applicable', 'Module alignment starts at R1.'),
    }))
    const sections = await screen.findByRole('region', { name: 'Evaluations' })
    for (const text of ['Skipped: missing section', 'No literature survey section was found.', 'This evaluation failed',
      'Text recognition is unavailable.', 'Not applicable', 'Module alignment starts at R1.']) {
      expect(within(sections).getByText(text)).toBeInTheDocument()
    }
    expect(within(sections).queryByText('Evaluated')).not.toBeInTheDocument()
  })

  it('does not present a placeholder from a failed AI call as weak support', async () => {
    const row = (objective_index: number, reasoning: string) =>
      ({ objective_index, objective_text: `Objective text ${objective_index}`, support_level: 'weak' as const, supporting_modules: [], reasoning })
    open('student', () => makeRun({
      agent2_ma: {
        ...noPayload('partial', 'Some objectives were not assessed.'),
        payload: {
          project_title: '', objectives: [], modules: ['Uploader'], unmatched_modules: [], analysis_warnings: [],
          alignments: [row(1, 'Alignment not returned by the LLM for this objective.'), row(2, 'Only the uploader relates to it.'),
            row(3, 'Objective alignment analysis could not be completed due to an LLM error.')],
        },
      },
    }))
    const table = await screen.findByRole('table')
    expect(within(table).getAllByText('Not assessed')).toHaveLength(2)
    expect(within(table).getAllByText('Weak support')).toHaveLength(1)
  })

  it('survives a diagram payload with missing or malformed parts', async () => {
    open('student', () => makeRun({
      agent2_av: {
        ...noPayload('needs_manual_verification', 'Evidence was weak.'), diagrams_detected: 2,
        payload: {
          diagrams_detected: 2, pipeline_warnings: [], processing_summary: {},
          diagram_analyses: [{}, {
            diagram_candidate: { page: 7 }, evidence: { components: [{ id: 'C1', raw_text: 'Web client' }] },
            verification: { status: 'insufficient_evidence', matched_components: [{ paper_name: 'Client', diagram_component: 'C1' }, null], uncertain_findings: 'oops' },
          }],
        },
      },
    }))
    expect(await screen.findByText('Diagram 2 (page 7)')).toBeInTheDocument()
    expect(screen.getByText('Client (in the diagram: Web client)')).toBeInTheDocument()
    expect(screen.getByText('Status not recorded')).toBeInTheDocument()
  })
})

describe('findings', () => {
  const findings = [
    makeFinding({ id: 'a', severity: 'low', summary: 'Two references are never cited' }),
    makeFinding({ id: 'b', severity: 'high', source: 'agent2av', summary: 'The queue is missing from the diagram' }),
    makeFinding({ id: 'c', summary: 'Dismissed one', is_dismissed: true }),
  ]
  const shown = () => screen.getAllByRole('heading', { level: 3 }).map(h => h.textContent)

  it('lists the most severe first, hides dismissed ones and filters by evaluation', async () => {
    open('student', () => makeRun(), findings)
    await screen.findByText('Showing 2 of 3 findings')
    expect(shown()).toEqual(['The queue is missing from the diagram', 'Two references are never cited'])
    await userEvent.click(screen.getByRole('checkbox', { name: 'Show dismissed (1)' }))
    expect(shown()).toContain('Dismissed one')
    await userEvent.selectOptions(screen.getByLabelText('Evaluation'), 'agent2av')
    expect(shown()).toEqual(['The queue is missing from the diagram'])
  })

  it('gives review tools to faculty only', async () => {
    open('student', () => makeRun(), findings)
    await screen.findByText('Showing 2 of 3 findings')
    expect(screen.queryByRole('button', { name: 'Dismiss finding' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add feedback' })).not.toBeInTheDocument()
  })

  it('lets faculty dismiss a finding', async () => {
    const api = open('faculty', () => makeRun(), findings.slice(0, 1))
    await userEvent.click(await screen.findByRole('button', { name: 'Dismiss finding' }))
    const call = api.calls.find(c => c.key === 'PATCH /api/findings/a')
    expect(call?.init.body).toBe(JSON.stringify({ is_dismissed: true }))
  })
})
