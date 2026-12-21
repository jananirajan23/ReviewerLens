/**
 * Sidebar — agent navigation registry.
 * Each agent gets one entry in AGENTS array.
 */
import { NavLink } from 'react-router-dom'
import styles from './Sidebar.module.css'

const AGENTS = [
  { path: '/literature', num: '1', label: 'Literature Survey', desc: 'Verify review quality' },
  { path: '/architecture', num: '2', label: 'Architecture Diagrams', desc: 'Verify system design' },
  // { path: '/alignment',    num: '3', label: 'Alignment',    desc: 'Module alignment check' },
]

export function Sidebar() {
  return (
    <aside className={styles.sidebar} aria-label="Agent navigation">
      <p className={styles.label}>Agents</p>
      <nav>
        <ul className={styles.list}>
          {AGENTS.map(a => (
            <li key={a.path}>
              <NavLink
                to={a.path}
                className={({ isActive }) => `${styles.item} ${isActive ? styles.active : ''}`}
              >
                <span className={styles.num}>{a.num}</span>
                <span className={styles.info}>
                  <span className={styles.name}>{a.label}</span>
                  <span className={styles.desc}>{a.desc}</span>
                </span>
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className={styles.future}>
        <p className={styles.label}>Coming soon</p>
        <p className={styles.futureItem}>Agent 3 — Alignment</p>
        <p className={styles.futureItem}>Faculty Dashboard</p>
      </div>
    </aside>
  )
}
