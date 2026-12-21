/**
 * DiagramCard — Display single architecture diagram with its analysis.
 * 
 * Shows:
 * - Diagram image
 * - Detection metadata (page, caption, confidence)
 * - Extracted evidence (components, connections)
 * - Verification result
 */
import type { DiagramAnalysis } from '../types'
import { ExpandableSection } from '../../../shared/components/ExpandableSection'
import { StatusBadge } from '../../../shared/components/StatusBadge'
import styles from './DiagramCard.module.css'

interface Props {
  analysis: DiagramAnalysis
  diagramNumber: number
}

export function DiagramCard({ analysis, diagramNumber }: Props) {
  const { diagram_candidate, image_base64, evidence, verification, analysis_warnings } = analysis
  
  // Determine status badge variant
  const getStatusVariant = (status: string): 'strong' | 'moderate' | 'weak' | 'warn' => {
    if (status === 'consistent') return 'strong'
    if (status === 'inconsistent') return 'warn'
    if (status === 'llm_error') return 'weak'
    return 'moderate'  // insufficient_evidence
  }
  
  return (
    <div className={styles.card}>
      {/* Header */}
      <div className={styles.header}>
        <h3 className={styles.title}>
          Diagram {diagramNumber} <span className={styles.page}>(Page {diagram_candidate.page})</span>
        </h3>
        <StatusBadge 
          label={verification.status_label} 
          variant={getStatusVariant(verification.status)}
        />
      </div>
      
      {/* LLM Error Alert (if present) */}
      {verification.llm_error && (
        <div className={styles.llmErrorAlert}>
          <h4 className={styles.llmErrorTitle}>⚠️ Technical Error</h4>
          <p className={styles.llmErrorMessage}>
            Verification could not be completed due to an LLM/API error. This is not an architecture finding.
          </p>
          <details className={styles.errorDetails}>
            <summary>Error Details</summary>
            <pre className={styles.errorText}>{verification.llm_error}</pre>
          </details>
        </div>
      )}
      
      {/* Diagram Image */}
      {image_base64 && (
        <div className={styles.imageContainer}>
          <img 
            src={`data:image/png;base64,${image_base64}`}
            alt={`Architecture diagram from page ${diagram_candidate.page}`}
            className={styles.diagramImage}
          />
          {diagram_candidate.caption && (
            <p className={styles.caption}>{diagram_candidate.caption}</p>
          )}
        </div>
      )}
      
      {/* Detection Info */}
      <ExpandableSection
        title="Detection Information"
        subtitle={`Detected with ${(diagram_candidate.confidence * 100).toFixed(0)}% confidence`}
        level="sub"
      >
        <div className={styles.detectionInfo}>
          <div className={styles.infoRow}>
            <span className={styles.label}>Diagram ID:</span>
            <span>{diagram_candidate.diagram_id}</span>
          </div>
          <div className={styles.infoRow}>
            <span className={styles.label}>Page:</span>
            <span>{diagram_candidate.page}</span>
          </div>
          <div className={styles.infoRow}>
            <span className={styles.label}>Detection Confidence:</span>
            <span>{(diagram_candidate.confidence * 100).toFixed(1)}%</span>
          </div>
          {diagram_candidate.detection_notes.length > 0 && (
            <div className={styles.notes}>
              <span className={styles.label}>Detection Notes:</span>
              <ul>
                {diagram_candidate.detection_notes.map((note, i) => (
                  <li key={i}>{note}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </ExpandableSection>
      
      {/* Verification Result */}
      <ExpandableSection
        title="Verification Result"
        subtitle={verification.llm_error ? 'Technical error occurred' : `${(verification.confidence * 100).toFixed(0)}% confidence — ${verification.matched_components.length} components matched`}
        defaultOpen={true}
        level="sub"
      >
        <div className={styles.verification}>
          {/* Status Label & Reasoning */}
          <div className={styles.statusSection}>
            <h4 className={styles.statusHeading}>
              {verification.status_label}
            </h4>
            <p className={styles.statusReasoning}>
              {verification.status_reasoning}
            </p>
          </div>
          
          {/* Matched Components */}
          {verification.matched_components.length > 0 && (
            <div className={styles.section}>
              <h4>Matched Components ({verification.matched_components.length})</h4>
              <ul className={styles.componentList}>
                {verification.matched_components.map((match, i) => (
                  <li key={i} className={styles.matchItem}>
                    <div className={styles.matchHeader}>
                      <strong>{match.paper_name}</strong>
                      {match.diagram_component && (
                        <span className={styles.arrow}>→ {match.diagram_component}</span>
                      )}
                      <span className={styles.confidence}>
                        {(match.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className={styles.matchReasoning}>{match.reasoning}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Potentially Missing Components */}
          {verification.potentially_missing.length > 0 && (
            <div className={styles.section}>
              <h4 className={styles.warningHeader}>
                Potentially Missing Components ({verification.potentially_missing.length})
              </h4>
              <p className={styles.note}>
                These components are mentioned in the paper but were not detected in the diagram.
                This may be due to OCR/CV limitations rather than actual absence.
              </p>
              <ul className={styles.componentList}>
                {verification.potentially_missing.map((item, i) => (
                  <li key={i}>
                    <strong>{item.component}</strong>
                    <p className={styles.reasoning}>{item.reasoning}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Potentially Extra Components */}
          {verification.potentially_extra.length > 0 && (
            <div className={styles.section}>
              <h4 className={styles.infoHeader}>
                Potentially Extra Components ({verification.potentially_extra.length})
              </h4>
              <ul className={styles.componentList}>
                {verification.potentially_extra.map((item, i) => (
                  <li key={i}>
                    <strong>{item.component}</strong> ({item.text})
                    <p className={styles.reasoning}>{item.reasoning}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Relationship Findings */}
          {verification.relationship_findings.length > 0 && (
            <div className={styles.section}>
              <h4>Relationship Findings</h4>
              <ul className={styles.findingsList}>
                {verification.relationship_findings.map((finding, i) => (
                  <li key={i}>
                    <p><strong>{finding.finding}</strong></p>
                    <p className={styles.evidence}>{finding.evidence}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Uncertain Findings */}
          {verification.uncertain_findings.length > 0 && (
            <div className={styles.section}>
              <h4>Uncertain Findings</h4>
              <ul className={styles.uncertainList}>
                {verification.uncertain_findings.map((finding, i) => (
                  <li key={i}>{finding}</li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Evidence Assessment */}
          <div className={styles.assessment}>
            <h4>Evidence Quality Assessment</h4>
            <p className={styles.reasoning}>{verification.evidence_assessment}</p>
          </div>
        </div>
      </ExpandableSection>
      
      {/* Extracted Evidence (technical details) */}
      <ExpandableSection
        title="Extracted Evidence"
        subtitle={`${evidence.components.length} components, ${evidence.connections.length} connections — Quality: ${(evidence.evidence_quality.overall * 100).toFixed(0)}%`}
        level="sub"
      >
        <div className={styles.evidence}>
          {/* Evidence Quality */}
          <div className={styles.qualityMetrics}>
            <h4>Evidence Quality Metrics</h4>
            <div className={styles.metrics}>
              <div className={styles.metric}>
                <span className={styles.metricLabel}>OCR Quality:</span>
                <span className={styles.metricValue}>{(evidence.evidence_quality.ocr * 100).toFixed(0)}%</span>
              </div>
              <div className={styles.metric}>
                <span className={styles.metricLabel}>Component Detection:</span>
                <span className={styles.metricValue}>{(evidence.evidence_quality.components * 100).toFixed(0)}%</span>
              </div>
              <div className={styles.metric}>
                <span className={styles.metricLabel}>Connectivity:</span>
                <span className={styles.metricValue}>{(evidence.evidence_quality.connectivity * 100).toFixed(0)}%</span>
              </div>
              <div className={styles.metric}>
                <span className={styles.metricLabel}>Overall:</span>
                <span className={styles.metricValue}>{(evidence.evidence_quality.overall * 100).toFixed(0)}%</span>
              </div>
            </div>
          </div>
          
          {/* Components */}
          {evidence.components.length > 0 && (
            <div className={styles.section}>
              <h4>Detected Components ({evidence.components.length})</h4>
              <ul className={styles.evidenceList}>
                {evidence.components.map((comp) => (
                  <li key={comp.id}>
                    <strong>{comp.id}:</strong> {comp.raw_text || '<unlabeled>'}
                    {comp.raw_text && comp.normalized_text !== comp.raw_text && (
                      <span className={styles.normalized}> → {comp.normalized_text}</span>
                    )}
                    <span className={styles.confidence}>
                      ({(comp.ocr_confidence * 100).toFixed(0)}% OCR confidence)
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Connections */}
          {evidence.connections.length > 0 && (
            <div className={styles.section}>
              <h4>Detected Connections ({evidence.connections.length})</h4>
              <ul className={styles.evidenceList}>
                {evidence.connections.map((conn, i) => (
                  <li key={i}>
                    {conn.source} → {conn.target} ({conn.direction}, {conn.evidence_type})
                    <span className={styles.confidence}>
                      ({(conn.confidence * 100).toFixed(0)}% confidence)
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          
          {/* Warnings */}
          {evidence.extraction_warnings.length > 0 && (
            <div className={styles.section}>
              <h4 className={styles.warningHeader}>Extraction Warnings</h4>
              <ul className={styles.warningsList}>
                {evidence.extraction_warnings.map((warning, i) => (
                  <li key={i}>{warning}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </ExpandableSection>
      
      {/* Analysis Warnings */}
      {analysis_warnings.length > 0 && (
        <div className={styles.warnings}>
          <h4>Analysis Warnings</h4>
          <ul>
            {analysis_warnings.map((warning, i) => (
              <li key={i}>{warning}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
