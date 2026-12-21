import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { json, problem, stubApi, tokens } from '../testing'

type Client = typeof import('./client')
let client: Client
const bearer = (init: RequestInit) => new Headers(init.headers).get('Authorization')

beforeEach(async () => {
  // The client keeps the token in module state, so each test gets a fresh copy.
  vi.resetModules()
  client = await import('./client')
})
afterEach(() => vi.unstubAllGlobals())

describe('session refresh', () => {
  it('shares one in-flight refresh between concurrent callers', async () => {
    const api = stubApi({ 'POST /api/auth/refresh': () => json(tokens()) })
    const [a, b] = await Promise.all([client.refreshSession(), client.refreshSession()])
    expect(a).toEqual(b)
    expect(api.count('POST /api/auth/refresh')).toBe(1)
  })

  it('refreshes once and retries each request once when several get a 401 together', async () => {
    const answer = (init: RequestInit) => (bearer(init) === 'Bearer token-2' ? json({ ok: true }) : problem(401, 'TOKEN_EXPIRED'))
    const api = stubApi({
      'POST /api/auth/login': () => json(tokens()),
      'POST /api/auth/refresh': () => json(tokens('student', 'token-2')),
      'GET /api/a': answer,
      'GET /api/b': answer,
    })
    await client.signIn('login', { email: 'a@example.test', password: 'x' })
    await expect(Promise.all([client.request('GET', '/api/a'), client.request('GET', '/api/b')])).resolves.toEqual([{ ok: true }, { ok: true }])
    expect(api.count('POST /api/auth/refresh')).toBe(1)
    expect(api.count('GET /api/a')).toBe(2)
    expect(api.count('GET /api/b')).toBe(2)
  })

  it('ends the session when the refresh is refused, without retrying the request', async () => {
    const api = stubApi({
      'GET /api/a': () => problem(401, 'TOKEN_EXPIRED'),
      'POST /api/auth/refresh': () => problem(401, 'SESSION_REVOKED'),
    })
    const listener = vi.fn()
    client.setSessionListener(listener)
    await expect(client.request('GET', '/api/a')).rejects.toMatchObject({ status: 401 })
    expect(listener).toHaveBeenCalledWith(null)
    expect(api.count('GET /api/a')).toBe(1)
  })

  it('stops after one retry if the renewed token is also refused', async () => {
    const api = stubApi({
      'GET /api/a': () => problem(401, 'NOPE'),
      'POST /api/auth/refresh': () => json(tokens()),
    })
    await expect(client.request('GET', '/api/a')).rejects.toMatchObject({ status: 401 })
    expect(api.count('GET /api/a')).toBe(2)
    expect(api.count('POST /api/auth/refresh')).toBe(1)
  })

  it('keeps the session when the server is only unreachable', async () => {
    stubApi({ 'POST /api/auth/refresh': () => { throw new TypeError('offline') } })
    const listener = vi.fn()
    client.setSessionListener(listener)
    await expect(client.refreshSession()).rejects.toMatchObject({ status: 0, code: 'NETWORK' })
    expect(listener).not.toHaveBeenCalled()
  })

  it('shows a wrong current password as an error and stays signed in', async () => {
    stubApi({
      'POST /api/auth/refresh': () => json(tokens()),
      'POST /api/auth/change-password': () => problem(401, 'INVALID_CREDENTIALS', 'Current password is incorrect.'),
    })
    const listener = vi.fn()
    client.setSessionListener(listener)
    await expect(client.changePassword('wrong', 'long-enough-1')).rejects.toThrow('Current password is incorrect.')
    expect(listener).not.toHaveBeenCalledWith(null)
  })
})

describe('error parsing', () => {
  it('reads the platform error envelope', async () => {
    const error = await client.parseError(problem(409, 'DUPLICATE_SUBMISSION', 'Already submitted'))
    expect(error).toMatchObject({ status: 409, code: 'DUPLICATE_SUBMISSION', message: 'Already submitted' })
  })

  it('turns validation errors into a readable sentence', async () => {
    const res = json({ detail: [{ loc: ['body', 'new_password'], msg: 'String should have at least 10 characters', type: 'x' }] }, 422)
    expect((await client.parseError(res)).message).toBe('New password: String should have at least 10 characters')
  })

  it('copes with a body that is not JSON', async () => {
    const error = await client.parseError(new Response('<html>Bad gateway</html>', { status: 502 }))
    expect(error.message).toMatch(/could not complete the request/)
  })
})
