import { useId } from 'react'
import { PALETTE } from '../lib/theme'

// Static brand mark: a treble-clef S, one ascending arpeggio wave and three candlesticks.
// Kept free of hairlines, scatter dots and motion so it stays legible down to 16 px.

export function LogoMark({
  size = 28,
  className = '',
  decorative = false,
}: {
  size?: number
  className?: string
  decorative?: boolean
}) {
  const id = useId()
  const strokeId = `${id}-stroke`
  const candleId = `${id}-candle`

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : 'Sentipeggio'}
      aria-hidden={decorative || undefined}
      className={className ? `shrink-0 ${className}` : 'shrink-0'}
    >
      <defs>
        <linearGradient id={strokeId} x1="6" y1="54" x2="58" y2="12" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={PALETTE.ink2} />
          <stop offset="48%" stopColor={PALETTE.ivory} />
          <stop offset="100%" stopColor={PALETTE.accent} />
        </linearGradient>
        <linearGradient id={candleId} x1="16" y1="50" x2="56" y2="8" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={PALETTE.ivory} />
          <stop offset="100%" stopColor={PALETTE.accent} />
        </linearGradient>
      </defs>

      <path
        d="M31 16 C30 10.5 25.5 8 19.5 8 C12 8 7.5 13 7.5 19.5 C7.5 28 31.5 34 31.5 44.5 C31.5 51.5 26 56 19 56 C12.5 56 8 52 8 46.5"
        stroke={`url(#${strokeId})`}
        strokeWidth={4.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M29 31 C33 36 35 39 40 39 C46 39 51 31 58 24"
        stroke={`url(#${strokeId})`}
        strokeWidth={3.4}
        strokeLinecap="round"
      />

      <path
        d="M19.5 13 V16.5 M19.5 36.5 V49.5"
        stroke={`url(#${candleId})`}
        strokeWidth={2.4}
        strokeLinecap="round"
      />
      <rect x={16.75} y={16.5} width={5.5} height={10.5} rx={1.4} fill={`url(#${candleId})`} />

      <path
        d="M41 15 V33.5"
        stroke={`url(#${candleId})`}
        strokeWidth={2.4}
        strokeLinecap="round"
      />
      <rect x={38.25} y={19} width={5.5} height={11} rx={1.4} fill={`url(#${candleId})`} />

      <path
        d="M53 7 V24"
        stroke={`url(#${candleId})`}
        strokeWidth={2.4}
        strokeLinecap="round"
      />
      <rect x={50.25} y={10} width={5.5} height={11} rx={1.4} fill={`url(#${candleId})`} />
    </svg>
  )
}

export function Logo({
  size = 24,
  className = '',
}: {
  size?: number
  className?: string
}) {
  const markSize = Math.round(size * 1.15)
  const gap = Math.max(6, Math.round(size * 0.3))

  return (
    <span
      role="img"
      aria-label="Sentipeggio"
      style={{ gap }}
      className={className ? `inline-flex items-center ${className}` : 'inline-flex items-center'}
    >
      <LogoMark size={markSize} decorative />
      <span
        aria-hidden
        style={{ fontSize: size }}
        className="display bg-gradient-to-r from-ink-2 via-ivory to-info bg-clip-text py-[0.06em] leading-none text-transparent"
      >
        Sentipeggio
      </span>
    </span>
  )
}
