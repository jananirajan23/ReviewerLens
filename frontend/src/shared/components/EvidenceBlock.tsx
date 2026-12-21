import type { Evidence } from '../../modules/literature/types'
import styles from './EvidenceBlock.module.css'

const LABELS: Record<string, string> = {
  project_input: 'Project input', survey_text: 'Survey text',
  reference_entry: 'Reference', paper_metadata: 'Metadata',
  paper_abstract: 'Abstract', model_inference: 'Model inference',
}

export function EvidenceBlock({ evidence }: { evidence: Evidence[] }) {
  if (!evidence?.length) return null
  return (
    <div className={styles.block}>
      <p className={styles.heading}>Evidence</p>
      <ul className={styles.list}>
        {evidence.map((e, i) => (
          <li key={i} className={`${styles.item} ${e.is_inference ? styles.inferred : ''}`}>
            <span className={styles.src}>
              {LABELS[e.source] ?? e.source}
              {e.is_inference && <em className={styles.tag}> · inference</em>}
            </span>
            <p className={styles.content}>{e.content}</p>
            {e.location && <p className={styles.loc}>{e.location}</p>}
          </li>
        ))}
      </ul>
    </div>
  )
}
