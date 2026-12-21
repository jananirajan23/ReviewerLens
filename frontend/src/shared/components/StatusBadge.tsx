import styles from './StatusBadge.module.css'

type V = 'strong'|'moderate'|'weak'|'none'|'missing'|'info'|'warn'|'muted'

export function supportVariant(l: string): V {
  if (l==='strong') return 'strong'
  if (l==='moderate') return 'moderate'
  if (l==='weak') return 'weak'
  if (l==='none') return 'none'
  return 'muted'
}
export function coverageVariant(l: string): V {
  if (l==='strong') return 'strong'
  if (l==='moderate') return 'moderate'
  if (l==='weak') return 'weak'
  if (l==='missing') return 'missing'
  return 'muted'
}
export function recencyVariant(l: string): V {
  if (l==='recent') return 'strong'
  if (l==='foundational'||l==='older_relevant') return 'moderate'
  if (l==='potentially_outdated') return 'weak'
  return 'muted'
}

export function StatusBadge({ label, variant }: { label: string; variant: V }) {
  return <span className={`${styles.b} ${styles[variant]}`}>{label}</span>
}
