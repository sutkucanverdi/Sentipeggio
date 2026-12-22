/** The scenery behind the login page and the summary: when it is what, and what goes where. */

export type SceneTime = 'dawn' | 'day' | 'dusk' | 'night'
export const SCENE_TIMES: readonly SceneTime[] = ['dawn', 'day', 'dusk', 'night']

export function timeOfDay(hour: number): SceneTime {
  if (hour >= 5 && hour < 9) return 'dawn'
  if (hour >= 9 && hour < 17) return 'day'
  if (hour >= 17 && hour < 20) return 'dusk'
  return 'night'
}

const KEY = 'sentipeggio.scene'

/** The scene somebody picked, or null to follow the clock. */
export function storedScene(): SceneTime | null {
  try {
    const value = localStorage.getItem(KEY)
    return SCENE_TIMES.find((time) => time === value) ?? null
  } catch {
    return null
  }
}

export function storeScene(time: SceneTime | null) {
  try {
    if (time) localStorage.setItem(KEY, time)
    else localStorage.removeItem(KEY)
  } catch {
    // Without storage the choice simply lasts until the page closes.
  }
}

/*
 * Places in the picture are given as the camera sees them: x to the right and y up from the
 * horizon, both divided by the distance ahead. tools/scene renders x from -1 to 1 and y from
 * 0 to 0.8.
 */
export const PICTURE = { halfWidth: 1, height: 0.8 } as const
export const LAMP = { x: 0.2622, y: 0.085 } as const

export type Frame = {
  /** View units per CSS pixel. */
  scale: number
  /** The x at the middle of the element. */
  centre: number
  /** Where the horizon runs, in CSS pixels from the top. */
  horizon: number
}

/** Fits the picture to an element. Narrow screens look at the island, wide ones at all of it. */
export function frameScene(width: number, height: number, horizonAt: number): Frame {
  const horizon = Math.round(height * horizonAt)
  // Never past the edges of the picture, at the side or at the top.
  const scale = Math.min(0.62 / Math.max(horizon, 1), (2 * PICTURE.halfWidth) / Math.max(width, 1))
  const seen = scale * width
  const wide = Math.min(1, Math.max(0, (seen - 0.6) / 0.7))
  const room = PICTURE.halfWidth - seen / 2
  return { scale, horizon, centre: Math.max(-room, Math.min(room, 0.37 * (1 - wide))) }
}

/**
 * The lighthouse's own signal, as every real one has: five flashes, one for each note of the
 * logo, then a dark pause. Returns 0 to 1.
 */
export const SIGNAL_SECONDS = 14
export function lampAt(seconds: number): number {
  const t = ((seconds % SIGNAL_SECONDS) + SIGNAL_SECONDS) % SIGNAL_SECONDS
  let light = 0
  for (let flash = 0; flash < 5; flash++) {
    const d = t - (0.9 + flash * 1.35)
    light = Math.max(light, Math.exp(-((d / (d < 0 ? 0.16 : 0.34)) ** 2)))
  }
  return light
}

export function greeting(hour: number): string {
  if (hour >= 5 && hour < 11) return 'Günaydın'
  if (hour >= 11 && hour < 18) return 'İyi günler'
  if (hour >= 18 && hour < 23) return 'İyi akşamlar'
  return 'İyi geceler'
}
