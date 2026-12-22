import { describe, expect, it } from 'vitest'
import { frameScene, greeting, lampAt, LAMP, PICTURE, SIGNAL_SECONDS, timeOfDay } from './scene'

describe('timeOfDay', () => {
  it('covers the whole day', () => {
    expect([0, 4, 5, 8, 9, 16, 17, 19, 20, 23].map(timeOfDay)).toEqual([
      'night', 'night', 'dawn', 'dawn', 'day', 'day', 'dusk', 'dusk', 'night', 'night',
    ])
  })
})

describe('frameScene', () => {
  const sizes = [[320, 568], [390, 844], [768, 1024], [1024, 768], [1440, 900], [2560, 1080], [3840, 2160], [1100, 260], [358, 240]]
  it.each(sizes)('stays inside the picture at %i x %i', (width, height) => {
    for (const at of [0.55, 0.66]) {
      const { scale, centre, horizon } = frameScene(width, height, at)
      expect(centre - (scale * width) / 2).toBeGreaterThanOrEqual(-PICTURE.halfWidth - 1e-9)
      expect(centre + (scale * width) / 2).toBeLessThanOrEqual(PICTURE.halfWidth + 1e-9)
      expect(horizon * scale).toBeLessThanOrEqual(PICTURE.height + 1e-9)
    }
  })
  it.each(sizes)('shows the lighthouse at %i x %i', (width, height) => {
    const { scale, centre } = frameScene(width, height, 0.66)
    const x = (LAMP.x - centre) / scale + width / 2
    expect(x).toBeGreaterThan(0)
    expect(x).toBeLessThan(width)
  })
  it('survives an element without a size', () => {
    expect(Number.isFinite(frameScene(0, 0, 0.6).scale)).toBe(true)
  })
})

describe('lampAt', () => {
  it('flashes five times, then stays dark', () => {
    let flashes = 0
    let lit = false
    for (let t = 0; t < SIGNAL_SECONDS; t += 0.02) {
      const now = lampAt(t) > 0.6
      if (now && !lit) flashes++
      lit = now
    }
    expect(flashes).toBe(5)
    expect(lampAt(11)).toBeLessThan(0.01)
  })
})

describe('greeting', () => {
  it('follows the clock', () => {
    expect([3, 5, 11, 18, 23].map(greeting)).toEqual(['İyi geceler', 'Günaydın', 'İyi günler', 'İyi akşamlar', 'İyi geceler'])
  })
})
