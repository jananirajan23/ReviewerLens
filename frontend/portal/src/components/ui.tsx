import { Component, useEffect, useId, useRef, useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { errorText, useAction, type Loaded } from '../lib/hooks'
import type { Tone } from '../lib/labels'

export function Badge({ label, tone }: { label: string; tone: Tone }) {
  return <span className={`badge badge-${tone}`}>{label}</span>
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return <p className="loading" role="status">{label}…</p>
}

export function Notice({ tone = 'info', title, children }: { tone?: 'info' | 'warn' | 'error' | 'success'; title?: string; children?: ReactNode }) {
  return (
    <div className={`notice notice-${tone}`} role={tone === 'error' ? 'alert' : undefined}>
      {title && <strong>{title}</strong>}
      {children && <div>{children}</div>}
    </div>
  )
}

export function FormError({ error }: { error: string | null }) {
  return error ? <Notice tone="error">{error}</Notice> : null
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <Notice tone="error" title="This could not be loaded">
      <p>{errorText(error)}</p>
      {onRetry && <button type="button" className="btn btn-small" onClick={onRetry}>Try again</button>}
    </Notice>
  )
}

/** Renders loaded data; a failed reload keeps the last data on screen under the error. */
export function LoadedView<T>({ source, children }: { source: Loaded<T>; children: (data: T) => ReactNode }) {
  return (
    <>
      {source.error !== null && <ErrorState error={source.error} onRetry={source.reload} />}
      {source.data !== null ? children(source.data) : source.error === null && <Loading />}
    </>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>
}

export function Panel({ title, aside, children, id }: { title: string; aside?: ReactNode; children: ReactNode; id?: string }) {
  const headingId = useId()
  return (
    <section className="panel" aria-labelledby={headingId} id={id}>
      <div className="panel-head">
        <h2 id={headingId}>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

export function Field({ label, hint, optional, ...input }: { label: string; hint?: string; optional?: boolean } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}{optional && <span className="optional"> (optional)</span>}</label>
      <input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...input} />
      {hint && <p className="hint" id={`${id}-hint`}>{hint}</p>}
    </div>
  )
}

export const PASSWORD_RULES = { minLength: 10, maxLength: 128, hint: '10 to 128 characters.' }

export function TextArea({ label, hint, optional, value, onChange, rows = 3, required, maxLength }: {
  label: string; hint?: string; optional?: boolean; value: string; onChange: (value: string) => void
  rows?: number; required?: boolean; maxLength?: number
}) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}{optional && <span className="optional"> (optional)</span>}</label>
      <textarea id={id} rows={rows} value={value} required={required} maxLength={maxLength}
        aria-describedby={hint ? `${id}-hint` : undefined} onChange={e => onChange(e.target.value)} />
      {hint && <p className="hint" id={`${id}-hint`}>{hint}</p>}
    </div>
  )
}

export function Select({ label, value, onChange, children, required, disabled, hint }: {
  label: string; value: string; onChange: (value: string) => void; children: ReactNode
  required?: boolean; disabled?: boolean; hint?: string
}) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} required={required} disabled={disabled}
        aria-describedby={hint ? `${id}-hint` : undefined} onChange={e => onChange(e.target.value)}>
        {children}
      </select>
      {hint && <p className="hint" id={`${id}-hint`}>{hint}</p>}
    </div>
  )
}

/** Scroll container so wide tables never widen the page. */
export function TableWrap({ label, children }: { label: string; children: ReactNode }) {
  return <div className="table-wrap" role="region" aria-label={label} tabIndex={0}>{children}</div>
}

export function Dialog({ title, onClose, busy, children }: { title: string; onClose: () => void; busy?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const opener = useRef(document.activeElement)
  const headingId = useId()
  useEffect(() => {
    const dialog = ref.current
    const returnTo = opener.current
    if (dialog && !dialog.open) {
      if (typeof dialog.showModal === 'function') dialog.showModal()
      else dialog.setAttribute('open', '')
    }
    return () => { if (returnTo instanceof HTMLElement) returnTo.focus() }
  }, [])
  return (
    <dialog ref={ref} className="dialog" aria-labelledby={headingId} onClose={onClose}
      onCancel={e => { if (busy) e.preventDefault() }}>
      <h2 id={headingId}>{title}</h2>
      {children}
    </dialog>
  )
}

/** A button that asks before it acts and shows any failure in the same dialog. */
export function ConfirmButton({ label, title, message, confirmLabel, onConfirm, disabled, className = 'btn', describedBy }: {
  label: string; title: string; message: ReactNode; confirmLabel: string; onConfirm: () => Promise<unknown>
  disabled?: boolean; className?: string; describedBy?: string
}) {
  const [open, setOpen] = useState(false)
  const { busy, error, setError, run } = useAction()
  const close = () => { setOpen(false); setError(null) }
  return (
    <>
      <button type="button" className={className} disabled={disabled} aria-describedby={describedBy} onClick={() => setOpen(true)}>{label}</button>
      {open && (
        <Dialog title={title} onClose={close} busy={busy}>
          <div className="stack">
            <div>{message}</div>
            <FormError error={error} />
            <div className="row">
              <button type="button" className="btn btn-primary" disabled={busy}
                onClick={async () => { if (await run(onConfirm)) close() }}>
                {busy ? 'Working…' : confirmLabel}
              </button>
              <button type="button" className="btn" disabled={busy} onClick={close}>Cancel</button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  )
}

export class ErrorBoundary extends Component<{ children: ReactNode; label: string }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    return this.state.failed
      ? <Notice tone="error" title={`${this.props.label} could not be displayed`}>The rest of the page is unaffected. Reload the page to try again.</Notice>
      : this.props.children
  }
}
