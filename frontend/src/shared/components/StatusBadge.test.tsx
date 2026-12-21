import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { StatusBadge, supportVariant, coverageVariant, recencyVariant } from './StatusBadge'

describe('StatusBadge', () => {
  it('renders the label text', () => {
    render(<StatusBadge label="Strong" variant="strong" />)
    expect(screen.getByText('Strong')).toBeInTheDocument()
  })

  it('renders a span element', () => {
    const { container } = render(<StatusBadge label="x" variant="weak" />)
    expect(container.querySelector('span')).toBeInTheDocument()
  })

  it('renders with accessible text', () => {
    render(<StatusBadge label="Moderate" variant="moderate" />)
    expect(screen.getByText('Moderate')).toBeInTheDocument()
  })
})

describe('supportVariant', () => {
  it('maps strong → strong', () => expect(supportVariant('strong')).toBe('strong'))
  it('maps moderate → moderate', () => expect(supportVariant('moderate')).toBe('moderate'))
  it('maps weak → weak', () => expect(supportVariant('weak')).toBe('weak'))
  it('maps none → none', () => expect(supportVariant('none')).toBe('none'))
  it('maps unknown → muted', () => expect(supportVariant('anything')).toBe('muted'))
})

describe('coverageVariant', () => {
  it('maps strong → strong', () => expect(coverageVariant('strong')).toBe('strong'))
  it('maps missing → missing', () => expect(coverageVariant('missing')).toBe('missing'))
  it('maps unknown → muted', () => expect(coverageVariant('xyz')).toBe('muted'))
})

describe('recencyVariant', () => {
  it('maps recent → strong', () => expect(recencyVariant('recent')).toBe('strong'))
  it('maps older_relevant → moderate', () => expect(recencyVariant('older_relevant')).toBe('moderate'))
  it('maps potentially_outdated → weak', () => expect(recencyVariant('potentially_outdated')).toBe('weak'))
  it('maps unknown → muted', () => expect(recencyVariant('unknown')).toBe('muted'))
})
