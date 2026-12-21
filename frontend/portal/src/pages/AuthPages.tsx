import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { changePassword, signIn } from '../api/client'
import { useUser } from '../auth'
import { Field, FormError, Notice, PASSWORD_RULES, Panel } from '../components/ui'
import { useAction, useTitle } from '../lib/hooks'
import { ROLE_LABEL } from '../lib/labels'

function AuthCard({ title, children }: { title: string; children: ReactNode }) {
  useTitle(title)
  return (
    <main className="auth-page">
      <p className="auth-brand">ReviewerLens</p>
      <p className="muted auth-sub">Staged project-report review for students and faculty</p>
      <div className="panel">
        <h1>{title}</h1>
        {children}
      </div>
    </main>
  )
}

export function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { busy, error, run } = useAction()
  const state: unknown = useLocation().state
  return (
    <AuthCard title="Sign in">
      <form className="stack" onSubmit={(e: FormEvent) => {
        e.preventDefault()
        void run(() => signIn('login', { email: email.trim(), password }))
      }}>
        <Field label="Email" type="email" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} />
        <Field label="Password" type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} />
        <FormError error={error} />
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      <p className="small auth-foot">New student? <Link to="/register" state={state}>Create an account</Link>. Faculty accounts are created by an administrator.</p>
    </AuthCard>
  )
}

export function RegisterPage() {
  const [form, setForm] = useState({ display_name: '', email: '', password: '', confirm: '' })
  const { busy, error, setError, run } = useAction()
  const state: unknown = useLocation().state
  const bind = (key: keyof typeof form) => ({
    value: form[key], onChange: (e: { target: { value: string } }) => setForm(f => ({ ...f, [key]: e.target.value })),
  })
  return (
    <AuthCard title="Create a student account">
      <form className="stack" onSubmit={(e: FormEvent) => {
        e.preventDefault()
        if (form.password !== form.confirm) return setError('The two passwords do not match.')
        void run(() => signIn('register', { email: form.email.trim(), password: form.password, display_name: form.display_name.trim() }))
      }}>
        <Field label="Full name" autoComplete="name" required {...bind('display_name')} />
        <Field label="Email" type="email" autoComplete="username" required {...bind('email')} />
        <Field label="Password" type="password" autoComplete="new-password" required {...PASSWORD_RULES} {...bind('password')} />
        <Field label="Confirm password" type="password" autoComplete="new-password" required {...bind('confirm')} />
        <FormError error={error} />
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
      </form>
      <p className="small auth-foot">Already registered? <Link to="/login" state={state}>Sign in</Link></p>
    </AuthCard>
  )
}

export function AccountPage() {
  useTitle('Account')
  const user = useUser()
  const [form, setForm] = useState({ current: '', next: '', confirm: '' })
  const [saved, setSaved] = useState(false)
  const { busy, error, setError, run } = useAction()
  const bind = (key: keyof typeof form) => ({
    value: form[key], onChange: (e: { target: { value: string } }) => { setSaved(false); setForm(f => ({ ...f, [key]: e.target.value })) },
  })
  return (
    <div className="narrow">
      <header className="page-head"><h1>Account</h1></header>
      <Panel title="Your details">
        <dl className="facts">
          <div><dt>Name</dt><dd>{user.display_name}</dd></div>
          <div><dt>Email</dt><dd className="wrap">{user.email}</dd></div>
          <div><dt>Role</dt><dd>{ROLE_LABEL[user.role]}</dd></div>
        </dl>
      </Panel>
      <Panel title="Change password">
        <form className="stack" onSubmit={async (e: FormEvent) => {
          e.preventDefault()
          if (form.next !== form.confirm) return setError('The two new passwords do not match.')
          if (await run(() => changePassword(form.current, form.next))) {
            setForm({ current: '', next: '', confirm: '' })
            setSaved(true)
          }
        }}>
          <Field label="Current password" type="password" autoComplete="current-password" required {...bind('current')} />
          <Field label="New password" type="password" autoComplete="new-password" required {...PASSWORD_RULES} {...bind('next')} />
          <Field label="Confirm new password" type="password" autoComplete="new-password" required {...bind('confirm')} />
          <FormError error={error} />
          {saved && <div role="status"><Notice tone="success">Password changed.</Notice></div>}
          <div><button className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Change password'}</button></div>
        </form>
      </Panel>
    </div>
  )
}
