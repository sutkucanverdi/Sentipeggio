// A small server-sent-events reader built on fetch, so the bearer token stays in a header
// (EventSource cannot send one). It reconnects with backoff and stops when aborted.

import { getToken, SESSION_EXPIRED, setToken } from './api'

export interface SseEvent {
  event: string
  data: string
}

/**
 * Splits buffered stream text into complete events and the unfinished tail.
 * Comment lines (": ping") and frames without data are skipped; several data lines join
 * with a newline, as the SSE spec says. Accepts \n, \r\n and \r line endings.
 */
export function parseSse(buffer: string): { events: SseEvent[]; rest: string } {
  const text = buffer.replace(/\r\n?/g, '\n')
  const frames = text.split('\n\n')
  const rest = frames.pop() ?? ''
  const events: SseEvent[] = []
  for (const frame of frames) {
    let event = 'message'
    const data: string[] = []
    for (const line of frame.split('\n')) {
      if (!line || line.startsWith(':')) continue
      const colon = line.indexOf(':')
      const field = colon === -1 ? line : line.slice(0, colon)
      let value = colon === -1 ? '' : line.slice(colon + 1)
      if (value.startsWith(' ')) value = value.slice(1)
      if (field === 'event') event = value || 'message'
      else if (field === 'data') data.push(value)
    }
    if (data.length) events.push({ event, data: data.join('\n') })
  }
  return { events, rest }
}

/** Wait before reconnect attempt `attempt` (0-based): 1 s, 2 s, 4 s … capped at 30 s. */
export function backoffDelay(attempt: number, baseMs = 1000, maxMs = 30000): number {
  const safe = Math.max(0, Math.floor(attempt))
  return Math.min(maxMs, baseMs * 2 ** Math.min(safe, 16))
}

export type StreamStatus = 'connecting' | 'live' | 'reconnecting' | 'stopped'

function sleep(ms: number, abort: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (abort.aborted) return resolve()
    const timer = setTimeout(done, ms)
    function done() {
      clearTimeout(timer)
      abort.removeEventListener('abort', done)
      resolve()
    }
    abort.addEventListener('abort', done)
  })
}

/**
 * Keeps an authenticated event stream open until `abort` fires.
 * The server sends a ping comment every 15 s; a stream silent for `idleMs` is reopened.
 */
export async function openEventStream({
  path,
  onEvent,
  onStatus,
  abort,
  idleMs = 45000,
}: {
  path: string
  onEvent: (event: SseEvent) => void
  onStatus?: (status: StreamStatus) => void
  abort: AbortSignal
  idleMs?: number
}): Promise<void> {
  let attempt = 0
  while (!abort.aborted) {
    onStatus?.(attempt === 0 ? 'connecting' : 'reconnecting')
    const connection = new AbortController()
    const stop = () => connection.abort()
    abort.addEventListener('abort', stop)
    let idle: ReturnType<typeof setTimeout> | undefined
    const watch = () => {
      clearTimeout(idle)
      idle = setTimeout(stop, idleMs)
    }
    try {
      const token = getToken()
      const response = await fetch(`/api/v1${path}`, {
        headers: { Authorization: `Bearer ${token ?? ''}`, Accept: 'text/event-stream' },
        signal: connection.signal,
      })
      if (response.status === 401) {
        if (token) {
          setToken(null)
          window.dispatchEvent(new Event(SESSION_EXPIRED))
        }
        onStatus?.('stopped')
        return
      }
      if (!response.ok || !response.body) throw new Error(`stream ${response.status}`)
      onStatus?.('live')
      attempt = 0
      watch()
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        watch()
        const parsed = parseSse(buffer + value)
        buffer = parsed.rest
        for (const event of parsed.events) onEvent(event)
      }
    } catch {
      // Network drop, idle timeout or abort: handled by the loop below.
    } finally {
      clearTimeout(idle)
      abort.removeEventListener('abort', stop)
    }
    if (abort.aborted) break
    onStatus?.('reconnecting')
    await sleep(backoffDelay(attempt), abort)
    attempt += 1
  }
  // An aborted stream belongs to an unmounted view; its status must not overwrite the
  // status of the stream that replaced it.
  if (!abort.aborted) onStatus?.('stopped')
}
