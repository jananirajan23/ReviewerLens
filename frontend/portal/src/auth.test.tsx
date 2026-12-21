import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Role } from './api/types'
import { json, problem, renderPortal, stubApi, tokens } from './testing'

const signedInAs = (role: Role) => stubApi({
  'POST /api/auth/refresh': () => json(tokens(role)),
  'POST /api/auth/logout': () => json(null, 204),
  'GET /api/my/workspace': () => json({ team: null, project: null }),
  'GET /api/projects': () => json([]),
  'GET /api/admin/users': () => json([]),
})

beforeEach(() => vi.stubGlobal('scrollTo', vi.fn()))
afterEach(() => vi.unstubAllGlobals())

describe('route guards', () => {
  it('sends a signed-out visitor to sign in and then back to the page they wanted', async () => {
    stubApi({
      'POST /api/auth/refresh': () => problem(401, 'NO_SESSION'),
      'POST /api/auth/login': () => json(tokens('faculty')),
      'GET /api/projects': () => json([]),
      'GET /api/projects/project-9': () => json({ title: 'Wanted project', team: { members: [] } }),
      'GET /api/projects/project-9/submissions': () => json([]),
      'GET /api/projects/project-9/feedback': () => json([]),
    })
    renderPortal('/projects/project-9')
    await userEvent.type(await screen.findByLabelText('Email'), 'faculty@example.test')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Wanted project' })).toBeInTheDocument()
  })

  it.each([
    ['student', '/admin/users', 'Set up your project'],
    ['student', '/projects', 'Set up your project'],
    ['faculty', '/admin/users', 'Projects'],
    ['faculty', '/', 'Projects'],
    ['admin', '/admin/users', 'Users'],
  ] as [Role, string, string][])('shows a %s opening %s the "%s" page', async (role, path, heading) => {
    signedInAs(role)
    renderPortal(path)
    expect(await screen.findByRole('heading', { level: 1, name: heading })).toBeInTheDocument()
  })

  it('signs out to a clean sign-in page', async () => {
    const api = signedInAs('student')
    renderPortal('/account')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(api.count('POST /api/auth/logout')).toBe(1)
  })

  it('does not send the next person to the page the last one signed out from', async () => {
    stubApi({
      'POST /api/auth/refresh': () => json(tokens('faculty')),
      'POST /api/auth/logout': () => json(null, 204),
      'POST /api/auth/login': () => json(tokens('faculty')),
      'GET /api/projects': () => json([]),
    })
    renderPortal('/account')
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    await userEvent.type(await screen.findByLabelText('Email'), 'other@example.test')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: 'Projects' })).toBeInTheDocument()
  })

  it('offers a retry instead of signing out when the server cannot be reached', async () => {
    let online = false
    stubApi({
      'POST /api/auth/refresh': () => { if (!online) throw new TypeError('offline'); return json(tokens('faculty')) },
      'GET /api/projects': () => json([]),
    })
    renderPortal('/projects')
    const retry = await screen.findByRole('button', { name: 'Try again' })
    online = true
    await userEvent.click(retry)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Projects' })).toBeInTheDocument())
  })
})
