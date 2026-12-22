import { describe, expect, it } from 'vitest'
import {
  defaultLevels,
  formatLevel,
  levelProblem,
  parseNumber,
  priceDecimals,
  profitDistance,
  stopDistance,
} from './manualLevels'

const PCTS = { stop: 0.03, tp1: 0.05, tp2: 0.1 }

describe('parseNumber', () => {
  it('reads a comma or a dot as the decimal mark', () => {
    expect(parseNumber('0,1251')).toBe(0.1251)
    expect(parseNumber(' 12.5 ')).toBe(12.5)
    expect(parseNumber('50')).toBe(50)
  })

  it('refuses anything that is not a plain number', () => {
    for (const text of ['', '.', ',', 'abc', '-1', '1e3', '1.2.3', '1,2,3']) expect(parseNumber(text)).toBeNull()
  })

  it('reads dots as thousands, the Turkish way', () => {
    expect(parseNumber('48.500')).toBe(48500)
    expect(parseNumber('48.521,16')).toBe(48521.16)
    expect(parseNumber('1.234.567')).toBe(1234567)
    expect(parseNumber('0.551')).toBe(0.551)
  })

  it('lets the current price settle what "1.234" means', () => {
    expect(parseNumber('1.234', 1.2)).toBe(1.234)
    expect(parseNumber('1.234', 1500)).toBe(1234)
  })

  it('reads back what the form shows', () => {
    for (const value of [48521.16, 1554.37, 1.2345, 0.12785]) {
      expect(parseNumber(formatLevel(value, value), value)).toBeCloseTo(value, 6)
    }
  })
})

describe('defaultLevels', () => {
  it('puts a long stop below and its take-profits above the price', () => {
    const levels = defaultLevels(100, 'long', PCTS)
    expect(levels.stop).toBeCloseTo(97)
    expect(levels.tp1).toBeCloseTo(105)
    expect(levels.tp2).toBeCloseTo(110)
  })

  it('mirrors them for a short', () => {
    const levels = defaultLevels(100, 'short', PCTS)
    expect(levels.stop).toBeCloseTo(103)
    expect(levels.tp1).toBeCloseTo(95)
    expect(levels.tp2).toBeCloseTo(90)
  })

  it('round-trips through the distances the API takes', () => {
    const levels = defaultLevels(0.1251, 'short', PCTS)
    expect(stopDistance(0.1251, 'short', levels.stop)).toBeCloseTo(0.03)
    expect(profitDistance(0.1251, 'short', levels.tp2)).toBeCloseTo(0.1)
  })
})

describe('levelProblem', () => {
  it('accepts the defaults', () => {
    expect(levelProblem(100, 'long', defaultLevels(100, 'long', PCTS), 3)).toBeNull()
  })

  it('names a stop on the wrong side', () => {
    expect(levelProblem(100, 'long', { stop: 101, tp1: 105, tp2: 110 }, 1)).toBe('stop_side')
  })

  it('names take-profits on the wrong side or out of order', () => {
    expect(levelProblem(100, 'short', { stop: 103, tp1: 101, tp2: 90 }, 1)).toBe('tp_side')
    expect(levelProblem(100, 'long', { stop: 97, tp1: 110, tp2: 105 }, 1)).toBe('tp_order')
  })

  it('names a stop past liquidation', () => {
    expect(levelProblem(100, 'long', { stop: 60, tp1: 105, tp2: 110 }, 3)).toBe('stop_too_far')
    expect(levelProblem(100, 'long', { stop: 60, tp1: 105, tp2: 110 }, 1)).toBeNull()
  })
})

describe('price formatting', () => {
  it('shows more decimals for cheaper coins', () => {
    expect(priceDecimals(65000)).toBe(2)
    expect(priceDecimals(0.1251)).toBe(5)
    expect(formatLevel(0.12135, 0.1251)).toBe('0,12135')
  })
})
