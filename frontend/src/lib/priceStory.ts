// The summary's chart: a price line with the headlines pinned to the moment they came.

import type { Candle, NewsItem } from './api'
import { newsTime } from './news'

export interface Point {
  /** Epoch milliseconds. */
  time: number
  price: number
}

/** The closing prices as a line; each sits at the end of its candle, when it was known. */
export function priceLine(candles: readonly Candle[], candleMs: number, now: number): Point[] {
  return candles
    .map((candle) => ({ time: Math.min(Date.parse(candle.time) + candleMs, now), price: Number(candle.close) }))
    .filter((point) => Number.isFinite(point.time) && Number.isFinite(point.price) && point.price > 0)
    .sort((a, b) => a.time - b.time)
}

/** The price at a moment, read off the line between two known points. null outside it. */
export function priceAt(line: readonly Point[], time: number): number | null {
  const first = line[0]
  const last = line.at(-1)
  if (!first || !last || time < first.time || time > last.time) return null
  let low = 0
  let high = line.length - 1
  while (high - low > 1) {
    const middle = (low + high) >> 1
    if (line[middle]!.time <= time) low = middle
    else high = middle
  }
  const a = line[low]!
  const b = line[high]!
  if (b.time === a.time) return b.price
  return a.price + ((b.price - a.price) * (time - a.time)) / (b.time - a.time)
}

export interface Pin {
  item: NewsItem
  time: number
  price: number
}

/**
 * The headlines worth pinning: read by the model, about this coin or the market as a whole,
 * and inside the line. The strongest ones win when there are too many to tell apart.
 */
export function pinsFor(items: readonly NewsItem[], symbol: string, line: readonly Point[], most = 14): Pin[] {
  const pins: Pin[] = []
  const seen = new Set<string>()
  for (const item of items) {
    if (!item.read_by_ai || item.impact === null || (item.main_coin !== symbol && item.main_coin !== null)) continue
    const time = Date.parse(newsTime(item))
    const price = priceAt(line, time)
    // Several sites carry the same story; its summary comes out the same.
    const story = item.summary_tr || item.title
    if (price === null || seen.has(story)) continue
    seen.add(story)
    pins.push({ item, time, price })
  }
  return pins
    .sort((a, b) => (b.item.impact ?? 0) - (a.item.impact ?? 0) || b.time - a.time)
    .slice(0, most)
    .sort((a, b) => a.time - b.time)
}

/** The pin to open with: the strongest, and of those the newest. */
export function leadPin(pins: readonly Pin[]): Pin | null {
  return pins.reduce<Pin | null>(
    (best, pin) => (best === null || (pin.item.impact ?? 0) >= (best.item.impact ?? 0) ? pin : best),
    null,
  )
}

/** Round price levels for the grid, two to five of them. */
export function gridLevels(low: number, high: number): number[] {
  const span = high - low
  if (!(span > 0) || !Number.isFinite(span)) return []
  const rough = span / 4
  const size = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * size).find((value) => span / value <= 5) ?? size * 10
  const levels: number[] = []
  for (let index = Math.ceil(low / step); index * step <= high; index++) levels.push(Number((index * step).toPrecision(10)))
  return levels
}

const HOUR = 3_600_000
const TICK_HOURS = [1, 2, 3, 4, 6, 12, 24, 48, 120, 168]

/** Round local hours or days for the time axis, at most ``most`` of them. */
export function timeTicks(from: number, to: number, most: number): number[] {
  const hours = TICK_HOURS.find((value) => (to - from) / (value * HOUR) <= most) ?? 336
  const day = new Date(from)
  day.setHours(0, 0, 0, 0)
  const ticks: number[] = []
  // Stepped by the calendar, so a clock change does not shift the labels.
  for (let index = 0; ; index++) {
    const at = new Date(day)
    at.setHours(index * hours)
    if (at.getTime() > to) return ticks
    if (at.getTime() >= from) ticks.push(at.getTime())
  }
}
