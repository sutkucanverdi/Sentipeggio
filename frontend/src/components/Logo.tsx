import { PALETTE } from '../lib/theme'

/**
 * The mark: an S written as five notes on a piano roll, the way an arpeggio is played one
 * note after another. The first note carries the accent. Solid shapes only, so it holds
 * at 16 px. public/favicon.svg, logo-mark.svg and logo.svg draw the same notes.
 */
const NOTES = [
  { x: 22, y: 6, width: 34 },
  { x: 8, y: 17, width: 17 },
  { x: 18, y: 28, width: 28 },
  { x: 39, y: 39, width: 17 },
  { x: 8, y: 50, width: 34 },
] as const

export function LogoMark({
  size = 28,
  className = '',
  decorative = false,
  playing = false,
}: {
  size?: number
  className?: string
  decorative?: boolean
  /** Lights the notes in turn, as the loading sign. */
  playing?: boolean
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      role={decorative ? undefined : 'img'}
      aria-label={decorative ? undefined : 'Sentipeggio'}
      aria-hidden={decorative || undefined}
      className={`shrink-0 ${className}`}
    >
      {NOTES.map((note, index) => (
        <rect
          key={note.y}
          {...note}
          height={8}
          rx={1.5}
          fill={index === 0 ? PALETTE.accent : PALETTE.ivory}
          className={playing ? 'note' : undefined}
          style={playing ? { animationDelay: `${(NOTES.length - 1 - index) * 120}ms` } : undefined}
        />
      ))}
    </svg>
  )
}

export function Logo({ size = 17, className = '' }: { size?: number; className?: string }) {
  return (
    <span role="img" aria-label="Sentipeggio" className={`inline-flex items-center gap-2 ${className}`}>
      <LogoMark size={Math.round(size * 1.2)} decorative />
      <span aria-hidden style={{ fontSize: size }} className="font-semibold leading-none tracking-[-0.01em] text-ivory">
        Sentipeggio
      </span>
    </span>
  )
}
