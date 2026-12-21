import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { signOut } from '../api/client'
import { useUser } from '../auth'
import type { Role } from '../api/types'
import { useAction } from '../lib/hooks'
import { ROLE_LABEL } from '../lib/labels'
import { ErrorBoundary, FormError } from './ui'

const NAV: Record<Role, [path: string, label: string][]> = {
  student: [['/', 'My project']],
  faculty: [['/projects', 'Projects']],
  admin: [['/projects', 'Projects'], ['/admin/users', 'Users'], ['/admin/scopes', 'Faculty access']],
}
const TOOLS: [string, string][] = [['/literature', 'Literature survey'], ['/architecture', 'Architecture diagrams']]

function NavGroup({ label, items }: { label: string; items: [string, string][] }) {
  return (
    <>
      <p className="nav-label">{label}</p>
      <ul>{items.map(([to, text]) => <li key={to}><NavLink to={to} end={to === '/'}>{text}</NavLink></li>)}</ul>
    </>
  )
}

export function Shell() {
  const user = useUser()
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  const { busy, error, run } = useAction()
  const main = useRef<HTMLElement>(null)
  const shownPath = useRef(pathname)

  useEffect(() => {
    if (shownPath.current === pathname) return
    shownPath.current = pathname
    setMenuOpen(false)
    window.scrollTo(0, 0)
    main.current?.focus({ preventScroll: true })
  }, [pathname])

  return (
    <div className="shell">
      <a className="skip-link" href="#content">Skip to content</a>
      <header className="topbar">
        <button type="button" className="menu-btn" aria-expanded={menuOpen} aria-controls="portal-nav" onClick={() => setMenuOpen(o => !o)}>Menu</button>
        <span className="brand">ReviewerLens</span>
        <span className="who">
          <span className="who-name">{user.display_name}</span>
          <span className="who-role">{ROLE_LABEL[user.role]}</span>
        </span>
        <button type="button" className="topbar-btn" disabled={busy}
          onClick={() => run(async () => { await signOut(); navigate('/login', { replace: true, state: null }) })}>
          {busy ? 'Signing out…' : 'Sign out'}
        </button>
      </header>
      <div className="shell-body">
        <nav id="portal-nav" className={`sidenav ${menuOpen ? 'sidenav-open' : ''}`} aria-label="Main">
          <NavGroup label={user.role === 'admin' ? 'Administration' : 'Reviews'} items={NAV[user.role]} />
          <NavGroup label="Standalone tools" items={TOOLS} />
          <NavGroup label="Settings" items={[['/account', 'Account']]} />
        </nav>
        <main id="content" ref={main} tabIndex={-1}>
          <FormError error={error} />
          <ErrorBoundary key={pathname} label="This page"><Outlet /></ErrorBoundary>
        </main>
      </div>
    </div>
  )
}
