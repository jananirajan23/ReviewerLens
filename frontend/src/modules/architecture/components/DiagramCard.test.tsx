/**
 * Tests for DiagramCard component.
 */
import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { DiagramCard } from './DiagramCard'
import type { DiagramAnalysis } from '../types'

const mockAnalysis: DiagramAnalysis = {
  diagram_candidate: {
    diagram_id: 'page1_img1',
    page: 3,
    detection_status: 'architecture',
    confidence: 0.85,
    caption: 'Figure 1: System Architecture Overview',
    context: 'The proposed system architecture...',
    detection_notes: ['Found 2 architecture-related keywords']
  },
  image_base64: 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  evidence: {
    diagram: {
      page: 3,
      image_width: 800,
      image_height: 600
    },
    components: [
      {
        id: 'C1',
        raw_text: 'FastAPI',
        normalized_text: 'fastapi',
        bbox: [100, 100, 200, 150],
        center: [150, 125],
        visual_region: 'top-left',
        ocr_confidence: 0.92,
        component_confidence: 0.88
      },
      {
        id: 'C2',
        raw_text: 'React',
        normalized_text: 'react',
        bbox: [300, 100, 400, 150],
        center: [350, 125],
        visual_region: 'top-right',
        ocr_confidence: 0.95,
        component_confidence: 0.90
      }
    ],
    connections: [
      {
        source: 'C1',
        target: 'C2',
        direction: 'forward',
        confidence: 0.75,
        evidence_type: 'arrow'
      }
    ],
    extraction_summary: {
      total_components: 2,
      labeled_components: 2,
      unlabeled_components: 0,
      total_connections: 1,
      ocr_method: 'enhanced_multi_strategy'
    },
    evidence_quality: {
      ocr: 0.93,
      components: 1.0,
      connectivity: 0.5,
      overall: 0.81
    },
    extraction_warnings: []
  },
  verification: {
    status: 'consistent',
    confidence: 0.88,
    matched_components: [
      {
        paper_name: 'Backend API',
        diagram_component: 'C1',
        confidence: 0.85,
        reasoning: 'FastAPI matches the backend API component mentioned in the paper'
      },
      {
        paper_name: 'Frontend',
        diagram_component: 'C2',
        confidence: 0.90,
        reasoning: 'React matches the frontend framework described'
      }
    ],
    potentially_missing: [],
    potentially_extra: [],
    relationship_findings: [
      {
        finding: 'API-Frontend connection detected',
        evidence: 'Arrow from C1 to C2 supports described client-server architecture'
      }
    ],
    uncertain_findings: [],
    llm_reasoning: 'The diagram is consistent with the paper description. Both main components are present and correctly labeled.',
    evidence_assessment: 'Evidence quality is good (81%). OCR successfully extracted component labels with high confidence.'
  },
  analysis_warnings: []
}

describe('DiagramCard', () => {
  it('renders diagram number and page', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText(/Diagram 1/)).toBeInTheDocument()
    expect(screen.getByText(/Page 3/)).toBeInTheDocument()
  })
  
  it('displays verification status badge', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText('Consistent')).toBeInTheDocument()
  })
  
  it('renders diagram image when provided', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    const img = screen.getByAlt(/Architecture diagram from page 3/)
    expect(img).toBeInTheDocument()
    expect(img).toHaveAttribute('src', expect.stringContaining('data:image/png;base64'))
  })
  
  it('displays caption when available', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText('Figure 1: System Architecture Overview')).toBeInTheDocument()
  })
  
  it('shows detection confidence', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText(/85% confidence/)).toBeInTheDocument()
  })
  
  it('displays matched components count', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText(/2 components matched/)).toBeInTheDocument()
  })
  
  it('shows matched component details', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText('Backend API')).toBeInTheDocument()
    expect(screen.getByText('Frontend')).toBeInTheDocument()
  })
  
  it('displays evidence quality metrics', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    // Quality should be shown as percentage
    expect(screen.getByText(/81%/)).toBeInTheDocument()
  })
  
  it('shows extracted components', () => {
    render(<DiagramCard analysis={mockAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText(/FastAPI/)).toBeInTheDocument()
    expect(screen.getByText(/React/)).toBeInTheDocument()
  })
  
  it('renders with no-diagrams scenario', () => {
    const noDiagramsAnalysis = {
      ...mockAnalysis,
      evidence: {
        ...mockAnalysis.evidence,
        components: [],
        connections: []
      }
    }
    
    render(<DiagramCard analysis={noDiagramsAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText(/Diagram 1/)).toBeInTheDocument()
  })
  
  it('handles inconsistent status', () => {
    const inconsistentAnalysis = {
      ...mockAnalysis,
      verification: {
        ...mockAnalysis.verification,
        status: 'potential_inconsistency' as const,
        potentially_missing: [
          {
            component: 'Database',
            reasoning: 'Paper mentions database but not detected in diagram'
          }
        ]
      }
    }
    
    render(<DiagramCard analysis={inconsistentAnalysis} diagramNumber={1} />)
    
    expect(screen.getByText('Potential Inconsistency')).toBeInTheDocument()
    expect(screen.getByText('Database')).toBeInTheDocument()
  })
})
