/**
 * Application router.
 *
 * Agent module registration happens here.
 * Each agent gets its own route namespace with upload and result pages.
 */
import { useState } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AppShell } from '../shared/components/AppShell'

// Agent 1 — Literature Survey
import { UploadPage as LiteratureUpload } from '../modules/literature/pages/UploadPage'
import { ResultPage as LiteratureResult } from '../modules/literature/pages/ResultPage'
import type { PdfAnalysisResponse } from '../modules/literature/types'

// Agent 2 — Architecture Diagram Verification
import { UploadPage as ArchitectureUpload } from '../modules/architecture/pages/UploadPage'
import { ResultPage as ArchitectureResult } from '../modules/architecture/pages/ResultPage'
import type { ArchitectureAnalysisResponse } from '../modules/architecture/types'

export function AppRouter() {
  // Agent 1 result state
  const [literatureResult, setLiteratureResult] = useState<PdfAnalysisResponse | null>(null)
  
  // Agent 2 result state
  const [architectureResult, setArchitectureResult] = useState<ArchitectureAnalysisResponse | null>(null)

  return (
    <BrowserRouter>
      <AppShell>
        <Routes>
          <Route path="/" element={<Navigate to="/literature" replace />} />

          {/* Agent 1 — Literature Survey */}
          <Route path="/literature" element={<LiteratureUpload onResult={setLiteratureResult} />} />
          <Route path="/literature/result" element={<LiteratureResult result={literatureResult} />} />

          {/* Agent 2 — Architecture Diagram Verification */}
          <Route path="/architecture" element={<ArchitectureUpload onResult={setArchitectureResult} />} />
          <Route path="/architecture/result" element={<ArchitectureResult result={architectureResult} />} />

          {/* Future agents */}
          {/* <Route path="/alignment/*" element={<AlignmentModule />} /> */}

          {/* Catch-all */}
          <Route path="*" element={<Navigate to="/literature" replace />} />
        </Routes>
      </AppShell>
    </BrowserRouter>
  )
}
