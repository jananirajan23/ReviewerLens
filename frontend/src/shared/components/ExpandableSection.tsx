import { useState, type ReactNode } from 'react'
import styles from './ExpandableSection.module.css'

interface Props {
  title: string
  subtitle?: string
  badge?: ReactNode
  defaultOpen?: boolean
  children: ReactNode
  level?: 'section' | 'sub'
}

export function ExpandableSection({
  title, subtitle, badge, defaultOpen = false, children, level = 'section'
}: Props) {
  const [open, setOpen] = useState(defaultOpen)
  const id = `sec-${title.replace(/\W+/g, '-').toLowerCase()}`
  return (
    <div className={`${styles.wrap} ${styles[level]}`}>
      <button
        className={styles.trigger}
        onClick={() => setOpen(v => !v)}
        aria-expanded={open}
        aria-controls={id}
      >
        <span className={styles.left}>
          <span className={styles.titleRow}>
            <span className={styles.chevron} aria-hidden>{open ? '▾' : '▸'}</span>
            <span className={styles.title}>{title}</span>
          </span>
          {subtitle && <span className={styles.subtitle}>{subtitle}</span>}
        </span>
        {badge && <span className={styles.badge}>{badge}</span>}
      </button>
      {open && (
        <div id={id} className={styles.body}>
          {children}
        </div>
      )}
    </div>
  )
}
