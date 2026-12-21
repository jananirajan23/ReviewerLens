import styles from './ScoreDisplay.module.css'

function cls(s: number) { return s >= 75 ? 'hi' : s >= 50 ? 'mid' : 'lo' }

export function ScoreDisplay({
  label, score, size = 'sm'
}: { label: string; score: number; size?: 'lg' | 'sm' }) {
  const c = cls(score)
  return (
    <div className={`${styles.wrap} ${styles[size]}`}>
      <div className={styles.row}>
        <span className={styles.label}>{label}</span>
        <span className={`${styles.val} ${styles[c]}`}>{score.toFixed(1)}</span>
      </div>
      <div className={styles.track}
           role="progressbar" aria-valuenow={score} aria-valuemin={0} aria-valuemax={100}
           aria-label={`${label}: ${score.toFixed(1)} / 100`}>
        <div className={`${styles.fill} ${styles[c]}`}
             style={{ width: `${Math.min(100, Math.max(0, score))}%` }} />
      </div>
    </div>
  )
}
