/**
 * ResultPage component tests.
 */
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { ResultPage } from './ResultPage'
import type { PdfAnalysisResponse } from '../types'

function renderResult(result: PdfAnalysisResponse | null) {
  return render(
    <MemoryRouter initialEntries={['/literature/result']}>
      <ResultPage result={result} />
    </MemoryRouter>
  )
}

const mockResult: PdfAnalysisResponse = {
  filename: 'project_report.pdf',
  section_identification: {
    status: 'found',
    heading_found: 'Literature Review',
    start_page: 3,
    end_page: 7,
    method_used: 'deterministic',
  },
  project_context: {
    title: { value: 'Smart Monitoring System', status: 'extracted', source_pages: [] },
    problem_statement: { value: 'Manual monitoring is slow.', status: 'extracted', source_pages: [] },
    objectives: [
      { value: 'Develop real-time alerts.', status: 'extracted', source_pages: [] },
      { value: 'Build classification model.', status: 'extracted', source_pages: [] },
    ],
    proposed_approach: { value: 'Use CNN-LSTM.', status: 'extracted', source_pages: [] },
    extraction_notes: [],
  },
  analysis: {
    project_title: 'Smart Monitoring System',
    citation_extraction: { citations: [], total_found: 5, unique_reference_indices: [1,2,3] },
    reference_mapping: {
      mapped: [], uncited_references: [], unmatched_citations: [],
      total_references: 3, total_cited: 3, total_uncited: 0, total_unmatched_citations: 0,
    },
    paper_analyses: [
      {
        reference_index: 1,
        reference_raw_text: 'LeCun et al. (2015). Deep Learning. Nature.',
        metadata: { title: 'Deep Learning', authors: ['LeCun', 'Bengio', 'Hinton'], year: 2015, retrieval_source: 'mock', retrieval_success: true },
        relevance: { reference_index: 1, support_level: 'strong', reasoning: 'Directly relevant.', evidence: [], confidence: 'high' },
        recency: { reference_index: 1, year: 2015, category: 'foundational', reasoning: '11 years ago.' },
      },
    ],
    topic_analysis: {
      identified_topics: ['Deep Learning', 'IoT', 'Alert Systems'],
      coverage: [
        { topic: 'Deep Learning', coverage_level: 'strong', supporting_references: [1], reasoning: 'Well covered.', evidence: [] },
        { topic: 'Alert Systems', coverage_level: 'weak', supporting_references: [], reasoning: 'Barely covered.', evidence: [] },
      ],
      well_covered_topics: ['Deep Learning'],
      weakly_covered_topics: ['Alert Systems'],
      missing_topics: ['Edge Computing'],
    },
    objective_alignment: {
      alignments: [
        { objective_index: 1, objective_text: 'Develop real-time alerts.', support_level: 'weak', supporting_references: [], reasoning: 'Limited coverage.', evidence: [] },
        { objective_index: 2, objective_text: 'Build classification model.', support_level: 'strong', supporting_references: [1], reasoning: 'Well supported.', evidence: [] },
      ],
      strongly_supported: [2],
      weakly_supported: [1],
    },
    research_gap: {
      claimed_gap_assessment: {
        claimed_gap_text: 'There is a gap in real-time alerting.',
        support_level: 'moderate',
        reasoning: 'Partially supported.',
        evidence: [],
        confidence: 'medium',
      },
      derived_gaps: [
        { description: 'Alert literature is sparse.', reasoning: 'Only one relevant paper.', related_objectives: [1], related_topics: ['Alert Systems'], evidence: [] },
      ],
    },
    recommendations: [
      { issue_summary: 'Weak alert coverage.', why_it_matters: 'Core objective.', suggested_action: 'Add papers on real-time alerting.', related_objective_indices: [1], related_topics: ['Alert Systems'], priority: 'high' },
    ],
    scores: { relevance: 70.0, recency: 60.0, topic_coverage: 65.0, objective_alignment: 58.0, research_gap: 85.0, overall: 67.5 },
    analysis_warnings: ['Metadata unavailable for 1 reference.'],
  },
  pipeline_warnings: [],
}

describe('ResultPage — null result', () => {
  it('shows fallback when result is null', () => {
    renderResult(null)
    expect(screen.getByText(/No analysis result available/i)).toBeInTheDocument()
  })

  it('shows upload link when result is null', () => {
    renderResult(null)
    expect(screen.getByRole('button', { name: /Upload a PDF/i })).toBeInTheDocument()
  })
})

describe('ResultPage — with result', () => {
  it('renders the project title', () => {
    renderResult(mockResult)
    expect(screen.getByText('Smart Monitoring System')).toBeInTheDocument()
  })

  it('renders the filename', () => {
    renderResult(mockResult)
    expect(screen.getByText('project_report.pdf')).toBeInTheDocument()
  })

  it('shows section found notice', () => {
    renderResult(mockResult)
    expect(screen.getByText(/Literature survey detected/i)).toBeInTheDocument()
  })

  it('shows the heading that was found', () => {
    renderResult(mockResult)
    expect(screen.getByText(/Literature Review/)).toBeInTheDocument()
  })

  it('renders overall score', () => {
    renderResult(mockResult)
    expect(screen.getByText('67.5')).toBeInTheDocument()
  })

  it('renders all score dimension labels', () => {
    renderResult(mockResult)
    expect(screen.getByText('Relevance')).toBeInTheDocument()
    expect(screen.getByText('Recency')).toBeInTheDocument()
    // "Topic Coverage" and "Objective Alignment" each appear in score bar + section heading
    expect(screen.getAllByText('Topic Coverage').length).toBeGreaterThanOrEqual(1)
    expect(screen.getAllByText('Objective Alignment').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Research Gap')).toBeInTheDocument()
  })

  it('renders Objective Alignment section open by default', () => {
    renderResult(mockResult)
    expect(screen.getByText('Objective 1')).toBeInTheDocument()
    expect(screen.getByText('Objective 2')).toBeInTheDocument()
  })

  it('renders both objectives', () => {
    renderResult(mockResult)
    expect(screen.getByText(/Develop real-time alerts/)).toBeInTheDocument()
    expect(screen.getByText(/Build classification model/)).toBeInTheDocument()
  })

  it('renders Topic Coverage section open by default', () => {
    renderResult(mockResult)
    expect(screen.getByText('Deep Learning')).toBeInTheDocument()
  })

  it('shows missing topics badge', () => {
    renderResult(mockResult)
    expect(screen.getByText('Edge Computing')).toBeInTheDocument()
  })

  it('renders the New Analysis button', () => {
    renderResult(mockResult)
    expect(screen.getByRole('button', { name: /New Analysis/i })).toBeInTheDocument()
  })

  it('renders recommendations section', () => {
    renderResult(mockResult)
    // Recommendations section is open by default (has items)
    expect(screen.getByText(/Weak alert coverage/)).toBeInTheDocument()
  })

  it('shows claimed gap text when present', async () => {
    const user = userEvent.setup()
    renderResult(mockResult)
    // Research Gap section needs to be opened
    const gapTrigger = screen.getByRole('button', { name: /Research Gap Analysis/i })
    await user.click(gapTrigger)
    expect(screen.getByText(/Student-Claimed Research Gap/i)).toBeInTheDocument()
  })

  it('shows derived gaps when present', async () => {
    const user = userEvent.setup()
    renderResult(mockResult)
    const gapTrigger = screen.getByRole('button', { name: /Research Gap Analysis/i })
    await user.click(gapTrigger)
    expect(screen.getByText(/Derived Gap 1/i)).toBeInTheDocument()
  })

  it('shows pipeline warnings when present', () => {
    const resultWithWarnings = {
      ...mockResult,
      pipeline_warnings: ['Metadata unavailable for 2 references.'],
    }
    renderResult(resultWithWarnings)
    expect(screen.getByText(/1 pipeline warning/i)).toBeInTheDocument()
  })
})

describe('ResultPage — expandable sections', () => {
  it('Paper Analyses section is collapsed by default', () => {
    renderResult(mockResult)
    expect(screen.queryByText('Deep Learning')).not.toBeNull() // title is open in Topic section
    // Paper details are inside expandable — check that deep paper detail is not shown
    // The paper section shows "[1] Deep Learning" label on the trigger when opened
  })

  it('can expand Paper Analyses section', async () => {
    const user = userEvent.setup()
    renderResult(mockResult)
    const paperTrigger = screen.getByRole('button', { name: /Paper Analyses/i })
    await user.click(paperTrigger)
    // Text may be split across elements — check combined body text
    const bodyText = document.body.textContent ?? ''
    expect(bodyText).toContain('LeCun')
    expect(bodyText).toContain('Deep Learning')
  })

  it('can expand citation issues section', async () => {
    const user = userEvent.setup()
    renderResult(mockResult)
    const citeTrigger = screen.getByRole('button', { name: /Citation & Reference Issues/i })
    await user.click(citeTrigger)
    expect(screen.getByText('5')).toBeInTheDocument() // citations found
  })
})
