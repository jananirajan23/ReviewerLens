import type { Score } from '../api/types'
import { Panel } from './ui'

export function ScoreCard({ score }: { score: Score }) {
  return (
    <Panel title="Score">
      <div className="score">
        <p className="score-overall">
          <strong>{score.overall ?? '—'}</strong>
          <span className="muted">{score.overall === null ? 'No overall score' : 'out of 100'}</span>
        </p>
        <ul className="plain-list grow">
          {score.parts.map(p => (
            <li key={p.label}>
              <div className="split">
                <span>{p.label} <span className="small muted">({p.weight}%)</span></span>
                <strong>{p.score ?? 'Not assessed'}</strong>
              </div>
              <div className="score-bar" aria-hidden="true"><span style={{ width: `${p.score ?? 0}%` }} /></div>
              <p className="small muted">{p.explanation}</p>
            </li>
          ))}
        </ul>
      </div>
      {score.note && <p className="muted score-note">{score.note}</p>}
    </Panel>
  )
}
