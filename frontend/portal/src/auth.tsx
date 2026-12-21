import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { ApiError, refreshSession, setSessionListener, wasSignedOut } from './api/client'
import type { Role, User } from './api/types'
import { ErrorState, Loading } from './components/ui'

type Session = { status: 'restoring' } | { status: 'unreachable'; error: unknown } | { status: 'ready'; user: User | null }

const SessionContext = createContext<Session>({ status: 'restoring' })

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>({ status: 'restoring' })

  const restore = useCallback(() => {
    setSession({ status: 'restoring' })
    refreshSession().catch((error: unknown) => {
      const signedOut = error instanceof ApiError && (error.status === 401 || error.status === 403)
      if (!signedOut) setSession({ status: 'unreachable', error })
    })
  }, [])

  useEffect(() => {
    setSessionListener(user => setSession({ status: 'ready', user }))
    restore()
  }, [restore])

  return (
    <SessionContext.Provider value={session}>
      {session.status === 'restoring' && <Loading label="Restoring your session" />}
      {session.status === 'unreachable' && (
        <main className="auth-page"><ErrorState error={session.error} onRetry={restore} /></main>
      )}
      {session.status === 'ready' && children}
    </SessionContext.Provider>
  )
}

export function useSession(): User | null {
  const session = useContext(SessionContext)
  return session.status === 'ready' ? session.user : null
}

/** The signed-in user. Only for components rendered inside RequireUser. */
export function useUser(): User {
  const user = useSession()
  if (!user) throw new Error('useUser must be used inside RequireUser')
  return user
}

export const homeFor = (role: Role) => (role === 'student' ? '/' : '/projects')

export function RequireUser() {
  const user = useSession()
  const location = useLocation()
  if (!user) return <Navigate to="/login" replace state={wasSignedOut() ? null : { from: location.pathname + location.search }} />
  // Remount everything if another tab signed in as someone else.
  return <Outlet key={user.id} />
}

export function RequireRole({ roles }: { roles: Role[] }) {
  const user = useUser()
  return roles.includes(user.role) ? <Outlet /> : <Navigate to={homeFor(user.role)} replace />
}

/** Login and registration: signed-in users are sent on to where they were going. */
export function GuestOnly() {
  const user = useSession()
  const from = (useLocation().state as { from?: unknown } | null)?.from
  if (!user) return <Outlet />
  return <Navigate to={typeof from === 'string' ? from : homeFor(user.role)} replace />
}
