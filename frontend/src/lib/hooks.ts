import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type PositionMark } from './api'
import { explain } from './format'

export interface Resource<T> {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => Promise<void>
  setData: (value: T) => void
}

export function useResource<T>(load: () => Promise<T>, deps: readonly unknown[] = []): Resource<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const latest = useRef(0)

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const stableLoad = useCallback(load, deps)

  const reload = useCallback(async () => {
    const ticket = ++latest.current
    try {
      const result = await stableLoad()
      if (ticket === latest.current) {
        setData(result)
        setError(null)
      }
    } catch (cause) {
      if (ticket === latest.current) {
        setError(cause instanceof Error ? cause.message : 'Beklenmeyen hata')
      }
    } finally {
      if (ticket === latest.current) setLoading(false)
    }
  }, [stableLoad])

  useEffect(() => {
    setLoading(true)
    void reload()
  }, [reload])

  return { data, error, loading, reload, setData }
}

/** Wraps an action with a busy flag and an error message for forms and buttons. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = useCallback(async <T,>(action: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true)
    setError(null)
    try {
      return await action()
    } catch (cause) {
      const failure = cause as Error & { code?: string }
      // A code the panel has words for wins; otherwise the server's own message is shown.
      const known = failure.code && explain(failure.code) !== failure.code
      setError((known ? failure.code : failure.message) || 'Beklenmeyen hata')
      return undefined
    } finally {
      setBusy(false)
    }
  }, [])

  return { busy, error, run, setError }
}

/** Live price and unrealized result per open position id, refreshed every few seconds. */
export function useLiveMarks(enabled: boolean, intervalMs = 5000): Record<string, PositionMark> {
  const [marks, setMarks] = useState<Record<string, PositionMark>>({})
  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    const load = () =>
      api
        .liveMarks()
        .then((rows) => {
          if (!cancelled) setMarks(Object.fromEntries(rows.map((row) => [row.id, row])))
        })
        .catch(() => undefined)
    void load()
    const timer = window.setInterval(load, intervalMs)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [enabled, intervalMs])
  return marks
}

/** The current time, refreshed every `intervalMs`, for countdowns and "5 dk önce" labels. */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(timer)
  }, [intervalMs])
  return now
}
