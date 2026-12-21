/**
 * UploadPage component tests.
 * All API calls are mocked.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { UploadPage } from './UploadPage'
import * as api from '../services/agent1Api'

const mockOnResult = vi.fn()

function renderPage() {
  return render(
    <MemoryRouter>
      <UploadPage onResult={mockOnResult} />
    </MemoryRouter>
  )
}

beforeEach(() => {
  vi.restoreAllMocks()
  mockOnResult.mockReset()
})

describe('UploadPage', () => {
  it('renders the page title', () => {
    renderPage()
    expect(screen.getByText(/Literature Survey Verification/i)).toBeInTheDocument()
  })

  it('renders the file drop zone', () => {
    renderPage()
    expect(screen.getByRole('button', { name: /click or drag/i })).toBeInTheDocument()
  })

  it('submit button is disabled when no file is selected', () => {
    renderPage()
    expect(screen.getByRole('button', { name: /Analyse/i })).toBeDisabled()
  })

  it('shows error for non-PDF file', async () => {
    const user = userEvent.setup()
    renderPage()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    
    // Remove accept attribute temporarily to allow non-PDF upload in test
    input.removeAttribute('accept')
    
    const badFile = new File(['data'], 'report.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
    await user.upload(input, badFile)
    
    // Error message should be displayed
    expect(await screen.findByRole('alert')).toHaveTextContent(/Only PDF files are accepted/i)
  })

  it('enables submit button after valid PDF is selected', async () => {
    const user = userEvent.setup()
    renderPage()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    const pdf = new File(['%PDF-1.4'], 'report.pdf', { type: 'application/pdf' })
    await user.upload(input, pdf)
    expect(screen.getByRole('button', { name: /Analyse/i })).not.toBeDisabled()
  })

  it('shows file name after selecting a PDF', async () => {
    const user = userEvent.setup()
    renderPage()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    const pdf = new File(['%PDF'], 'my_project.pdf', { type: 'application/pdf' })
    await user.upload(input, pdf)
    expect(screen.getByText('my_project.pdf')).toBeInTheDocument()
  })

  it('shows loading state while analysing', async () => {
    vi.spyOn(api, 'analyzePdf').mockImplementation(
      () => new Promise(() => {})  // never resolves
    )
    const user = userEvent.setup()
    renderPage()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    await user.upload(input, new File(['%PDF'], 'r.pdf', { type: 'application/pdf' }))
    await user.click(screen.getByRole('button', { name: /Analyse/i }))
    // Check the status paragraph specifically (not the button)
    expect(await screen.findByRole('status')).toBeInTheDocument()
  })

  it('shows error on API failure', async () => {
    vi.spyOn(api, 'analyzePdf').mockRejectedValue({
      detail: 'LLM service unavailable.',
      error_code: 'LLM_UNAVAILABLE',
      status: 503,
    })
    const user = userEvent.setup()
    renderPage()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    await user.upload(input, new File(['%PDF'], 'r.pdf', { type: 'application/pdf' }))
    await user.click(screen.getByRole('button', { name: /Analyse/i }))
    expect(await screen.findByText(/LLM service unavailable/i)).toBeInTheDocument()
  })

  it('shows optional fields when toggle clicked', async () => {
    const user = userEvent.setup()
    renderPage()
    await user.click(screen.getByText(/Optional: supply or override/i))
    expect(screen.getByPlaceholderText(/Smart Environmental/i)).toBeInTheDocument()
  })

  it('calls onResult with the response on success', async () => {
    const mockResult = { filename: 'r.pdf', analysis: { scores: {} }, pipeline_warnings: [] }
    vi.spyOn(api, 'analyzePdf').mockResolvedValue(mockResult as never)
    const user = userEvent.setup()
    renderPage()
    const input = document.querySelector('input[type="file"]') as HTMLInputElement
    await user.upload(input, new File(['%PDF'], 'r.pdf', { type: 'application/pdf' }))
    await user.click(screen.getByRole('button', { name: /Analyse/i }))
    await waitFor(() => expect(mockOnResult).toHaveBeenCalledWith(mockResult))
  })
})
