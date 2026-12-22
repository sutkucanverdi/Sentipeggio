/**
 * Price levels for the manual trade form.
 *
 * The form shows prices, the API takes distances from the entry (0.03 = 3%), so the
 * stop and take-profits follow the real fill instead of a price typed a second ago.
 */

export type Direction = 'long' | 'short'

export interface Levels {
  stop: number
  tp1: number
  tp2: number
}

/**
 * Reads a typed amount the way a Turkish user writes it: "55.000", "55.000,50", "0,0551".
 * "1.234" can also mean 1,234; the price it should be near, when known, settles it.
 */
export function parseNumber(text: string, near?: number | null): number | null {
  const cleaned = text.trim().replace(/\s|\$|TL/gi, '')
  if (/^\d+$|^\d*,\d+$|^\d+,$|^[1-9]\d{0,2}(\.\d{3})+,\d*$/.test(cleaned)) {
    return Number(cleaned.replace(/\./g, '').replace(',', '.'))
  }
  const grouped = /^[1-9]\d{0,2}(\.\d{3})+$/.test(cleaned) ? Number(cleaned.replace(/\./g, '')) : null
  const plain = /^\d*\.\d+$|^\d+\.$/.test(cleaned) ? Number(cleaned) : null
  if (grouped === null || plain === null) return grouped ?? plain
  if (!near || !(near > 0)) return grouped
  return Math.abs(Math.log(plain / near)) < Math.abs(Math.log(grouped / near)) ? plain : grouped
}

/** Enough decimals to show a move of about 0.01% at this price. */
export function priceDecimals(price: number): number {
  if (!(price > 0)) return 2
  return Math.min(8, Math.max(2, Math.ceil(-Math.log10(price)) + 4))
}

export function formatLevel(value: number, reference: number): string {
  const digits = priceDecimals(reference)
  return value.toLocaleString('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** The risk profile's distances turned into prices around the current price. */
export function defaultLevels(
  mark: number,
  direction: Direction,
  pcts: { stop: number; tp1: number; tp2: number },
): Levels {
  const sign = direction === 'long' ? 1 : -1
  return {
    stop: mark * (1 - sign * pcts.stop),
    tp1: mark * (1 + sign * pcts.tp1),
    tp2: mark * (1 + sign * pcts.tp2),
  }
}

/** Distance of a stop from the price, positive when it is on the losing side. */
export function stopDistance(mark: number, direction: Direction, stop: number): number {
  return direction === 'long' ? (mark - stop) / mark : (stop - mark) / mark
}

/** Distance of a take-profit from the price, positive when it is on the winning side. */
export function profitDistance(mark: number, direction: Direction, target: number): number {
  return direction === 'long' ? (target - mark) / mark : (mark - target) / mark
}

export type LevelProblem = 'stop_side' | 'tp_side' | 'tp_order' | 'stop_too_far'

/**
 * What is wrong with the typed levels, if anything. The server checks the same rules;
 * this only explains them before the click.
 */
export function levelProblem(
  mark: number,
  direction: Direction,
  levels: Levels,
  leverage: number,
): LevelProblem | null {
  const stop = stopDistance(mark, direction, levels.stop)
  const tp1 = profitDistance(mark, direction, levels.tp1)
  const tp2 = profitDistance(mark, direction, levels.tp2)
  if (!(stop > 0)) return 'stop_side'
  if (!(tp1 > 0) || !(tp2 > 0)) return 'tp_side'
  if (!(tp1 < tp2)) return 'tp_order'
  // Same margin as the server: liquidation sits about 1/leverage away, less maintenance.
  if (stop >= 1 / leverage - 0.005) return 'stop_too_far'
  return null
}

export const LEVEL_PROBLEMS: Record<LevelProblem, string> = {
  stop_side: 'Zarar durdur fiyatı, giriş fiyatının zarar tarafında olmalı.',
  tp_side: 'Kâr al fiyatları, giriş fiyatının kâr tarafında olmalı.',
  tp_order: 'İkinci kâr al, birinciden daha uzakta olmalı.',
  stop_too_far: 'Zarar durdur, bu kaldıraçta likidasyon fiyatının ötesinde kalıyor.',
}

/** A ratio as the API expects it: a decimal string, six places. */
export const ratio = (value: number): string => value.toFixed(6)
