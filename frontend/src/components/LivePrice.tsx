import { useEffect, useRef, useState, type ReactNode } from 'react'
import { tickAge, type LiveStatus } from '../lib/livePrices'

/** Its children, briefly green when ``value`` rises and red when it falls. */
export function FlashOnChange({
  value,
  className = '',
  children,
}: {
  value: number | null
  className?: string
  children: ReactNode
}) {
  const previous = useRef(value)
  const [flash, setFlash] = useState<'up' | 'down' | null>(null)

  useEffect(() => {
    const before = previous.current
    previous.current = value
    if (value === null || before === null || value === before) return
    setFlash(value > before ? 'up' : 'down')
    const timer = window.setTimeout(() => setFlash(null), 900)
    return () => window.clearTimeout(timer)
  }, [value])

  return (
    <span
      className={`transition-colors duration-700 ${className}`}
      style={flash ? { color: `var(--color-${flash})` } : undefined}
    >
      {children}
    </span>
  )
}

/** "● Canlı · 2 sn önce" while the stream runs; a quiet note while it reconnects. */
export function LiveBadge({ status, at }: { status: LiveStatus; at: number | null }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (status !== 'live') return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [status])

  if (status === 'off') return null
  if (status === 'live') {
    return (
      <span className="flex items-center gap-1.5 text-[11px] font-semibold text-up" role="status">
        <span className="live-dot size-1.5 rounded-full bg-up" aria-hidden />
        Canlı{at ? ` · ${tickAge(at, now)}` : ''}
      </span>
    )
  }
  return (
    <span className="flex items-center gap-1.5 text-[11px] text-ink-3" role="status">
      <span className="size-1.5 rounded-full bg-ink-3" aria-hidden />
      {status === 'connecting' ? 'Canlı fiyata bağlanıyor' : 'Canlı fiyat bekleniyor'}
    </span>
  )
}
