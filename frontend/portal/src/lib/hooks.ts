import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'

export const errorText = (error: unknown): string =>
  error instanceof Error ? error.message : 'Something went wrong. Try again.'

export interface Loaded<T> {
  data: T | null
  error: unknown
  loading: boolean
  reload: () => Promise<void>
  setData: (data: T) => void
}

/** Loads on mount and whenever `key` changes. Stale responses are dropped; data stays visible on reload. */
export function useLoad<T>(load: () => Promise<T>, key = ''): Loaded<T> {
  const [state, setState] = useState<{ key: string; data: T | null; error: unknown; loading: boolean }>(
    { key, data: null, error: null, loading: true })
  const latest = useRef(load)
  latest.current = load
  const ticket = useRef(0)

  const reload = useCallback(async () => {
    const mine = ++ticket.current
    setState(s => ({ key, data: s.key === key ? s.data : null, error: null, loading: true }))
    try {
      const data = await latest.current()
      if (mine === ticket.current) setState({ key, data, error: null, loading: false })
    } catch (error) {
      if (mine === ticket.current) setState(s => ({ ...s, error, loading: false }))
    }
  }, [key])

  useEffect(() => {
    void reload()
    return () => { ticket.current++ }
  }, [reload])

  const setData = useCallback((data: T) => {
    ticket.current++
    setState({ key, data, error: null, loading: false })
  }, [key])

  return { data: state.data, error: state.error, loading: state.loading, reload, setData }
}

/** Runs one mutation at a time and keeps its error for display. Resolves true on success. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const running = useRef(false)

  const run = useCallback(async (task: () => Promise<unknown>, describe: (e: unknown) => string = errorText) => {
    if (running.current) return false
    running.current = true
    setBusy(true)
    setError(null)
    try {
      await task()
      return true
    } catch (e) {
      setError(describe(e))
      return false
    } finally {
      running.current = false
      setBusy(false)
    }
  }, [])

  return { busy, error, setError, run }
}

export function useInterval(task: () => void, ms: number, active: boolean) {
  const latest = useRef(task)
  latest.current = task
  useEffect(() => {
    if (!active) return
    const id = window.setInterval(() => latest.current(), ms)
    return () => window.clearInterval(id)
  }, [ms, active])
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · ReviewerLens`
  }, [title])
}

export const isGone = (error: unknown) => error instanceof ApiError && (error.status === 403 || error.status === 404)
