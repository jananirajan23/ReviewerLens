/**
 * ResultPage — displays the full Agent 1 analysis result.
 *
 * Layout (summary-first, details on demand):
 *  1. Overall score + section detection notice
 *  2. Score breakdown
 *  3. Objective alignment (per-objective, expandable)
 *  4. Topic coverage
 *  5. Paper analyses
 *  6. Research gaps (claimed + derived, separate)
 *  7. Citation / reference issues
 *  8. Recommendations
 *  9. Pipeline warnings
 */
import { useNavigate } from 'react-router-dom'
import type { PdfAnalysisResponse } from '../types'
import { ExpandableSection } from '../../../shared/components/ExpandableSection'
import { ScoreDisplay } from '../../../shared/components/ScoreDisplay'
import { StatusBadge, supportVariant, coverageVariant, recencyVariant } from '../../../shared/components/StatusBadge'
import { EvidenceBlock } from '../../../shared/components/EvidenceBlock'
import styles from './ResultPage.module.css'

export function ResultPage({ result }: { result: PdfAnalysisResponse | null }) {
  const navigate = useNavigate()

  if (!result) {
    return (
      <div className={styles.empty}>
        <p>No analysis result available.</p>
        <button className={styles.backBtn} onClick={() => navigate('/literature')}>
          ← Upload a PDF
        </button>
      </div>
    )
  }

  const { analysis, section_identification, pipeline_warnings } = result
  const { scores } = analysis

  return (
    <div className={styles.page}>

      {/* ── Header bar ──────────────────────────────────────────────────── */}
      <div className={styles.topBar}>
        <div className={styles.titleBlock}>
          <h1 className={styles.projectTitle}>{analysis.project_title}</h1>
          <p className={styles.filename}>{result.filename}</p>
        </div>
        <button className={styles.backBtn} onClick={() => navigate('/literature')}>
          ← New Analysis
        </button>
      </div>

      {/* ── Section detection notice ────────────────────────────────────── */}
      {section_identification.status !== 'found' && (
        <div className={styles.notice} role="note">
          <strong>Literature section: {section_identification.status}</strong>
          {section_identification.confidence_note && (
            <span> — {section_identification.confidence_note}</span>
          )}
        </div>
      )}
      {section_identification.status === 'found' && (
        <div className={`${styles.notice} ${styles.noticeOk}`} role="note">
          ✓ Literature survey detected
          {section_identification.heading_found && (
            <span> · heading: <em>{section_identification.heading_found}</em></span>
          )}
          {section_identification.start_page && (
            <span> · pages {section_identification.start_page}
              {section_identification.end_page && `–${section_identification.end_page}`}
            </span>
          )}
        </div>
      )}

      {/* ── Warnings ────────────────────────────────────────────────────── */}
      {pipeline_warnings.length > 0 && (
        <details className={styles.warnings}>
          <summary className={styles.warnSummary}>
            ⚠ {pipeline_warnings.length} pipeline warning{pipeline_warnings.length > 1 ? 's' : ''}
          </summary>
          <ul className={styles.warnList}>
            {pipeline_warnings.map((w, i) => <li key={i}>{w}</li>)}
          </ul>
        </details>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          1. Overall Score
          ════════════════════════════════════════════════════════════════ */}
      <div className={styles.scoreCard}>
        <div className={styles.overallScore}>
          <ScoreDisplay label="Overall Literature Score" score={scores.overall} size="lg" />
        </div>
        <div className={styles.dimensions}>
          <ScoreDisplay label="Relevance"          score={scores.relevance} />
          <ScoreDisplay label="Recency"             score={scores.recency} />
          <ScoreDisplay label="Topic Coverage"      score={scores.topic_coverage} />
          <ScoreDisplay label="Objective Alignment" score={scores.objective_alignment} />
          <ScoreDisplay label="Research Gap"        score={scores.research_gap} />
        </div>
      </div>

      {/* ══════════════════════════════════════════════════════════════════
          2. Objective Alignment
          ════════════════════════════════════════════════════════════════ */}
      <ExpandableSection title="Objective Alignment" defaultOpen>
        <p className={styles.sectionNote}>
          Each objective is analysed independently against the literature.
        </p>
        {analysis.objective_alignment.alignments.map(a => (
          <ExpandableSection
            key={a.objective_index}
            level="sub"
            title={`Objective ${a.objective_index}`}
            subtitle={a.objective_text}
            badge={<StatusBadge label={a.support_level} variant={supportVariant(a.support_level)} />}
          >
            <p className={styles.reasoning}>{a.reasoning}</p>
            {a.supporting_references.length > 0 && (
              <p className={styles.refs}>
                Supporting references: [{a.supporting_references.join(', ')}]
              </p>
            )}
            <EvidenceBlock evidence={a.evidence} />
          </ExpandableSection>
        ))}
      </ExpandableSection>

      {/* ══════════════════════════════════════════════════════════════════
          3. Topic Coverage
          ════════════════════════════════════════════════════════════════ */}
      <ExpandableSection title="Topic Coverage" defaultOpen>
        <div className={styles.topicGrid}>
          {analysis.topic_analysis.coverage.map((t, i) => (
            <ExpandableSection
              key={i}
              level="sub"
              title={t.topic}
              badge={<StatusBadge label={t.coverage_level} variant={coverageVariant(t.coverage_level)} />}
            >
              <p className={styles.reasoning}>{t.reasoning}</p>
              {t.supporting_references.length > 0 && (
                <p className={styles.refs}>
                  Supporting references: [{t.supporting_references.join(', ')}]
                </p>
              )}
              <EvidenceBlock evidence={t.evidence} />
            </ExpandableSection>
          ))}
        </div>
        {analysis.topic_analysis.missing_topics.length > 0 && (
          <div className={styles.missingTopics}>
            <span className={styles.missingLabel}>Missing topics:</span>
            {analysis.topic_analysis.missing_topics.map(t => (
              <StatusBadge key={t} label={t} variant="missing" />
            ))}
          </div>
        )}
      </ExpandableSection>

      {/* ══════════════════════════════════════════════════════════════════
          4. Paper Analyses
          ════════════════════════════════════════════════════════════════ */}
      <ExpandableSection title={`Paper Analyses (${analysis.paper_analyses.length})`}>
        {analysis.paper_analyses.map(pa => (
          <ExpandableSection
            key={pa.reference_index}
            level="sub"
            title={`[${pa.reference_index}] ${pa.metadata?.title ?? 'Unknown title'}`}
            subtitle={[
              pa.metadata?.authors?.slice(0,2).join(', '),
              pa.metadata?.year?.toString(),
              pa.metadata?.venue,
            ].filter(Boolean).join(' · ')}
            badge={pa.relevance
              ? <StatusBadge label={pa.relevance.support_level} variant={supportVariant(pa.relevance.support_level)} />
              : undefined}
          >
            {/* Metadata */}
            {pa.metadata && (
              <div className={styles.metaGrid}>
                {pa.metadata.doi && (
                  <span>DOI: <a href={`https://doi.org/${pa.metadata.doi}`} target="_blank" rel="noopener noreferrer">{pa.metadata.doi}</a></span>
                )}
                {pa.metadata.retrieval_success === false && (
                  <span className={styles.noMeta}>Metadata unavailable — {pa.metadata.retrieval_note}</span>
                )}
              </div>
            )}

            {/* Recency */}
            {pa.recency && (
              <div className={styles.recencyRow}>
                <span className={styles.fieldLabel}>Recency:</span>
                <StatusBadge label={pa.recency.category} variant={recencyVariant(pa.recency.category)} />
                <span className={styles.recencyReason}>{pa.recency.reasoning}</span>
              </div>
            )}

            {/* Relevance */}
            {pa.relevance && (
              <>
                <p className={styles.reasoning}>{pa.relevance.reasoning}</p>
                <EvidenceBlock evidence={pa.relevance.evidence} />
              </>
            )}

            {/* Contribution */}
            {pa.contribution?.contribution && (
              <div className={styles.contribution}>
                <span className={styles.fieldLabel}>Contribution:</span>
                <p>{pa.contribution.contribution}</p>
                {pa.contribution.is_inferred && (
                  <span className={styles.inferenceNote}>(inferred by model)</span>
                )}
              </div>
            )}
            {pa.contribution?.limitation && (
              <div className={styles.contribution}>
                <span className={styles.fieldLabel}>Limitation:</span>
                <p>{pa.contribution.limitation}</p>
              </div>
            )}

            {pa.reference_raw_text && (
              <p className={styles.rawRef}>Reference: {pa.reference_raw_text}</p>
            )}
          </ExpandableSection>
        ))}
      </ExpandableSection>

      {/* ══════════════════════════════════════════════════════════════════
          5. Research Gaps
          ════════════════════════════════════════════════════════════════ */}
      <ExpandableSection title="Research Gap Analysis">

        {/* Student-claimed gap */}
        {analysis.research_gap.claimed_gap_assessment ? (
          <ExpandableSection
            level="sub"
            title="Student-Claimed Research Gap"
            badge={
              <StatusBadge
                label={analysis.research_gap.claimed_gap_assessment.support_level}
                variant={supportVariant(analysis.research_gap.claimed_gap_assessment.support_level)}
              />
            }
          >
            <p className={styles.claimedText}>
              &ldquo;{analysis.research_gap.claimed_gap_assessment.claimed_gap_text}&rdquo;
            </p>
            <p className={styles.reasoning}>{analysis.research_gap.claimed_gap_assessment.reasoning}</p>
            <EvidenceBlock evidence={analysis.research_gap.claimed_gap_assessment.evidence} />
          </ExpandableSection>
        ) : (
          <p className={styles.noItem}>No student-claimed research gap was provided.</p>
        )}

        {/* ReviewerLens-derived gaps */}
        {analysis.research_gap.derived_gaps.length > 0 ? (
          analysis.research_gap.derived_gaps.map((g, i) => (
            <ExpandableSection
              key={i}
              level="sub"
              title={`Derived Gap ${i + 1}`}
              subtitle={g.description}
            >
              <p className={styles.reasoning}>{g.reasoning}</p>
              {g.related_objectives.length > 0 && (
                <p className={styles.refs}>Related objectives: {g.related_objectives.join(', ')}</p>
              )}
              {g.related_topics.length > 0 && (
                <div className={styles.topicRow}>
                  {g.related_topics.map(t => <StatusBadge key={t} label={t} variant="muted" />)}
                </div>
              )}
              <EvidenceBlock evidence={g.evidence} />
            </ExpandableSection>
          ))
        ) : (
          <p className={styles.noItem}>No ReviewerLens-derived gaps identified.</p>
        )}
      </ExpandableSection>

      {/* ══════════════════════════════════════════════════════════════════
          6. Citation / Reference Issues
          ════════════════════════════════════════════════════════════════ */}
      <ExpandableSection
        title="Citation & Reference Issues"
        subtitle={`${analysis.reference_mapping.total_unmatched_citations} unmatched · ${analysis.reference_mapping.total_uncited} uncited`}
      >
        <div className={styles.citationStats}>
          <div className={styles.stat}>
            <span className={styles.statNum}>{analysis.citation_extraction.total_found}</span>
            <span className={styles.statLabel}>Citations found</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statNum}>{analysis.reference_mapping.total_references}</span>
            <span className={styles.statLabel}>References</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statNum}>{analysis.reference_mapping.total_cited}</span>
            <span className={styles.statLabel}>Cited</span>
          </div>
          <div className={`${styles.stat} ${analysis.reference_mapping.total_uncited > 0 ? styles.statWarn : ''}`}>
            <span className={styles.statNum}>{analysis.reference_mapping.total_uncited}</span>
            <span className={styles.statLabel}>Uncited</span>
          </div>
          <div className={`${styles.stat} ${analysis.reference_mapping.total_unmatched_citations > 0 ? styles.statWarn : ''}`}>
            <span className={styles.statNum}>{analysis.reference_mapping.total_unmatched_citations}</span>
            <span className={styles.statLabel}>Unmatched</span>
          </div>
        </div>

        {analysis.reference_mapping.uncited_references.length > 0 && (
          <div className={styles.issueList}>
            <p className={styles.issueHeading}>Uncited references:</p>
            {analysis.reference_mapping.uncited_references.map((r, i) => (
              <p key={i} className={styles.issueItem}>[{r.index}] {r.raw_text}</p>
            ))}
          </div>
        )}

        {analysis.reference_mapping.unmatched_citations.length > 0 && (
          <div className={styles.issueList}>
            <p className={styles.issueHeading}>Unmatched citations:</p>
            {analysis.reference_mapping.unmatched_citations.map((c, i) => (
              <p key={i} className={styles.issueItem}>
                {c.raw_citation}
                {c.surrounding_context && (
                  <span className={styles.context}> — {c.surrounding_context}</span>
                )}
              </p>
            ))}
          </div>
        )}
      </ExpandableSection>

      {/* ══════════════════════════════════════════════════════════════════
          7. Recommendations
          ════════════════════════════════════════════════════════════════ */}
      <ExpandableSection
        title={`Recommendations (${analysis.recommendations.length})`}
        defaultOpen={analysis.recommendations.length > 0}
      >
        {analysis.recommendations.length === 0 ? (
          <p className={styles.noItem}>No recommendations generated.</p>
        ) : (
          analysis.recommendations.map((rec, i) => (
            <div key={i} className={styles.recCard}>
              <div className={styles.recHeader}>
                <StatusBadge
                  label={rec.priority}
                  variant={rec.priority === 'high' ? 'weak' : rec.priority === 'medium' ? 'moderate' : 'muted'}
                />
                <span className={styles.recTitle}>{rec.issue_summary}</span>
              </div>
              <p className={styles.recWhy}><strong>Why it matters:</strong> {rec.why_it_matters}</p>
              <p className={styles.recAction}><strong>Suggested action:</strong> {rec.suggested_action}</p>
              {rec.related_topics.length > 0 && (
                <div className={styles.topicRow}>
                  {rec.related_topics.map(t => <StatusBadge key={t} label={t} variant="muted" />)}
                </div>
              )}
            </div>
          ))
        )}
      </ExpandableSection>

    </div>
  )
}
