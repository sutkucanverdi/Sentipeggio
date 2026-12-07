import { useMemo } from 'react'

// A dawn landscape drawn in code: each ridge is a quiet price line, so the
// scenery belongs to the product rather than to a stock photo.

const WIDTH = 1600
const HEIGHT = 900

function seeded(seed: number) {
  let state = seed
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296
    return state / 4294967296
  }
}

// A smoothed random walk that drifts back towards its base, like a calm market.
function ridgeLine(seed: number, base: number, swing: number, step: number) {
  const random = seeded(seed)
  const points: [number, number][] = []
  let y = base
  for (let x = -step; x <= WIDTH + step; x += step) {
    y += (random() - 0.5) * swing + (base - y) * 0.18
    points.push([x, y])
  }
  const [first, ...rest] = points as [[number, number], ...[number, number][]]
  let line = `M${first[0]},${first[1].toFixed(1)}`
  let previous = first
  for (const point of rest) {
    const midX = (previous[0] + point[0]) / 2
    const midY = (previous[1] + point[1]) / 2
    line += ` Q${previous[0]},${previous[1].toFixed(1)} ${midX},${midY.toFixed(1)}`
    previous = point
  }
  line += ` L${previous[0]},${previous[1].toFixed(1)}`
  return { line, area: `${line} L${previous[0]},${HEIGHT} L${first[0]},${HEIGHT} Z` }
}

const RIDGES = [
  { seed: 7, base: 610, swing: 40, step: 64, fill: '#6b6266' },
  { seed: 19, base: 660, swing: 54, step: 56, fill: '#46414a' },
  { seed: 41, base: 725, swing: 66, step: 48, fill: '#2a282e' },
  { seed: 57, base: 790, swing: 70, step: 44, fill: '#18171b' },
  { seed: 83, base: 850, swing: 52, step: 40, fill: '#0e0e10' },
]

/**
 * ``ambient`` is the still, dimmed version that sits behind the app: no drifting mist
 * and the content area kept dark, with the scenery showing near the bottom.
 */
export function Landscape({ ambient = false }: { ambient?: boolean }) {
  const ridges = useMemo(() => RIDGES.map((ridge) => ({ ...ridge, ...ridgeLine(ridge.seed, ridge.base, ridge.swing, ridge.step) })), [])
  const front = ridges.at(-1)

  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 overflow-hidden bg-base">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="xMidYMax slice"
        className="absolute inset-0 size-full"
      >
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#14161d" />
            <stop offset="0.38" stopColor="#2c2d38" />
            <stop offset="0.62" stopColor="#6d5f5a" />
            <stop offset="0.74" stopColor="#a88a72" />
            <stop offset="1" stopColor="#2a2629" />
          </linearGradient>
          <radialGradient id="dawn" cx="0.5" cy="0.68" r="0.6">
            <stop offset="0" stopColor="#f6dcb2" stopOpacity="0.75" />
            <stop offset="0.3" stopColor="#d9ae80" stopOpacity="0.3" />
            <stop offset="1" stopColor="#cfa77a" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="ridgeGlow" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#ece6da" stopOpacity="0" />
            <stop offset="0.5" stopColor="#ece6da" stopOpacity="0.55" />
            <stop offset="1" stopColor="#ece6da" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="ground" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#0b0b0c" stopOpacity="0" />
            <stop offset="1" stopColor="#0b0b0c" stopOpacity="0.95" />
          </linearGradient>
          <filter id="sun" x="-100%" y="-100%" width="300%" height="300%">
            <feGaussianBlur stdDeviation="10" />
          </filter>
          <filter id="mist" x="-20%" y="-50%" width="140%" height="200%">
            <feGaussianBlur stdDeviation="28" />
          </filter>
        </defs>

        <rect width={WIDTH} height={HEIGHT} fill="url(#sky)" />
        <rect width={WIDTH} height={HEIGHT} fill="url(#dawn)" />
        <circle cx={WIDTH / 2} cy={620} r={150} fill="#fbe7c6" opacity={0.18} filter="url(#mist)" />
        <circle cx={WIDTH / 2} cy={628} r={46} fill="#fff1da" opacity={0.75} filter="url(#sun)" />

        {ridges.map((ridge, index) => (
          <g key={ridge.seed}>
            <path d={ridge.area} fill={ridge.fill} />
            {index < ridges.length - 1 && (
              <ellipse
                className={ambient ? undefined : 'mist-drift'}
                style={{ animationDelay: `${index * -9}s` }}
                cx={WIDTH * (0.3 + index * 0.2)}
                cy={ridge.base + 24}
                rx={560}
                ry={40}
                fill="#e9e2d6"
                opacity={0.16 - index * 0.025}
                filter="url(#mist)"
              />
            )}
          </g>
        ))}

        <path
          className={ambient ? undefined : 'ridge-draw'}
          d={front?.line}
          fill="none"
          stroke="url(#ridgeGlow)"
          strokeWidth={1.4}
          pathLength={1}
        />
        <rect y={HEIGHT * 0.55} width={WIDTH} height={HEIGHT * 0.45} fill="url(#ground)" />
      </svg>
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_45%,rgb(0_0_0/0.55)_100%)]" />
      {ambient && (
        <>
          <div className="absolute inset-0 bg-gradient-to-b from-base via-base/[0.88] to-base/25" />
          <div className="absolute -right-40 -top-60 size-[760px] rounded-full bg-[radial-gradient(closest-side,rgb(232_196_143/0.13),transparent)]" />
        </>
      )}
    </div>
  )
}
