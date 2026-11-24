import { describe, expect, it } from 'vitest'
import type { DcaResult } from '../lib/api'
import { firstSteps } from '../lib/firstSteps'
import { money } from '../lib/format'
import { alertSentence, dcaStory, parsePrice } from './CoinTools'

describe('parsePrice', () => {
  it('reads prices the way Turkish users type them', () => {
    expect(parsePrice('55.000')).toBe(55000)
    expect(parsePrice('55.000,50')).toBe(55000.5)
    expect(parsePrice('0,0551')).toBe(0.0551)
    expect(parsePrice('1.5')).toBe(1.5)
    expect(parsePrice('$ 60000')).toBe(60000)
    expect(parsePrice('1.234.567')).toBe(1234567)
  })

  it('refuses empty, zero, negative and garbage', () => {
    for (const text of ['', '   ', '0', '-5', 'abc', '1,2,3']) expect(parsePrice(text)).toBeNull()
  })
})

describe('alertSentence', () => {
  it('picks the direction from the current price', () => {
    expect(alertSentence('BTC', 55000, 59000)).toBe('BTC 55.000,00 $ altına inerse haber ver')
    expect(alertSentence('BTC', 65000, 59000)).toBe('BTC 65.000,00 $ üstüne çıkarsa haber ver')
    expect(alertSentence('BTC', 65000, null)).toContain('üstüne çıkarsa')
  })
})

describe('money', () => {
  it('formats lira and dollars', () => {
    expect(money(1234.5, 'TRY')).toBe('1.234,50 TL')
    expect(money(1234.5, 'USD')).toBe('$1.234,50')
    expect(money(25000, 'TRY', 0)).toBe('25.000 TL')
    expect(money(null, 'TRY')).toBe('—')
  })
})

describe('dcaStory', () => {
  const base: DcaResult = {
    symbol: 'BTC',
    currency: 'TRY',
    amount: 1000,
    frequency: 'month',
    start: '2024-11-23T00:00:00Z',
    buys: 25,
    invested: 25000,
    coins: 0.01,
    value: 20669,
    profit: -4331,
    profit_pct: -0.173,
    average_cost: 2500000,
    current_price: 3000000,
    worst_pct: -0.254,
    lump_sum_value: 22283,
    usd_hold_value: 30167,
    points: [],
  }

  it('tells a loss plainly', () => {
    expect(dcaStory(base, 'BTC')).toBe(
      'Kasım 2024 itibarıyla her ay 1.000 TL ile BTC alsaydınız toplam 25.000 TL yatırırdınız; ' +
        'bugün değeri 20.669 TL olurdu (%17,3 zarar).',
    )
  })

  it('tells a gain plainly', () => {
    const story = dcaStory({ ...base, value: 30000, profit: 5000, profit_pct: 0.2, frequency: 'week' }, 'ETH')
    expect(story).toContain('her hafta')
    expect(story).toContain('(%20,0 kâr)')
  })
})

describe('firstSteps', () => {
  it('marks each step from what the user has done', () => {
    const steps = firstSteps({ visited: true, alerts: 0, positions: 2 })
    expect(steps.map((step) => step.done)).toEqual([true, false, true])
  })
})
