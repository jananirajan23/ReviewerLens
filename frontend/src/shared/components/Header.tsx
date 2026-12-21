import styles from './Header.module.css'

export function Header() {
  return (
    <header className={styles.header} role="banner">
      <div className={styles.brand}>
        <span className={styles.logo} aria-hidden="true">◈</span>
        <span className={styles.name}>ReviewerLens</span>
        <span className={styles.divider} aria-hidden="true">|</span>
        <span className={styles.sub}>Project Pre-Review System</span>
      </div>
      <span className={styles.badge}>Beta · Agent 1</span>
    </header>
  )
}
