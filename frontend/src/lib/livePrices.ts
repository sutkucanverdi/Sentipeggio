/**
 * Live coin prices straight from Binance's public market-data stream.
 *
 * The browser opens one WebSocket for every coin on the page. No key is needed and the
 * stream carries market data only. Binance sends each coin's mini ticker about once a
 * second; updates are gathered and handed to React once a second so the page does not
 * re-render for every message. When the stream drops, the page keeps the prices the API
 * returned and the hook reconnects with a growing delay.
 */
import { useEffect, useRef, useState } from 'react'
import { backoffDelay } from './sse'

export const LIVE_STREAM_URL = 'wss://data-stream.binance.vision/stream'
const QUOTE = 'USDT'
const FLUSH_MS = 1000

export interface LiveTick {
  /** Last traded price in USDT. */
  price: number
  /** Change over the last 24 hours as a ratio (0.021 = +2.1%). */
  change24h: number | null
  /** When Binance produced the tick, in epoch milliseconds. */
  at: number
}

export type LiveStatus = 'off' | 'connecting' | 'live' | 'reconnecting'

const SYMBOL = /^[A-Z0-9]{2,15}$/

/** The combined-stream address for these coins, or null when there are none. */
export function streamUrl(symbols: readonly string[]): string | null {
  const streams = [...new Set(symbols.map((s) => s.toUpperCase()).filter((s) => SYMBOL.test(s)))]
    .sort()
    .map((symbol) => `${symbol.toLowerCase()}${QUOTE.toLowerCase()}@miniTicker`)
  return streams.length ? `${LIVE_STREAM_URL}?streams=${streams.join('/')}` : null
}

function positive(value: unknown): number | null {
  const number = typeof value === 'string' || typeof value === 'number' ? Number(value) : NaN
  return Number.isFinite(number) && number > 0 ? number : null
}

/** One combined-stream message as [coin, tick], or null for anything else. */
export function parseMiniTicker(raw: unknown): [string, LiveTick] | null {
  let message: unknown = raw
  if (typeof raw === 'string') {
    try {
      message = JSON.parse(raw)
    } catch {
      return null
    }
  }
  const data = (message as { data?: unknown } | null)?.data as Record<string, unknown> | undefined
  if (!data || data.e !== '24hrMiniTicker' || typeof data.s !== 'string') return null
  if (!data.s.endsWith(QUOTE)) return null
  const symbol = data.s.slice(0, -QUOTE.length)
  const price = positive(data.c)
  if (!SYMBOL.test(symbol) || price === null) return null
  const open = positive(data.o)
  const at = typeof data.E === 'number' && Number.isFinite(data.E) ? data.E : Date.now()
  return [symbol, { price, change24h: open === null ? null : price / open - 1, at }]
}

/** Minimal WebSocket surface, so tests can pass a fake. */
export interface SocketLike {
  onopen: ((event: unknown) => void) | null
  onmessage: ((event: { data: unknown }) => void) | null
  onclose: ((event: unknown) => void) | null
  onerror: ((event: unknown) => void) | null
  close(): void
}

export type SocketFactory = (url: string) => SocketLike

const browserSocket: SocketFactory = (url) => new WebSocket(url) as unknown as SocketLike

/**
 * Live prices for ``symbols``. ``enabled`` false (for example when the server has real
 * prices turned off) keeps the socket closed.
 */
export function useLivePrices(
  symbols: readonly string[],
  enabled = true,
  connect: SocketFactory = browserSocket,
): { ticks: Record<string, LiveTick>; status: LiveStatus } {
  const url = enabled ? streamUrl(symbols) : null
  const [ticks, setTicks] = useState<Record<string, LiveTick>>({})
  const [status, setStatus] = useState<LiveStatus>(url ? 'connecting' : 'off')
  const pending = useRef<Record<string, LiveTick>>({})

  useEffect(() => {
    if (!url) {
      setStatus('off')
      return
    }
    let socket: SocketLike | null = null
    let retry: number | undefined
    let attempt = 0
    let stopped = false

    const open = () => {
      setStatus(attempt === 0 ? 'connecting' : 'reconnecting')
      try {
        socket = connect(url)
      } catch {
        schedule()
        return
      }
      socket.onopen = () => {
        attempt = 0
        setStatus('live')
      }
      socket.onmessage = (event) => {
        const parsed = parseMiniTicker(event.data)
        if (parsed) pending.current[parsed[0]] = parsed[1]
      }
      socket.onerror = () => socket?.close()
      socket.onclose = () => {
        socket = null
        if (!stopped) schedule()
      }
    }
    const schedule = () => {
      setStatus('reconnecting')
      retry = window.setTimeout(open, backoffDelay(attempt))
      attempt += 1
    }
    const flush = window.setInterval(() => {
      const batch = pending.current
      if (Object.keys(batch).length === 0) return
      pending.current = {}
      setTicks((current) => ({ ...current, ...batch }))
    }, FLUSH_MS)

    open()
    return () => {
      stopped = true
      window.clearTimeout(retry)
      window.clearInterval(flush)
      if (socket) {
        socket.onclose = null
        socket.close()
      }
    }
  }, [url, connect])

  return { ticks, status }
}

/** One candle, times in UTC seconds. */
export interface Bar {
  time: number
  open: number
  high: number
  low: number
  close: number
}

/**
 * The chart's last candle after a live price: the same candle stretched to the price,
 * or a new one when ``nowSeconds`` has moved into the next ``size``-second bucket.
 */
export function mergeLive(current: Bar, price: number, nowSeconds: number, size: number): Bar {
  const bucket = nowSeconds - (nowSeconds % size)
  if (bucket > current.time) {
    return {
      time: bucket,
      open: current.close,
      high: Math.max(current.close, price),
      low: Math.min(current.close, price),
      close: price,
    }
  }
  return {
    ...current,
    high: Math.max(current.high, price),
    low: Math.min(current.low, price),
    close: price,
  }
}

/** "az önce", "12 sn önce", "3 dk önce": how old a live tick is. */
export function tickAge(at: number, now: number): string {
  const seconds = Math.max(0, Math.round((now - at) / 1000))
  if (seconds < 2) return 'az önce'
  if (seconds < 60) return `${seconds} sn önce`
  return `${Math.floor(seconds / 60)} dk önce`
}
