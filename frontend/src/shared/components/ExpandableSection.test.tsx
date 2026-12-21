import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ExpandableSection } from './ExpandableSection'

describe('ExpandableSection', () => {
  it('renders the title', () => {
    render(<ExpandableSection title="My Section">content</ExpandableSection>)
    expect(screen.getByText('My Section')).toBeInTheDocument()
  })

  it('hides content when defaultOpen is false', () => {
    render(
      <ExpandableSection title="Sec" defaultOpen={false}>
        <span>hidden content</span>
      </ExpandableSection>
    )
    expect(screen.queryByText('hidden content')).not.toBeInTheDocument()
  })

  it('shows content when defaultOpen is true', () => {
    render(
      <ExpandableSection title="Sec" defaultOpen>
        <span>visible content</span>
      </ExpandableSection>
    )
    expect(screen.getByText('visible content')).toBeInTheDocument()
  })

  it('toggles content on click', async () => {
    const user = userEvent.setup()
    render(
      <ExpandableSection title="Toggle" defaultOpen={false}>
        <span>toggle content</span>
      </ExpandableSection>
    )
    expect(screen.queryByText('toggle content')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button'))
    expect(screen.getByText('toggle content')).toBeInTheDocument()
    await user.click(screen.getByRole('button'))
    expect(screen.queryByText('toggle content')).not.toBeInTheDocument()
  })

  it('sets aria-expanded correctly', async () => {
    const user = userEvent.setup()
    render(
      <ExpandableSection title="A11y" defaultOpen={false}>content</ExpandableSection>
    )
    const btn = screen.getByRole('button')
    expect(btn).toHaveAttribute('aria-expanded', 'false')
    await user.click(btn)
    expect(btn).toHaveAttribute('aria-expanded', 'true')
  })

  it('renders badge when provided', () => {
    render(
      <ExpandableSection title="Sec" badge={<span>BADGE</span>}>content</ExpandableSection>
    )
    expect(screen.getByText('BADGE')).toBeInTheDocument()
  })

  it('renders subtitle when provided', () => {
    render(
      <ExpandableSection title="Sec" subtitle="the subtitle">content</ExpandableSection>
    )
    expect(screen.getByText('the subtitle')).toBeInTheDocument()
  })

  it('renders a long subtitle in full, without truncating its text content', () => {
    // Regression test: extracted text (a full objective, paper title, etc.)
    // must never be silently shortened — it should wrap, not disappear.
    const longSubtitle =
      'To review existing deep learning approaches for automated fake news ' +
      'detection and identify their strengths and limitations across a wide ' +
      'range of published architectures.'
    render(
      <ExpandableSection title="Objective 1" subtitle={longSubtitle}>content</ExpandableSection>
    )
    expect(screen.getByText(longSubtitle)).toBeInTheDocument()
  })

  it('does not reuse the sub-level wrapper class for the subtitle text', () => {
    // Regression test: the subtitle span and the level="sub" wrapper used to
    // share the same CSS-module class name (`.sub`), so a rule meant for one
    // (single-line, non-wrapping truncation) silently applied to the other
    // too, truncating long extracted text. They must be styled independently.
    const { container } = render(
      <ExpandableSection title="Objective 1" subtitle="some subtitle text" level="sub">
        content
      </ExpandableSection>
    )
    const wrap = container.firstElementChild as HTMLElement
    const subtitleEl = screen.getByText('some subtitle text')
    const wrapClasses = wrap.className.split(/\s+/)
    const subtitleClasses = subtitleEl.className.split(/\s+/)
    expect(wrapClasses.some(c => subtitleClasses.includes(c))).toBe(false)
  })
})
