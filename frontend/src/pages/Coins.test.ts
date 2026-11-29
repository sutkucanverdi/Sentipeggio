import { describe, expect, it } from 'vitest'
import type { CoinOutlook, Position } from '../lib/api'
import { changeWords, newsShiftWords, plainStory, replayVerdict, tradeTitle, tradesFor } from './Coins'

describe('tradeTitle', () => {
  it('says whose money the trade uses', () => {
    expect(tradeTitle('BTC', 'mock', null)).toBe('Demo parayla BTC dene')
    expect(tradeTitle('BTC', 'testnet', 'testnet')).toBe('BTC işlemini test hesabında dene')
    expect(tradeTitle('BTC', 'testnet', 'live')).toBe('BTC işlemi aç · gerçek para')
    expect(tradeTitle('BTC', 'testnet', 'none')).toBe('BTC işlemi aç')
  })
})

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

describe('tradesFor', () => {
  const position = (overrides: Partial<Position>): Position => ({
    id: 'p',
    signal_id: null,
    symbol: 'BTC/USDT:USDT',
    venue_type: 'cex',
    venue: 'bybit',
    direction: 'long',
    status: 'closed',
    entry_price: '1',
    amount: '1',
    remaining_amount: '0',
    leverage: 1,
    margin_usd: '1',
    stop_price: '1',
    tp1_price: null,
    tp2_price: null,
    tp1_filled: false,
    realized_pnl_usd: '0',
    fees_usd: '0',
    close_reason: 'stop_loss',
    opened_at: '2026-11-01T00:00:00Z',
    closed_at: '2026-11-02T00:00:00Z',
    ...overrides,
  })

  it('keeps one coin, open trades first, newest closed next, and sums the result', () => {
    const result = tradesFor(
      [
        position({ id: 'old', realized_pnl_usd: '5', closed_at: '2026-11-02T00:00:00Z' }),
        position({ id: 'eth', symbol: 'ETH/USDT:USDT', realized_pnl_usd: '100' }),
        position({ id: 'new', realized_pnl_usd: '-2', closed_at: '2026-11-09T00:00:00Z' }),
        position({ id: 'open', status: 'open', closed_at: null }),
        position({ id: 'bitcoincash', symbol: 'BCH/USDT:USDT' }),
      ],
      'BTC',
    )
    expect(result.list.map((p) => p.id)).toEqual(['open', 'new', 'old'])
    expect(result.closed).toBe(2)
    expect(result.closedPnl).toBe(3)
  })
})
