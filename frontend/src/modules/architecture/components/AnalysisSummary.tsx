/**
 * AnalysisSummary — Overview of architecture analysis results.
 * 
 * Shows summary statistics across all detected diagrams.
 */
import type { ArchitectureAnalysisResponse } from '../types'
import { StatusBadge } from '../../../shared/components/StatusBadge'
import styles from './AnalysisSummary.module.css'

interface Props {
  response: ArchitectureAnalysisResponse
}

export function AnalysisSummary({ response }: Props) {
  const { 
    filename, 
    total_pages, 
    diagrams_detected, 
    diagram_analyses,
    processing_summary,
    pipeline_warnings 
  } = response
  
  // Calculate status distribution
  const statusCounts = diagram_analyses.reduce((acc, analysis) => {
    const status = analysis.verification.status
    acc[status] = (acc[status] || 0) + 1
    return acc
  }, {} as Record<string, number>)
  
  const getStatusVariant = (status: string): 'strong' | 'moderate' | 'warn' => {
    if (status === 'consistent') return 'strong'
    if (status === 'potential_inconsistency') return 'warn'
    return 'moderate'
  }
  
  const statusLabels: Record<string, string> = {
    consistent: 'Consistent',
    potential_inconsistency: 'Inconsistent',
    insufficient_evidence: 'Insufficient Evidence'
  }
  
  return (
    <div className={styles.summary}>
      <div className={styles.header}>
        <h2 className={styles.title}>Architecture Analysis Summary</h2>
        <p className={styles.filename}>{filename}</p>
      </div>
      
      <div className={styles.stats}>
        <div className={styles.statCard}>
          <div className={styles.statValue}>{diagrams_detected}</div>
          <div className={styles.statLabel}>Diagrams Analyzed</div>
        </div>
        
        <div className={styles.statCard}>
          <div className={styles.statValue}>{total_pages}</div>
          <div className={styles.statLabel}>Total Pages</div>
        </div>
        
        {processing_summary.average_evidence_quality !== undefined && (
          <div className={styles.statCard}>
            <div className={styles.statValue}>
              {(processing_summary.average_evidence_quality * 100).toFixed(0)}%
            </div>
            <div className={styles.statLabel}>Avg. Evidence Quality</div>
          </div>
        )}
      </div>
      
      {/* Status Distribution */}
      {diagrams_detected > 0 && (
        <div className={styles.statusDistribution}>
          <h3 className={styles.sectionTitle}>Verification Status Distribution</h3>
          <div className={styles.statusGrid}>
            {Object.entries(statusCounts).map(([status, count]) => (
              <div key={status} className={styles.statusItem}>
                <StatusBadge 
                  label={statusLabels[status] || status}
                  variant={getStatusVariant(status)}
                />
                <span className={styles.count}>{count} diagram{count !== 1 ? 's' : ''}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      
      {/* Processing Summary Details */}
      {processing_summary && Object.keys(processing_summary).length > 0 && (
        <div className={styles.processing}>
          <h3 className={styles.sectionTitle}>Processing Details</h3>
          <div className={styles.processingGrid}>
            {processing_summary.total_candidates !== undefined && (
              <div className={styles.processingItem}>
                <span className={styles.processLabel}>Diagram Candidates Detected:</span>
                <span className={styles.processValue}>{processing_summary.total_candidates}</span>
              </div>
            )}
            {processing_summary.architecture_diagrams !== undefined && (
              <div className={styles.processingItem}>
                <span className={styles.processLabel}>Architecture Diagrams:</span>
                <span className={styles.processValue}>{processing_summary.architecture_diagrams}</span>
              </div>
            )}
            {processing_summary.successfully_analyzed !== undefined && (
              <div className={styles.processingItem}>
                <span className={styles.processLabel}>Successfully Analyzed:</span>
                <span className={styles.processValue}>{processing_summary.successfully_analyzed}</span>
              </div>
            )}
            {processing_summary.failed_analyses !== undefined && processing_summary.failed_analyses > 0 && (
              <div className={styles.processingItem}>
                <span className={styles.processLabel}>Failed Analyses:</span>
                <span className={`${styles.processValue} ${styles.warning}`}>
                  {processing_summary.failed_analyses}
                </span>
              </div>
            )}
            {processing_summary.uncertain_candidates !== undefined && processing_summary.uncertain_candidates > 0 && (
              <div className={styles.processingItem}>
                <span className={styles.processLabel}>Uncertain Candidates:</span>
                <span className={styles.processValue}>{processing_summary.uncertain_candidates}</span>
              </div>
            )}
          </div>
        </div>
      )}
      
      {/* Pipeline Warnings */}
      {pipeline_warnings.length > 0 && (
        <div className={styles.warnings}>
          <h3 className={styles.warningTitle}>Pipeline Warnings</h3>
          <ul className={styles.warningList}>
            {pipeline_warnings.map((warning, i) => (
              <li key={i}>{warning}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
