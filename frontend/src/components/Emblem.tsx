// The turning mark shown while the app loads: rings that orbit at different
// speeds around a pulse line that keeps drawing itself.

const PULSE = 'M-30,0 L-15,0 L-9,-11 L-3,15 L4,-22 L10,8 L15,0 L30,0'

export function Emblem({ size = 168, pulse = true }: { size?: number; pulse?: boolean }) {
  // Lines keep a visible weight when the mark is drawn small.
  const k = Math.max(1, 120 / size)
  return (
    <svg width={size} height={size} viewBox="-84 -84 168 168" aria-hidden className="overflow-visible">
      <defs>
        <linearGradient id="emblem-arc" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ece6da" stopOpacity="0" />
          <stop offset="0.6" stopColor="#cfb27c" stopOpacity="0.9" />
          <stop offset="1" stopColor="#fbefd8" />
        </linearGradient>
        <radialGradient id="emblem-glow">
          <stop offset="0" stopColor="#e8c48f" stopOpacity="0.35" />
          <stop offset="1" stopColor="#e8c48f" stopOpacity="0" />
        </radialGradient>
        <filter id="emblem-blur" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="2.2" />
        </filter>
      </defs>

      <circle r={78} fill="url(#emblem-glow)" className="emblem-breathe" />

      <circle r={70} fill="none" stroke="rgb(255 255 255 / 0.06)" strokeWidth={1 * k} />
      <g className="emblem-spin" style={{ animationDuration: '2.6s' }}>
        <circle
          r={70}
          fill="none"
          stroke="url(#emblem-arc)"
          strokeWidth={1.6 * k}
          strokeLinecap="round"
          pathLength={100}
          strokeDasharray="28 72"
        />
        <circle cx={0} cy={-70} r={2.4 * k} fill="#fbefd8" />
      </g>

      <circle r={54} fill="none" stroke="rgb(255 255 255 / 0.05)" strokeWidth={1 * k} />
      <g className="emblem-spin-reverse" style={{ animationDuration: '1.9s' }}>
        <circle
          r={54}
          fill="none"
          stroke="#ece6da"
          strokeOpacity={0.55}
          strokeWidth={1.2 * k}
          strokeLinecap="round"
          pathLength={100}
          strokeDasharray="14 86"
        />
      </g>

      {k === 1 && <g className="emblem-spin" style={{ animationDuration: '14s' }}>
        <circle
          r={40}
          fill="none"
          stroke="#cfb27c"
          strokeOpacity={0.45}
          strokeWidth={1.4 * k}
          strokeLinecap="round"
          strokeDasharray="0.1 7"
        />
      </g>}

      {pulse && (
        <>
          <path d={PULSE} fill="none" stroke="#e8c48f" strokeWidth={3 * k} strokeLinecap="round" strokeLinejoin="round" opacity={0.5} filter="url(#emblem-blur)" pathLength={1} className="emblem-pulse" />
          <path d={PULSE} fill="none" stroke="#fbefd8" strokeWidth={1.6 * k} strokeLinecap="round" strokeLinejoin="round" pathLength={1} className="emblem-pulse" />
        </>
      )}
    </svg>
  )
}
