import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { EvidenceBlock } from './EvidenceBlock'
import type { Evidence } from '../../modules/literature/types'

const directEvidence: Evidence = {
  source: 'paper_abstract',
  content: 'The paper demonstrates high accuracy on benchmark datasets.',
  location: 'reference index 3',
  is_inference: false,
}

const inferredEvidence: Evidence = {
  source: 'model_inference',
  content: 'This paper appears to address anomaly detection.',
  is_inference: true,
}

describe('EvidenceBlock', () => {
  it('renders nothing for empty evidence array', () => {
    const { container } = render(<EvidenceBlock evidence={[]} />)
    expect(container.firstChild).toBeNull()
  })

  it('renders the Evidence heading', () => {
    render(<EvidenceBlock evidence={[directEvidence]} />)
    expect(screen.getByText('Evidence')).toBeInTheDocument()
  })

  it('renders evidence content', () => {
    render(<EvidenceBlock evidence={[directEvidence]} />)
    expect(screen.getByText(/high accuracy on benchmark/)).toBeInTheDocument()
  })

  it('shows the source label', () => {
    render(<EvidenceBlock evidence={[directEvidence]} />)
    expect(screen.getByText(/Abstract/i)).toBeInTheDocument()
  })

  it('shows the location when provided', () => {
    render(<EvidenceBlock evidence={[directEvidence]} />)
    expect(screen.getByText(/reference index 3/)).toBeInTheDocument()
  })

  it('marks inferred evidence with inference label', () => {
    render(<EvidenceBlock evidence={[inferredEvidence]} />)
    // The inference tag appears somewhere in the rendered output
    const allText = document.body.textContent ?? ''
    expect(allText.toLowerCase()).toContain('inference')
  })

  it('renders multiple evidence items', () => {
    render(<EvidenceBlock evidence={[directEvidence, inferredEvidence]} />)
    expect(screen.getByText(/high accuracy/)).toBeInTheDocument()
    expect(screen.getByText(/anomaly detection/)).toBeInTheDocument()
  })
})
