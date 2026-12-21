import { Navigate, Route, Routes } from 'react-router-dom'
import { GuestOnly, RequireRole, RequireUser } from './auth'
import { Shell } from './components/Shell'
import { ScopesPage, UsersPage } from './pages/AdminPages'
import { AccountPage, LoginPage, RegisterPage } from './pages/AuthPages'
import { CheckPage } from './pages/CheckPage'
import { ProjectPage, ProjectsPage } from './pages/ProjectsPages'
import { WorkspacePage } from './pages/WorkspacePage'
import { RunPage } from './run/RunPage'

export function App() {
  return (
    <Routes>
      <Route element={<GuestOnly />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
      </Route>
      <Route element={<RequireUser />}>
        <Route path="/*" element={<SignedIn />} />
      </Route>
    </Routes>
  )
}

function SignedIn() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route element={<RequireRole roles={['student']} />}>
          <Route path="/" element={<WorkspacePage />} />
          <Route path="/literature" element={<CheckPage key="literature" kind="literature" />} />
          <Route path="/architecture" element={<CheckPage key="architecture" kind="architecture" />} />
        </Route>
        <Route element={<RequireRole roles={['faculty', 'admin']} />}>
          <Route path="/projects" element={<ProjectsPage />} />
          <Route path="/projects/:id" element={<ProjectPage />} />
        </Route>
        <Route element={<RequireRole roles={['admin']} />}>
          <Route path="/admin/users" element={<UsersPage />} />
          <Route path="/admin/scopes" element={<ScopesPage />} />
        </Route>
        <Route path="/runs/:id" element={<RunPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
