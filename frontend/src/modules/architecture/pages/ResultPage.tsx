/**
 * ResultPage — Agent 2 architecture analysis results display.
 *
 * Shows analysis results for all detected architecture diagrams.
 * Handles multi-diagram display, no-diagrams case, and navigation.
 */
import { Navigate, useNavigate } from 'react-router-dom'
import type { ArchitectureAnalysisResponse } from '../types'
import { AnalysisSummary } from '../components/AnalysisSummary'
import { DiagramCard } from '../components/DiagramCard'
import styles from './ResultPage.module.css'

export function ResultPage({
  result,
}: {
  result: ArchitectureAnalysisResponse | null
}) {
  const navigate = useNavigate()

  // Redirect if no result
  if (!result) {
    return <Navigate to="/architecture" replace />
  }

  const { diagrams_detected, diagram_analyses } = result

  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <button
          onClick={() => navigate('/architecture')}
          className={styles.backBtn}
        >
          ← Analyze Another PDF
        </button>
        <h1 className={styles.title}>Architecture Analysis Results</h1>
      </div>

      {/* Summary */}
      <AnalysisSummary response={result} />

      {/* No diagrams case */}
      {diagrams_detected === 0 && (
        <div className={styles.noDiagrams}>
          <svg className={styles.emptyIcon} viewBox="0 0 24 24" fill="none">
            <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="2" />
            <path
              d="M12 8v4m0 4h.01"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
          <h2>No Architecture Diagrams Detected</h2>
          <p>
            No architecture or system diagrams were confidently identified in this PDF.
          </p>
          <p className={styles.suggestions}>
            This could mean:
          </p>
          <ul>
            <li>The paper may not contain architecture diagrams</li>
            <li>Diagrams may be present but not labeled with architecture-related terms</li>
            <li>Figure detection may have failed for technical reasons</li>
          </ul>
          <button
            onClick={() => navigate('/architecture')}
            className={styles.retryBtn}
          >
            Try Another Document
          </button>
        </div>
      )}

      {/* Diagram analyses */}
      {diagrams_detected > 0 && (
        <div className={styles.diagrams}>
          <h2 className={styles.sectionTitle}>
            {diagrams_detected} Diagram{diagrams_detected !== 1 ? 's' : ''} Analyzed
          </h2>
          {diagram_analyses.map((analysis, index) => (
            <DiagramCard
              key={analysis.diagram_candidate.diagram_id}
              analysis={analysis}
              diagramNumber={index + 1}
            />
          ))}
        </div>
      )}

      {/* Footer actions */}
      <div className={styles.footer}>
        <button
          onClick={() => navigate('/architecture')}
          className={styles.newAnalysisBtn}
        >
          Analyze Another Document
        </button>
      </div>
    </div>
  )
}
