import { useEffect, useState } from 'react'
import { LogoMark } from './Logo'

export type SplashPhase = 'showing' | 'leaving' | 'done'

/**
 * Whether the loading screen is up. It stays at least ``minimum`` milliseconds so it
 * does not flicker, leaves once ``ready``, and never outstays ``limit`` should a request
 * hang.
 */
export function useSplash(active: boolean, ready: boolean, minimum: number, limit = 8000): SplashPhase {
  const [phase, setPhase] = useState<SplashPhase>(active ? 'showing' : 'done')
  const [shownAt, setShownAt] = useState(() => Date.now())
  const [overdue, setOverdue] = useState(false)

  // A fresh sign-in brings the loading screen back.
  const [wasActive, setWasActive] = useState(active)
  if (active !== wasActive) {
    setWasActive(active)
    setPhase(active ? 'showing' : 'done')
    setShownAt(Date.now())
    setOverdue(false)
  }

  useEffect(() => {
    if (phase !== 'showing') return
    const timer = window.setTimeout(() => setOverdue(true), limit)
    return () => window.clearTimeout(timer)
  }, [phase, limit])

  useEffect(() => {
    if (phase !== 'showing' || !(ready || overdue)) return
    const wait = Math.max(0, minimum - (Date.now() - shownAt))
    const timer = window.setTimeout(() => setPhase('leaving'), wait)
    return () => window.clearTimeout(timer)
  }, [phase, ready, overdue, minimum, shownAt])

  useEffect(() => {
    if (phase !== 'leaving') return
    const timer = window.setTimeout(() => setPhase('done'), 160)
    return () => window.clearTimeout(timer)
  }, [phase])

  return phase
}

export function Splash({ phase }: { phase: SplashPhase }) {
  if (phase === 'done') return null
  return (
    <div
      role="status"
      aria-label="Yükleniyor"
      className={`fixed inset-0 z-50 flex items-center justify-center bg-base transition-opacity duration-150 ${
        phase === 'leaving' ? 'pointer-events-none opacity-0' : ''
      }`}
    >
      <LogoMark size={44} decorative playing />
    </div>
  )
}
