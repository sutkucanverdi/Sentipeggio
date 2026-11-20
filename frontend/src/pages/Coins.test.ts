import { describe, expect, it } from 'vitest'
import type { CoinOutlook } from '../lib/api'
import { changeWords, newsShiftWords, plainStory, replayVerdict } from './Coins'

const replay = (hit: number | null, baseline: number | null): CoinOutlook['replay'] => ({
  days: 365,
  hit_rate: hit,
  baseline_hit_rate: baseline,
  brier: 0.66,
  baseline_brier: 0.65,
  range_rate: 0.8,
})

describe('changeWords', () => {
  it('says which way the price moved', () => {
    expect(changeWords(0.042)).toBe('%4,2 yükseldi')
    expect(changeWords(-0.013)).toBe('%1,3 düştü')
  })

  it('treats tiny moves and missing data plainly', () => {
    expect(changeWords(0.0001)).toBe('neredeyse değişmedi')
    expect(changeWords(null)).toBe('bilinmiyor')
  })
})

describe('replayVerdict', () => {
  it('calls a near-baseline result what it is', () => {
    expect(replayVerdict(replay(0.44, 0.44))).toContain('şansa yakın')
  })

  it('credits a real edge but does not promise anything', () => {
    expect(replayVerdict(replay(0.5, 0.44))).toContain('garanti değil')
  })

  it('warns when the method does worse than guessing', () => {
    expect(replayVerdict(replay(0.37, 0.45))).toContain('güvenmeyin')
  })

  it('handles a missing replay', () => {
    expect(replayVerdict(replay(null, null))).toContain('yeterli fiyat geçmişi yok')
  })
})

describe('newsShiftWords', () => {
  it('reports the shift in points', () => {
    expect(newsShiftWords(0.06)).toBe('Haberler yükseliş olasılığını 6 puan artırdı.')
    expect(newsShiftWords(-0.09)).toBe('Haberler yükseliş olasılığını 9 puan azalttı.')
    expect(newsShiftWords(0.001)).toBe('Haberler oranları değiştirmedi.')
  })
})

describe('plainStory', () => {
  it('reads like a sentence a beginner understands', () => {
    const story = plainStory({
      name: 'Bitcoin',
      facts: {
        price: 59000,
        change_24h: -0.047,
        change_7d: 0.02,
        change_30d: null,
        volatility: 'hareketli',
        weekly_swing: 0.08,
        trend: 'down',
      },
    } as CoinOutlook)
    expect(story).toBe(
      'Bitcoin son 24 saatte %4,7 düştü, son 7 günde %2,0 yükseldi. ' +
        'Fiyat şu an her zamankinden hareketli; ani iniş çıkışlar olabilir. ' +
        'Tipik bir haftada fiyat yaklaşık ±%8 oynuyor.',
    )
  })
})
