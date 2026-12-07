import { useEffect, useState } from 'react'
import { Emblem } from './Emblem'
import { Landscape } from './Landscape'

const STEPS = [
  'Piyasaya bağlanılıyor',
  'Fiyatlar alınıyor',
  'Haberler okunuyor',
  'Bot durumu kontrol ediliyor',
]
const STEP_MS = 620

export type SplashPhase = 'showing' | 'leaving' | 'done'

/**
 * Whether the loading screen is up. It stays at least ``minimum`` milliseconds so the
 * animation is seen, leaves once ``ready``, and never outstays ``limit`` should a
 * request hang.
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
    const timer = window.setTimeout(() => setPhase('done'), 750)
    return () => window.clearTimeout(timer)
  }, [phase])

  return phase
}

export function Splash({ phase }: { phase: SplashPhase }) {
  const [step, setStep] = useState(0)
  const leaving = phase === 'leaving'

  useEffect(() => {
    const timer = window.setInterval(() => setStep((current) => Math.min(current + 1, STEPS.length - 1)), STEP_MS)
    return () => window.clearInterval(timer)
  }, [])

  if (phase === 'done') return null
  const message = leaving ? 'Hazır' : STEPS[step]

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label={message}
      className={`splash fixed inset-0 z-50 flex flex-col items-center justify-center ${leaving ? 'splash-leave' : ''}`}
    >
      <Landscape />
      <div className="absolute inset-0 bg-base/35" />

      <div className="relative flex flex-col items-center">
        <Emblem />
        <span className="mt-9 flex items-baseline gap-1.5">
          <span className="display text-[34px] leading-none text-ivory">ChainPulse</span>
          <span className="text-[10px] font-semibold tracking-[0.24em] text-info">AI</span>
        </span>
        <span key={message} className="splash-message mt-4 h-5 text-[13px] tracking-[0.02em] text-ink/75">
          {message}
        </span>
        <span className="mt-6 h-px w-44 overflow-hidden rounded-full bg-white/10">
          <span className={`splash-progress block h-full bg-gradient-to-r from-transparent via-info to-ivory ${leaving ? 'splash-progress-done' : ''}`} />
        </span>
      </div>
    </div>
  )
}
