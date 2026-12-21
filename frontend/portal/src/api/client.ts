/**
 * HTTP client for the platform API.
 *
 * The access token lives only in this module's memory. The refresh token is an
 * HttpOnly cookie that rotates on every use, and reusing an old one revokes the
 * session, so every call that rotates it goes through one lock (see `exclusive`)
 * and `refreshSession` shares a single in-flight request inside the tab.
 */
import type { ApiErrorBody, TokenResponse, User } from './types'

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

let accessToken: string | null = null
let refreshing: Promise<User> | null = null
let onSessionChange: (user: User | null) => void = () => {}

/** Lets the auth provider mirror the session; receives null when it ends. */
export function setSessionListener(listener: (user: User | null) => void) {
  onSessionChange = listener
}

/** True after a deliberate sign-out: the next person must not land on this one's page. */
let signedOut = false
export const wasSignedOut = () => signedOut

function startSession(tokens: TokenResponse): User {
  signedOut = false
  accessToken = tokens.access_token
  onSessionChange(tokens.user)
  return tokens.user
}

export function endSession() {
  accessToken = null
  onSessionChange(null)
}

/** Serialises refresh-cookie rotation across tabs where the browser supports it. */
function exclusive<T>(task: () => Promise<T>): Promise<T> {
  const locks = typeof navigator === 'undefined' ? undefined : (navigator as { locks?: LockManager }).locks
  return locks ? (locks.request('reviewerlens-session', task) as Promise<T>) : task()
}

export async function parseError(res: Response): Promise<ApiError> {
  let detail: ApiErrorBody['detail'] | string | undefined
  try {
    detail = ((await res.json()) as { detail?: ApiErrorBody['detail'] | string }).detail
  } catch {
    // Not JSON (for example a proxy error page); use the fallback below.
  }
  if (Array.isArray(detail)) {
    const text = detail
      .map(({ loc, msg }) => {
        const field = loc.filter(p => p !== 'body').join(' ').replace(/_/g, ' ')
        const clean = msg.replace(/^Value error, /, '')
        return field ? `${field[0].toUpperCase()}${field.slice(1)}: ${clean}` : clean
      })
      .join('. ')
    return new ApiError(res.status, 'VALIDATION_ERROR', text || 'Some of the details are not valid.')
  }
  if (typeof detail === 'string') return new ApiError(res.status, 'UNKNOWN', detail)
  const fallback = res.status >= 500
    ? 'The server could not complete the request. Try again in a moment.'
    : `The request failed (HTTP ${res.status}).`
  return new ApiError(res.status, detail?.error_code ?? 'UNKNOWN', detail?.detail ?? fallback)
}

async function send(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(path, { credentials: 'same-origin', ...init })
  } catch {
    throw new ApiError(0, 'NETWORK', 'Cannot reach the ReviewerLens server. Check your connection and try again.')
  }
}

const jsonInit = (method: string, body?: unknown): RequestInit =>
  body === undefined
    ? { method }
    : { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }

/** Restores or renews the session. Rejects with ApiError; only a 401/403 ends the session. */
export function refreshSession(): Promise<User> {
  refreshing ??= exclusive(async () => {
    const res = await send('/api/auth/refresh', jsonInit('POST'))
    if (!res.ok) {
      const error = await parseError(res)
      if (res.status === 401 || res.status === 403) endSession()
      throw error
    }
    return startSession((await res.json()) as TokenResponse)
  }).finally(() => {
    refreshing = null
  })
  return refreshing
}

export function signIn(path: 'login' | 'register', body: Record<string, string>): Promise<User> {
  return exclusive(async () => {
    const res = await send(`/api/auth/${path}`, jsonInit('POST', body))
    if (!res.ok) throw await parseError(res)
    return startSession((await res.json()) as TokenResponse)
  })
}

export async function signOut(): Promise<void> {
  await exclusive(async () => {
    const res = await send('/api/auth/logout', jsonInit('POST'))
    if (!res.ok && res.status !== 401) throw await parseError(res)
  })
  signedOut = true
  endSession()
}

/** Sends with the bearer token; on 401 refreshes once and retries once. */
async function authorized(path: string, init: RequestInit): Promise<Response> {
  const attempt = () => {
    const headers = new Headers(init.headers)
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
    return send(path, { ...init, headers })
  }
  const tokenUsed = accessToken
  let res = await attempt()
  if (res.status === 401) {
    // Another call may already have renewed the token while this one was in flight.
    if (!accessToken || accessToken === tokenUsed) await refreshSession()
    res = await attempt()
    if (res.status === 401) endSession()
  }
  if (!res.ok) throw await parseError(res)
  return res
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init = body instanceof FormData ? { method, body } : jsonInit(method, body)
  const res = await authorized(path, init)
  return (res.status === 204 ? undefined : await res.json()) as T
}

/** Rotates the refresh cookie, so it holds the session lock (any refresh must happen outside it). */
export async function changePassword(current_password: string, new_password: string): Promise<void> {
  const post = () => exclusive(async () => {
    const headers = new Headers({ 'Content-Type': 'application/json' })
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
    const res = await send('/api/auth/change-password', {
      method: 'POST', headers, body: JSON.stringify({ current_password, new_password }),
    })
    if (!res.ok) throw await parseError(res)
    startSession((await res.json()) as TokenResponse)
  })
  try {
    await post()
  } catch (error) {
    // A 401 here can mean an expired access token or a wrong current password.
    if (!(error instanceof ApiError) || error.status !== 401) throw error
    await refreshSession()
    await post()
  }
}

/** Opens a protected PDF. The tab is opened during the click so it is not blocked as a pop-up. */
export async function openPdf(path: string, filename: string): Promise<void> {
  const tab = window.open('', '_blank')
  try {
    const res = await authorized(path, { method: 'GET' })
    const url = URL.createObjectURL(new Blob([await res.arrayBuffer()], { type: 'application/pdf' }))
    if (tab) {
      tab.location.href = url
    } else {
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      link.click()
    }
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
  } catch (error) {
    tab?.close()
    throw error
  }
}
