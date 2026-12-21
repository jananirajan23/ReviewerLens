import { useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { ResultPage as ArchitectureResult } from '@/modules/architecture/pages/ResultPage'
import { UploadPage as ArchitectureUpload } from '@/modules/architecture/pages/UploadPage'
import type { ArchitectureAnalysisResponse } from '@/modules/architecture/types'
import { ResultPage as LiteratureResult } from '@/modules/literature/pages/ResultPage'
import { UploadPage as LiteratureUpload } from '@/modules/literature/pages/UploadPage'
import type { PdfAnalysisResponse } from '@/modules/literature/types'
import { GuestOnly, RequireRole, RequireUser } from './auth'
import { Shell } from './components/Shell'
import { ScopesPage, UsersPage } from './pages/AdminPages'
import { AccountPage, LoginPage, RegisterPage } from './pages/AuthPages'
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

/** Holds the standalone tools' last result; it is discarded when the user changes or signs out. */
function SignedIn() {
  const [literature, setLiterature] = useState<PdfAnalysisResponse | null>(null)
  const [architecture, setArchitecture] = useState<ArchitectureAnalysisResponse | null>(null)
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route element={<RequireRole roles={['student']} />}>
          <Route path="/" element={<WorkspacePage />} />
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
        <Route path="/literature" element={<LiteratureUpload onResult={setLiterature} />} />
        <Route path="/literature/result" element={<LiteratureResult result={literature} />} />
        <Route path="/architecture" element={<ArchitectureUpload onResult={setArchitecture} />} />
        <Route path="/architecture/result" element={<ArchitectureResult result={architecture} />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
