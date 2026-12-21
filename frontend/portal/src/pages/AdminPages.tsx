import { useState, type FormEvent } from 'react'
import { api } from '../api/endpoints'
import type { Role, User } from '../api/types'
import { useUser } from '../auth'
import {
  Badge, ConfirmButton, Dialog, Empty, Field, FormError, LoadedView, Notice, PASSWORD_RULES, Panel, Select, TableWrap,
} from '../components/ui'
import { useAction, useLoad, useTitle } from '../lib/hooks'
import { ROLE_LABEL } from '../lib/labels'

const EMPTY_USER = { display_name: '', email: '', role: 'faculty' as Role, password: '' }

function CreateUser({ onCreated }: { onCreated: () => Promise<unknown> }) {
  const [form, setForm] = useState(EMPTY_USER)
  const [created, setCreated] = useState<string | null>(null)
  const { busy, error, run } = useAction()
  const set = (patch: Partial<typeof form>) => { setCreated(null); setForm(f => ({ ...f, ...patch })) }
  return (
    <Panel title="Create a user">
      <form className="stack" onSubmit={async (e: FormEvent) => {
        e.preventDefault()
        const body = { ...form, display_name: form.display_name.trim(), email: form.email.trim() }
        if (await run(() => api.createUser(body))) {
          setForm({ ...EMPTY_USER, role: form.role })
          setCreated(body.email)
          await onCreated()
        }
      }}>
        <div className="form-grid">
          <Field label="Full name" autoComplete="off" required value={form.display_name} onChange={e => set({ display_name: e.target.value })} />
          <Field label="Email" type="email" autoComplete="off" required value={form.email} onChange={e => set({ email: e.target.value })} />
          <Select label="Role" value={form.role} onChange={v => set({ role: v as Role })}>
            {(Object.keys(ROLE_LABEL) as Role[]).map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </Select>
          <Field label="Initial password" type="password" autoComplete="new-password" required {...PASSWORD_RULES}
            hint="10 to 128 characters. Ask them to change it after signing in."
            value={form.password} onChange={e => set({ password: e.target.value })} />
        </div>
        <FormError error={error} />
        {created && <div role="status"><Notice tone="success">Account created for {created}.</Notice></div>}
        <div><button className="btn btn-primary" disabled={busy}>{busy ? 'Creating…' : 'Create user'}</button></div>
      </form>
    </Panel>
  )
}

function ResetPassword({ user, onClose, onDone }: { user: User; onClose: () => void; onDone: () => void }) {
  const [password, setPassword] = useState('')
  const { busy, error, run } = useAction()
  return (
    <Dialog title={`Reset password for ${user.display_name}`} onClose={onClose} busy={busy}>
      <form className="stack" onSubmit={async (e: FormEvent) => {
        e.preventDefault()
        if (await run(() => api.updateUser(user.id, { new_password: password }))) onDone()
      }}>
        <Field label="New password" type="password" autoComplete="new-password" required {...PASSWORD_RULES}
          value={password} onChange={e => setPassword(e.target.value)} />
        <FormError error={error} />
        <div className="row">
          <button className="btn btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Reset password'}</button>
          <button type="button" className="btn" disabled={busy} onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

export function UsersPage() {
  useTitle('Users')
  const me = useUser()
  const users = useLoad(api.users)
  const [resetting, setResetting] = useState<User | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const { busy, error, run } = useAction()
  const setActive = async (user: User, is_active: boolean) => {
    await api.updateUser(user.id, { is_active })
    await users.reload()
  }
  return (
    <>
      <header className="page-head"><h1>Users</h1></header>
      <CreateUser onCreated={users.reload} />
      <FormError error={error} />
      <div role="status">{notice && <Notice tone="success">{notice}</Notice>}</div>
      <LoadedView source={users}>
        {data => (
          <TableWrap label="Users">
            <table>
              <thead><tr><th scope="col">Name</th><th scope="col">Role</th><th scope="col">Access</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {data.map(u => (
                  <tr key={u.id}>
                    <td><strong>{u.display_name}</strong>{u.id === me.id && <span className="muted small"> (you)</span>}<span className="small muted block">{u.email}</span></td>
                    <td>{ROLE_LABEL[u.role]}</td>
                    <td><Badge label={u.is_active ? 'Active' : 'Deactivated'} tone={u.is_active ? 'strong' : 'muted'} /></td>
                    <td>
                      {u.id === me.id ? <span className="small muted">Use Account to change your password</span> : (
                        <div className="row nowrap">
                          <button type="button" className="btn btn-small" onClick={() => { setNotice(null); setResetting(u) }}>
                            Reset password<span className="sr-only"> for {u.display_name}</span>
                          </button>
                          {u.is_active
                            ? <ConfirmButton className="btn btn-small" label="Deactivate" title={`Deactivate ${u.display_name}?`} confirmLabel="Deactivate user"
                                message="They will not be able to sign in. Their projects, feedback and history are kept." onConfirm={() => setActive(u, false)} />
                            : <button type="button" className="btn btn-small" disabled={busy} onClick={() => run(() => setActive(u, true))}>Activate</button>}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>
        )}
      </LoadedView>
      {resetting && (
        <ResetPassword user={resetting} onClose={() => setResetting(null)}
          onDone={() => { setNotice(`Password reset for ${resetting.display_name}.`); setResetting(null) }} />
      )}
    </>
  )
}

function GrantAccess({ users, onGranted }: { users: User[]; onGranted: () => Promise<unknown> }) {
  const [form, setForm] = useState({ faculty_id: '', department: '', program: '' })
  const { busy, error, setError, run } = useAction()
  const faculty = users.filter(u => u.role === 'faculty' && u.is_active)
  if (!faculty.length) return <Empty>There are no active faculty accounts. Create one under Users first.</Empty>

  async function add(e: FormEvent) {
    e.preventDefault()
    const department = form.department.trim()
    const program = form.program.trim()
    if (!department && !program) return setError('Enter a department, a program, or both.')
    const added = await run(async () => {
      await api.createScope({ faculty_id: form.faculty_id, ...(department && { department }), ...(program && { program }) })
      await onGranted()
    })
    if (added) setForm(f => ({ ...f, department: '', program: '' }))
  }

  return (
    <form className="stack" onSubmit={add}>
      <div className="form-grid">
        <Select label="Faculty member" required value={form.faculty_id} onChange={v => setForm(f => ({ ...f, faculty_id: v }))}>
          <option value="">Choose a faculty member</option>
          {faculty.map(u => <option key={u.id} value={u.id}>{u.display_name} ({u.email})</option>)}
        </Select>
        <Field label="Department" value={form.department} onChange={e => setForm(f => ({ ...f, department: e.target.value }))} hint="Must match the name used on projects." />
        <Field label="Program" optional value={form.program} onChange={e => setForm(f => ({ ...f, program: e.target.value }))} hint="Leave empty to cover every program." />
      </div>
      <FormError error={error} />
      <div><button className="btn btn-primary" disabled={busy}>{busy ? 'Granting…' : 'Grant access'}</button></div>
    </form>
  )
}

export function ScopesPage() {
  useTitle('Faculty access')
  const scopes = useLoad(api.scopes)
  const users = useLoad(api.users)
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Faculty access</h1>
          <p className="muted">Faculty can review only the projects their access covers. A department on its own covers all of its programs; add a program to limit access to that program.</p>
        </div>
      </header>
      <Panel title="Grant access">
        <LoadedView source={users}>{data => <GrantAccess users={data} onGranted={scopes.reload} />}</LoadedView>
      </Panel>
      <LoadedView source={scopes}>
        {data => data.length === 0 ? <Empty>No faculty access has been granted yet.</Empty> : (
          <TableWrap label="Faculty access">
            <table>
              <thead><tr><th scope="col">Faculty member</th><th scope="col">Department</th><th scope="col">Program</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {data.map(s => (
                  <tr key={s.id}>
                    <td><strong>{s.faculty_name}</strong><span className="small muted block">{s.faculty_email}</span></td>
                    <td>{s.department || 'All departments'}</td>
                    <td>{s.program || 'All programs'}</td>
                    <td>
                      <ConfirmButton className="btn btn-small" label="Remove" title="Remove this access?" confirmLabel="Remove access"
                        message={`${s.faculty_name} will no longer see projects covered only by this entry.`}
                        onConfirm={async () => { await api.deleteScope(s.id); await scopes.reload() }} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>
        )}
      </LoadedView>
    </>
  )
}
