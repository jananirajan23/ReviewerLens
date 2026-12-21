/** Shared fixtures for the portal tests. */
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import type { CorrectiveAction, Finding, ReviewRun, Role, TokenResponse } from './api/types'
import { App } from './App'
import { AuthProvider } from './auth'

export const json = (body: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
export const problem = (status: number, error_code: string, detail = 'Server message') =>
  json({ detail: { detail, error_code } }, status)

export const tokens = (role: Role = 'student', access_token = 'token-1'): TokenResponse => ({
  access_token, token_type: 'bearer', expires_in: 900,
  user: { id: `${role}-1`, email: `${role}@example.test`, display_name: `Test ${role}`, role, is_active: true },
})

type Handler = (init: RequestInit) => Response | Promise<Response>

/** Replaces fetch with "METHOD /path" handlers; anything unlisted is a 404. Returns the call log. */
export function stubApi(routes: Record<string, Handler>) {
  const calls: { key: string; init: RequestInit }[] = []
  vi.stubGlobal('fetch', vi.fn(async (input: string, init: RequestInit = {}) => {
    const key = `${init.method ?? 'GET'} ${input}`
    calls.push({ key, init })
    return routes[key]?.(init) ?? problem(404, 'NOT_FOUND')
  }))
  return { calls, count: (key: string) => calls.filter(c => c.key === key).length }
}

export function renderPortal(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <AuthProvider><App /></AuthProvider>
    </MemoryRouter>,
  )
}

export const makeRun = (over: Partial<ReviewRun> = {}): ReviewRun => ({
  id: 'run-1', submission_id: 'sub-1', project_id: 'project-1', project_title: 'Crop monitoring', stage: 'R1', attempt_no: 1,
  original_filename: 'report.pdf', lifecycle_status: 'completed', aggregate_status: 'partial', processing_warnings: [],
  queued_at: '2026-01-10T09:00:00Z', started_at: '2026-01-10T09:00:05Z', completed_at: '2026-01-10T09:03:05Z',
  duration_ms: 180_000, last_error: null, can_retry: false, agent1: null, agent2_av: null, agent2_ma: null, findings_count: 0,
  ...over,
})

export const makeAction = (over: Partial<CorrectiveAction> = {}): CorrectiveAction => ({
  id: 'action-1', finding_id: 'finding-1', finding_summary: 'Objective 2 is not supported', finding_severity: 'high',
  finding_source: 'agent1', run_id: 'run-1', stage: 'R1', instruction: 'Add sources for objective 2', assigned_to: 'student-1',
  assigned_to_name: 'Test student', status: 'open', resolution_submission_id: null, due_at: null, closed_at: null,
  created_at: '2026-01-11T09:00:00Z', allowed_transitions: [], ...over,
})

export const makeFinding = (over: Partial<Finding> = {}): Finding => ({
  id: 'finding-1', run_id: 'run-1', source: 'agent1', severity: 'high', summary: 'Objective 2 is not supported',
  detail: { category: 'objective_alignment', reasoning: 'No cited paper addresses it.' }, is_dismissed: false,
  created_at: '2026-01-10T09:03:05Z', feedback: [], corrective_actions: [], ...over,
})
