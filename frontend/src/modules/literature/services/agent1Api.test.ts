/**
 * Agent 1 API service tests — no real network calls.
 * Uses globalThis.fetch mock via vi.stubGlobal.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { analyzePdf, type ApiError } from './agent1Api'

function mockFetch(status: number, body: unknown) {
  return vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(body),
  })
}

beforeEach(() => { vi.restoreAllMocks() })

describe('analyzePdf', () => {
  it('sends a POST to /api/agent1/analyze-pdf', async () => {
    const fetchMock = mockFetch(200, { filename: 'test.pdf', analysis: { scores: {} }, pipeline_warnings: [] })
    vi.stubGlobal('fetch', fetchMock)

    const file = new File(['%PDF-fake'], 'report.pdf', { type: 'application/pdf' })
    await analyzePdf({ file }).catch(() => {}) // may fail on parse, just checking fetch call
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/agent1/analyze-pdf',
      expect.objectContaining({ method: 'POST' }),
    )
  })

  it('appends optional fields to FormData when provided', async () => {
    let capturedBody: FormData | undefined
    const fetchMock = vi.fn().mockImplementation((_, init) => {
      capturedBody = init.body as FormData
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) })
    })
    vi.stubGlobal('fetch', fetchMock)

    const file = new File(['%PDF'], 'r.pdf', { type: 'application/pdf' })
    await analyzePdf({
      file,
      projectTitle: 'My Project',
      objectives: 'Obj 1\nObj 2',
    }).catch(() => {})

    expect(capturedBody?.get('project_title')).toBe('My Project')
    expect(capturedBody?.get('objectives')).toBe('Obj 1\nObj 2')
  })

  it('does not append undefined optional fields', async () => {
    let capturedBody: FormData | undefined
    const fetchMock = vi.fn().mockImplementation((_, init) => {
      capturedBody = init.body as FormData
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({}) })
    })
    vi.stubGlobal('fetch', fetchMock)

    const file = new File(['%PDF'], 'r.pdf', { type: 'application/pdf' })
    await analyzePdf({ file }).catch(() => {})
    expect(capturedBody?.get('project_title')).toBeNull()
  })

  it('throws ApiError with error_code on 400 response', async () => {
    const fetchMock = mockFetch(400, {
      detail: { detail: 'Only PDF files are accepted.', error_code: 'INVALID_EXTENSION' },
    })
    vi.stubGlobal('fetch', fetchMock)

    const file = new File(['data'], 'r.docx', { type: 'application/octet-stream' })
    let caught: ApiError | null = null
    try {
      await analyzePdf({ file })
    } catch (e) {
      caught = e as ApiError
    }
    expect(caught).not.toBeNull()
    expect(caught?.error_code).toBe('INVALID_EXTENSION')
    expect(caught?.status).toBe(400)
  })

  it('throws ApiError with LLM_UNAVAILABLE on 503', async () => {
    const fetchMock = mockFetch(503, {
      detail: { detail: 'LLM service unavailable.', error_code: 'LLM_UNAVAILABLE' },
    })
    vi.stubGlobal('fetch', fetchMock)

    const file = new File(['%PDF'], 'r.pdf', { type: 'application/pdf' })
    let caught: ApiError | null = null
    try { await analyzePdf({ file }) } catch (e) { caught = e as ApiError }
    expect(caught?.error_code).toBe('LLM_UNAVAILABLE')
    expect(caught?.status).toBe(503)
  })

  it('returns parsed response on success', async () => {
    const mockResult = {
      filename: 'report.pdf',
      section_identification: { status: 'found', method_used: 'deterministic' },
      project_context: { title: { value: 'Test', status: 'extracted' } },
      analysis: { project_title: 'Test', scores: { overall: 75.0 } },
      pipeline_warnings: [],
    }
    vi.stubGlobal('fetch', mockFetch(200, mockResult))

    const file = new File(['%PDF'], 'report.pdf', { type: 'application/pdf' })
    const result = await analyzePdf({ file })
    expect(result.filename).toBe('report.pdf')
  })
})
