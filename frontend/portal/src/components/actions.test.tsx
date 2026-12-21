import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CorrectiveAction } from '../api/types'
import { json, makeAction, stubApi } from '../testing'
import { ActionList } from './actions'

const show = (action: CorrectiveAction, onChanged = vi.fn(async () => {})) => {
  render(<MemoryRouter><ActionList actions={[action]} projectId="project-1" onChanged={onChanged} /></MemoryRouter>)
  return onChanged
}
const buttons = () => screen.queryAllByRole('button').map(b => b.textContent)

afterEach(() => vi.unstubAllGlobals())

describe('corrective action buttons', () => {
  it('offers nothing when no transition is allowed, whatever the status', () => {
    show(makeAction({ status: 'submitted', allowed_transitions: [] }))
    expect(buttons()).toEqual([])
  })

  it('offers exactly the allowed transitions', () => {
    show(makeAction({ status: 'submitted', allowed_transitions: ['resolved', 'open', 'rejected'] }))
    expect(buttons()).toEqual(['Mark resolved', 'Reopen', 'Withdraw action'])
  })

  it('moves the action and reloads', async () => {
    const api = stubApi({ 'PATCH /api/corrective-actions/action-1': () => json(makeAction({ status: 'in_progress' })) })
    const onChanged = show(makeAction({ allowed_transitions: ['in_progress'] }))
    await userEvent.click(screen.getByRole('button', { name: 'Start work' }))
    expect(api.calls[0].init.body).toBe(JSON.stringify({ status: 'in_progress' }))
    expect(onChanged).toHaveBeenCalledTimes(1)
  })

  it('sends the chosen revised submission, never offering the one that raised the finding', async () => {
    const submission = (id: string, attempt_no: number) => ({ id, run_id: `run-${attempt_no}`, stage: 'R1', attempt_no, original_filename: `v${attempt_no}.pdf` })
    const api = stubApi({
      'GET /api/projects/project-1/submissions': () => json([submission('sub-1', 1), submission('sub-2', 2)]),
      'PATCH /api/corrective-actions/action-1': () => json(makeAction({ status: 'submitted' })),
    })
    show(makeAction({ status: 'in_progress', allowed_transitions: ['submitted'] }))
    await userEvent.click(screen.getByRole('button', { name: 'Submit for verification' }))
    const picker = await screen.findByRole('combobox')
    expect(screen.queryByRole('option', { name: /v1\.pdf/ })).not.toBeInTheDocument()
    await userEvent.selectOptions(picker, 'sub-2')
    await userEvent.click(screen.getByRole('button', { name: 'Submit for verification' }))
    expect(api.calls[api.calls.length - 1].init.body).toBe(JSON.stringify({ status: 'submitted', resolution_submission_id: 'sub-2' }))
  })
})
