import { useState, type FormEvent } from 'react'
import type { Feedback } from '../api/types'
import { useAction } from '../lib/hooks'
import { formatDateTime } from '../lib/labels'
import { FormError, TextArea } from './ui'

export function FeedbackThread({ items }: { items: Feedback[] }) {
  return (
    <ul className="thread">
      {[...items].sort((a, b) => a.created_at.localeCompare(b.created_at)).map(f => (
        <li key={f.id}>
          <p className="small muted"><strong>{f.author_name}</strong>, <time dateTime={f.created_at}>{formatDateTime(f.created_at)}</time></p>
          <p className="prewrap">{f.body}</p>
        </li>
      ))}
    </ul>
  )
}

export function FeedbackForm({ label, onSubmit, onCancel }: { label: string; onSubmit: (body: string) => Promise<unknown>; onCancel?: () => void }) {
  const [body, setBody] = useState('')
  const { busy, error, run } = useAction()
  return (
    <form className="stack" onSubmit={async (e: FormEvent) => {
      e.preventDefault()
      if (await run(() => onSubmit(body.trim()))) setBody('')
    }}>
      <TextArea label={label} required value={body} onChange={setBody} />
      <FormError error={error} />
      <div className="row">
        <button className="btn btn-primary btn-small" disabled={busy || !body.trim()}>{busy ? 'Sending…' : 'Add feedback'}</button>
        {onCancel && <button type="button" className="btn btn-small" disabled={busy} onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  )
}
