/**
 * Agent 2 API service layer — Architecture Diagram Verification.
 *
 * All HTTP calls to the Agent 2 backend go through here.
 * Components never call fetch() directly.
 */
import type { ArchitectureAnalysisResponse } from '../types'

const BASE = '/api/agent2'

export interface ApiError {
  detail: string
  error_code: string
  status: number
}

/**
 * Upload a PDF and run the full Agent 2 architecture diagram verification pipeline.
 * 
 * This will:
 * 1. Detect all architecture diagrams in the PDF
 * 2. For each diagram: extract visual evidence, verify against paper description
 * 3. Return analysis for each diagram
 * 
 * @param file - PDF file to analyze
 * @returns Promise resolving to architecture analysis response
 * @throws ApiError if request fails
 */
export async function analyzeArchitecture(file: File): Promise<ArchitectureAnalysisResponse> {
  const form = new FormData()
  form.append('file', file)

  const res = await fetch(`${BASE}/analyze-architecture`, { 
    method: 'POST', 
    body: form 
  })

  if (!res.ok) {
    let errorBody: { detail?: { detail?: string; error_code?: string } } = {}
    try { 
      errorBody = await res.json() 
    } catch { 
      /* ignore JSON parse errors */ 
    }
    
    const inner = errorBody?.detail ?? {}
    throw {
      detail: inner.detail ?? `HTTP ${res.status}`,
      error_code: inner.error_code ?? 'UNKNOWN',
      status: res.status,
    } satisfies ApiError
  }

  return res.json() as Promise<ArchitectureAnalysisResponse>
}

/**
 * Check Agent 2 service health status.
 * Verifies that OCR (Tesseract) and LLM services are accessible.
 * 
 * @returns Promise resolving to health status object
 */
export async function checkHealth(): Promise<{
  agent2: string
  services: {
    ocr: string
    llm: string
  }
}> {
  const res = await fetch(`${BASE}/health`)
  
  if (!res.ok) {
    throw new Error(`Health check failed: HTTP ${res.status}`)
  }
  
  return res.json()
}
