import { useEffect, useRef, useState } from 'react'
import dawn from '../assets/scene/dawn.webp'
import day from '../assets/scene/day.webp'
import dusk from '../assets/scene/dusk.webp'
import night from '../assets/scene/night.webp'
import { frameScene, LAMP, lampAt, type Frame, type SceneTime } from '../lib/scene'
import { createSea, LIGHTS, type Sea } from './sea'

const PICTURES: Record<SceneTime, string> = { dawn, day, dusk, night }

const FRAME_MS = 1000 / 30
/** What one frame may cost the graphics card before the sea is drawn coarser. */
const BUDGET_MS = 9
/** Sharpness steps, in canvas pixels per screen pixel. Below the last the sea stands still. */
const SHARPNESS = [1, 0.75, 0.5, 0.35]
const MAX_PIXELS = 700_000
/** The reflection is blurred anyway, so half the picture's width will do. */
const MIRROR_WIDTH = 1440

/** Where this computer ended up on SHARPNESS, so the next page does not find out again. */
let settled = 0

const stillWanted = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/**
 * An island at sea with a lighthouse. The sky and the land are a picture (tools/scene); the
 * water is drawn live on top and stops whenever nobody can see it. Without a graphics card,
 * or with one that cannot keep up, the picture's own mirror image is the sea.
 */
export function Scenery({
  time,
  horizon = 0.66,
  className = '',
}: {
  time: SceneTime
  /** Where the horizon runs, as a share of the height. */
  horizon?: number
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const image = useRef<HTMLImageElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const lamp = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [loaded, setLoaded] = useState<SceneTime | null>(null)
  const [live, setLive] = useState(false)
  // The running sea reads these, so a change does not start it over.
  const state = useRef({ frame: null as Frame | null, ...size })

  const frame = size.width && size.height ? frameScene(size.width, size.height, horizon) : null
  const placed = frame !== null
  useEffect(() => {
    state.current = { frame, ...size }
  })

  useEffect(() => {
    const element = box.current
    if (!element) return
    const measure = () => setSize({ width: element.clientWidth, height: element.clientHeight })
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const element = canvas.current
    const picture = image.current
    const area = box.current
    if (loaded !== time || !element || !picture || !area || settled >= SHARPNESS.length) return

    let water: Sea | null = null
    let request = 0
    let last = 0
    let seconds = 40
    let visible = true
    let stopped = false
    let costs: number[] = []
    let measured = 0

    const paint = (now: number) => {
      request = 0
      if (stopped || !water) return
      const { frame: view, width, height } = state.current
      const elapsed = now - last
      if (view && elapsed >= FRAME_MS - 2) {
        last = now
        seconds += Math.min(elapsed, 100) / 1000
        const light = stillWanted() ? 0.8 : lampAt(seconds)
        const below = height - view.horizon
        const density = Math.min(window.devicePixelRatio || 1, 1.5, Math.sqrt(MAX_PIXELS / Math.max(1, width * below))) * SHARPNESS[settled]!
        // Every so often a frame is timed to the end, to notice a card that struggles.
        const check = measured < 12 || measured % 45 === 0
        const started = performance.now()
        water.draw({
          width: Math.max(1, Math.round(width * density)),
          height: Math.max(1, Math.round(below * density)),
          scale: view.scale / density,
          centre: view.centre,
          seconds,
          lamp: light,
        })
        if (check) {
          water.finish()
          // The first frames also pay for setting up.
          if (measured >= 3) costs.push(performance.now() - started)
          if (costs.length >= 5) {
            const typical = costs.sort((a, b) => a - b)[2]!
            costs = []
            if (typical > BUDGET_MS) {
              settled += 1
              measured = 0
              if (settled >= SHARPNESS.length) {
                stop()
                return
              }
            }
          }
        }
        measured += 1
        if (lamp.current) lamp.current.style.opacity = String(light * LIGHTS[time].lamp)
        setLive(true)
      }
      if (visible && !document.hidden && !stillWanted()) request = requestAnimationFrame(paint)
    }
    const wake = () => {
      if (water && !request && !stopped && visible && !document.hidden) request = requestAnimationFrame(paint)
    }
    const stop = () => {
      stopped = true
      cancelAnimationFrame(request)
      setLive(false)
      if (lamp.current) lamp.current.style.opacity = '0.8'
    }
    const lost = (event: Event) => {
      event.preventDefault()
      stop()
    }

    const seen = new IntersectionObserver(([entry]) => {
      visible = Boolean(entry?.isIntersecting)
      wake()
    })
    seen.observe(area)
    const resized = new ResizeObserver(wake)
    resized.observe(area)
    document.addEventListener('visibilitychange', wake)
    element.addEventListener('webglcontextlost', lost)
    // Decoded and shrunk off the main thread, so the page never waits for it.
    createImageBitmap(picture, { resizeWidth: MIRROR_WIDTH, resizeQuality: 'medium' })
      .then((mirror) => {
        if (!stopped) water = createSea(element, mirror, time)
        mirror.close()
        wake()
      })
      .catch(() => undefined)
    return () => {
      stop()
      seen.disconnect()
      resized.disconnect()
      document.removeEventListener('visibilitychange', wake)
      element.removeEventListener('webglcontextlost', lost)
      water?.dispose()
    }
  }, [loaded, time, placed])

  const place = frame && {
    width: 2 / frame.scale,
    height: 0.8 / frame.scale,
    left: size.width / 2 - (1 + frame.centre) / frame.scale,
    top: frame.horizon - 0.8 / frame.scale,
  }
  return (
    <div ref={box} aria-hidden className={`pointer-events-none absolute inset-0 overflow-hidden bg-base ${className}`}>
      {/* A new picture is a new element, so an old one never shows under the wrong light. */}
      <img
        key={time}
        ref={image}
        src={PICTURES[time]}
        alt=""
        decoding="async"
        onLoad={() => setLoaded(time)}
        className={`absolute max-w-none transition-opacity duration-700 ${loaded === time && place ? '' : 'opacity-0'}`}
        style={place ?? undefined}
      />
      {frame && place && loaded === time && (
        <>
          <div className="absolute inset-x-0 bottom-0 overflow-hidden bg-base" style={{ top: frame.horizon }}>
            {!live && (
              <img
                src={PICTURES[time]}
                alt=""
                className="absolute max-w-none opacity-60 blur-[3px]"
                style={{ ...place, top: 0, transform: 'scaleY(-1)' }}
              />
            )}
          </div>
          <canvas
            key={`sea-${time}`}
            ref={canvas}
            className={`absolute bottom-0 left-0 w-full ${live ? '' : 'invisible'}`}
            style={{ top: frame.horizon, height: size.height - frame.horizon }}
          />
          <div
            ref={lamp}
            className="lamp absolute"
            style={{
              left: (LAMP.x - frame.centre) / frame.scale + size.width / 2,
              top: frame.horizon - LAMP.y / frame.scale,
              opacity: 0,
            }}
          />
        </>
      )}
    </div>
  )
}
