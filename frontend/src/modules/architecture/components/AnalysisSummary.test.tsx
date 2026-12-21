/**
 * Tests for AnalysisSummary component.
 */
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { AnalysisSummary } from './AnalysisSummary'
import type { ArchitectureAnalysisResponse } from '../types'

const mockResponse: ArchitectureAnalysisResponse = {
  filename: 'test-paper.pdf',
  total_pages: 15,
  diagrams_detected: 2,
  diagram_analyses: [
    {
      diagram_candidate: {
        diagram_id: 'page3_img1',
        page: 3,
        detection_status: 'architecture',
        confidence: 0.85,
        caption: null,
        context: null,
        detection_notes: []
      },
      image_base64: null,
      evidence: {
        diagram: { page: 3, image_width: 800, image_height: 600 },
        components: [],
        connections: [],
        extraction_summary: {
          total_components: 3,
          labeled_components: 3,
          unlabeled_components: 0,
          total_connections: 2,
          ocr_method: 'enhanced_multi_strategy'
        },
        evidence_quality: { ocr: 0.85, components: 1.0, connectivity: 0.67, overall: 0.84 },
        extraction_warnings: []
      },
      verification: {
        status: 'consistent',
        confidence: 0.88,
        matched_components: [],
        potentially_missing: [],
        potentially_extra: [],
        relationship_findings: [],
        uncertain_findings: [],
        llm_reasoning: 'Consistent',
        evidence_assessment: 'Good'
      },
      analysis_warnings: []
    },
    {
      diagram_candidate: {
        diagram_id: 'page7_img1',
        page: 7,
        detection_status: 'architecture',
        confidence: 0.78,
        caption: null,
        context: null,
        detection_notes: []
      },
      image_base64: null,
      evidence: {
        diagram: { page: 7, image_width: 800, image_height: 600 },
        components: [],
        connections: [],
        extraction_summary: {
          total_components: 2,
          labeled_components: 2,
          unlabeled_components: 0,
          total_connections: 1,
          ocr_method: 'enhanced_multi_strategy'
        },
        evidence_quality: { ocr: 0.75, components: 1.0, connectivity: 0.50, overall: 0.75 },
        extraction_warnings: []
      },
      verification: {
        status: 'insufficient_evidence',
        confidence: 0.50,
        matched_components: [],
        potentially_missing: [],
        potentially_extra: [],
        relationship_findings: [],
        uncertain_findings: ['Low OCR quality affects verification'],
        llm_reasoning: 'Insufficient evidence',
        evidence_assessment: 'Limited'
      },
      analysis_warnings: []
    }
  ],
  pipeline_warnings: [],
  processing_summary: {
    total_candidates: 3,
    architecture_diagrams: 2,
    successfully_analyzed: 2,
    failed_analyses: 0,
    average_evidence_quality: 0.795
  }
}

describe('AnalysisSummary', () => {
  it('renders filename', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    expect(screen.getByText('test-paper.pdf')).toBeInTheDocument()
  })
  
  it('displays diagram count', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    expect(screen.getByText('2')).toBeInTheDocument()
    expect(screen.getByText('Diagrams Analyzed')).toBeInTheDocument()
  })
  
  it('shows total pages', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    expect(screen.getByText('15')).toBeInTheDocument()
    expect(screen.getByText('Total Pages')).toBeInTheDocument()
  })
  
  it('displays average evidence quality', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    // 79.5% rounded to 80%
    expect(screen.getByText('80%')).toBeInTheDocument()
    expect(screen.getByText('Avg. Evidence Quality')).toBeInTheDocument()
  })
  
  it('shows status distribution', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    expect(screen.getByText('Consistent')).toBeInTheDocument()
    expect(screen.getByText('Insufficient Evidence')).toBeInTheDocument()
    expect(screen.getByText('1 diagram')).toBeInTheDocument()
  })
  
  it('displays processing details', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    expect(screen.getByText(/Diagram Candidates Detected:/)).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument()
  })
  
  it('handles zero diagrams scenario', () => {
    const noDiagramsResponse = {
      ...mockResponse,
      diagrams_detected: 0,
      diagram_analyses: [],
      processing_summary: {
        total_candidates: 1,
        architecture_diagrams: 0,
        successfully_analyzed: 0
      }
    }
    
    render(<AnalysisSummary response={noDiagramsResponse} />)
    
    expect(screen.getByText('0')).toBeInTheDocument()
    expect(screen.getByText('Diagrams Analyzed')).toBeInTheDocument()
  })
  
  it('displays pipeline warnings when present', () => {
    const responseWithWarnings = {
      ...mockResponse,
      pipeline_warnings: [
        'Only 10/15 pages had extractable text',
        'One diagram failed to extract'
      ]
    }
    
    render(<AnalysisSummary response={responseWithWarnings} />)
    
    expect(screen.getByText('Pipeline Warnings')).toBeInTheDocument()
    expect(screen.getByText(/Only 10\/15 pages/)).toBeInTheDocument()
  })
  
  it('hides pipeline warnings section when none present', () => {
    render(<AnalysisSummary response={mockResponse} />)
    
    expect(screen.queryByText('Pipeline Warnings')).not.toBeInTheDocument()
  })
})
