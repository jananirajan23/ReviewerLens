/**
 * Agent 1 API service layer.
 *
 * All HTTP calls to the backend go through here.
 * Components never call fetch() directly.
 */
import type { PdfAnalysisResponse } from '../types'

const BASE = '/api/agent1'

export interface UploadOptions {
  file: File
  projectTitle?: string
  problemStatement?: string
  objectives?: string        // newline-separated
  proposedApproach?: string
  claimedResearchGap?: string
}

export interface ApiError {
  detail: string
  error_code: string
  status: number
}

/** Upload a PDF and run the full Agent 1 pipeline. */
export async function analyzePdf(opts: UploadOptions): Promise<PdfAnalysisResponse> {
  const form = new FormData()
  form.append('file', opts.file)
  if (opts.projectTitle)        form.append('project_title', opts.projectTitle)
  if (opts.problemStatement)    form.append('problem_statement', opts.problemStatement)
  if (opts.objectives)          form.append('objectives', opts.objectives)
  if (opts.proposedApproach)    form.append('proposed_approach', opts.proposedApproach)
  if (opts.claimedResearchGap)  form.append('claimed_research_gap', opts.claimedResearchGap)

  const res = await fetch(`${BASE}/analyze-pdf`, { method: 'POST', body: form })

  if (!res.ok) {
    let errorBody: { detail?: { detail?: string; error_code?: string } } = {}
    try { errorBody = await res.json() } catch { /* ignore */ }
    const inner = errorBody?.detail ?? {}
    throw {
      detail: inner.detail ?? `HTTP ${res.status}`,
      error_code: inner.error_code ?? 'UNKNOWN',
      status: res.status,
    } satisfies ApiError
  }

  return res.json() as Promise<PdfAnalysisResponse>
}
