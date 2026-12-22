import { describe, expect, it } from 'vitest'
import type { Candle, NewsItem } from './api'
import { gridLevels, leadPin, pinsFor, priceAt, priceLine, timeTicks } from './priceStory'

const HOUR = 3_600_000
const at = (hour: number) => new Date(Date.UTC(2026, 0, 1, hour)).toISOString()
const candle = (hour: number, close: number): Candle => ({
  time: at(hour), open: '1', high: '1', low: '1', close: String(close), volume: '1',
})
const news = (id: string, hour: number, over: Partial<NewsItem> = {}): NewsItem => ({
  id, source: 's', title: id, url: null, summary: '', published_at: at(hour), fetched_at: at(hour), coins: [],
  analyzed: true, read_by_ai: true, impact: 50, direction: 'long', main_coin: 'BTC', summary_tr: `özet ${id}`, ...over,
})
const line = priceLine([candle(0, 100), candle(1, 110), candle(2, 120)], HOUR, Date.parse(at(3)))

describe('priceLine', () => {
  it('puts each close at the end of its candle, never in the future', () => {
    expect(line.map((p) => p.time)).toEqual([1, 2, 3].map((h) => Date.parse(at(h))))
    const running = priceLine([candle(0, 100), candle(1, 110)], HOUR, Date.parse(at(1)) + 60_000)
    expect(running.at(-1)!.time).toBe(Date.parse(at(1)) + 60_000)
  })
  it('leaves out prices that are not numbers', () => {
    expect(priceLine([{ ...candle(0, 1), close: 'x' }], HOUR, Date.now())).toEqual([])
  })
})

describe('priceAt', () => {
  it('reads between the points and not beyond them', () => {
    expect(priceAt(line, Date.parse(at(1)))).toBe(100)
    expect(priceAt(line, Date.parse(at(1)) + HOUR / 2)).toBe(105)
    expect(priceAt(line, Date.parse(at(3)))).toBe(120)
    expect(priceAt(line, Date.parse(at(0)))).toBeNull()
    expect(priceAt([], 0)).toBeNull()
  })
})

describe('pinsFor', () => {
  it('keeps this coin and the whole market, read by the model, inside the line', () => {
    const pins = pinsFor(
      [
        news('a', 1), news('market', 2, { main_coin: null }), news('eth', 2, { main_coin: 'ETH' }),
        news('rules', 2, { read_by_ai: false }), news('unscored', 2, { impact: null }), news('old', 0),
        news('copy', 2, { summary_tr: 'özet a' }),
      ],
      'BTC', line,
    )
    expect(pins.map((pin) => pin.item.id)).toEqual(['a', 'market'])
  })
  it('prefers the strongest and shows them in order of time', () => {
    const pins = pinsFor([news('weak', 1, { impact: 41 }), news('strong', 3, { impact: 90 }), news('mid', 2, { impact: 60 })], 'BTC', line, 2)
    expect(pins.map((pin) => pin.item.id)).toEqual(['mid', 'strong'])
    expect(leadPin(pins)!.item.id).toBe('strong')
    expect(leadPin([])).toBeNull()
  })
})

describe('gridLevels', () => {
  it.each([[44166, 49588], [0.73, 0.79], [1.0001, 1.0002], [57, 62]])('gives a few round levels between %d and %d', (low, high) => {
    const levels = gridLevels(low, high)
    expect(levels.length).toBeGreaterThanOrEqual(2)
    expect(levels.length).toBeLessThanOrEqual(6)
    for (const level of levels) {
      expect(level).toBeGreaterThanOrEqual(low)
      expect(level).toBeLessThanOrEqual(high)
    }
  })
  it('has none for a flat line', () => expect(gridLevels(5, 5)).toEqual([]))
})

describe('timeTicks', () => {
  it.each([24, 168, 720])('gives round local times across %i hours', (hours) => {
    const to = Date.parse(at(5)) + 37 * 60_000
    const from = to - hours * HOUR
    const ticks = timeTicks(from, to, 6)
    expect(ticks.length).toBeGreaterThanOrEqual(3)
    expect(ticks.length).toBeLessThanOrEqual(7)
    for (const tick of ticks) {
      expect(new Date(tick).getMinutes()).toBe(0)
      expect(tick).toBeGreaterThanOrEqual(from)
      expect(tick).toBeLessThanOrEqual(to)
    }
  })
})
