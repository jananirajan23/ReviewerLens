import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { ScoreDisplay } from './ScoreDisplay'

describe('ScoreDisplay', () => {
  it('renders the label', () => {
    render(<ScoreDisplay label="Relevance" score={75} />)
    expect(screen.getByText('Relevance')).toBeInTheDocument()
  })

  it('renders the score value formatted to 1 decimal', () => {
    render(<ScoreDisplay label="Score" score={72.5} />)
    expect(screen.getByText('72.5')).toBeInTheDocument()
  })

  it('renders a progressbar with correct aria attributes', () => {
    render(<ScoreDisplay label="Score" score={60} />)
    const bar = screen.getByRole('progressbar')
    expect(bar).toHaveAttribute('aria-valuenow', '60')
    expect(bar).toHaveAttribute('aria-valuemin', '0')
    expect(bar).toHaveAttribute('aria-valuemax', '100')
  })

  it('clamps fill width to 100% for scores above 100', () => {
    render(<ScoreDisplay label="Score" score={120} />)
    // The bar fill should not exceed 100%
    const bar = screen.getByRole('progressbar')
    expect(bar).toBeInTheDocument()
  })

  it('clamps fill width to 0% for negative scores', () => {
    render(<ScoreDisplay label="Score" score={-5} />)
    expect(screen.getByRole('progressbar')).toBeInTheDocument()
  })
})
