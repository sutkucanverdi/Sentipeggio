import { describe, expect, it } from 'vitest'
import type { Order, Position } from '../lib/api'
import { PALETTE } from '../lib/theme'
import { closedMessage } from './ClosePosition'
import { toMarkers } from './PriceChart'

// The chart shifts every timestamp by the local offset so it shows the user's own clock.
const LOCAL_OFFSET = -new Date().getTimezoneOffset() * 60
const HOUR = 3600
const seconds = (iso: string) => Date.parse(iso) / 1000

const order = (overrides: Partial<Order>): Order => ({
  id: 'o1',
  symbol: 'ARB/USDT:USDT',
  venue: 'okx',
  execution_mode: 'mock',
  side: 'buy',
  role: 'entry',
  order_type: 'market',
  status: 'filled',
  amount: '10',
  trigger_price: null,
  avg_fill_price: '1.2345',
  error: null,
  position_id: 'p1',
  created_at: '2026-03-10T12:34:56Z',
  updated_at: '2026-03-10T12:34:57Z',
  ...overrides,
})

const FIRST = seconds('2026-03-10T00:00:00Z')
const LAST = seconds('2026-03-10T23:00:00Z')

describe('toMarkers', () => {
  it('snaps a fill to the start of the candle it happened in', () => {
    const [marker] = toMarkers([order({})], '1h', FIRST, LAST)
    expect(marker?.time).toBe(seconds('2026-03-10T12:00:00Z') + LOCAL_OFFSET)
  })

  it('snaps to the candle of the chosen timeframe', () => {
    const at = (timeframe: '15m' | '4h' | '1d') => toMarkers([order({})], timeframe, FIRST, LAST)[0]?.time
    expect(at('15m')).toBe(seconds('2026-03-10T12:30:00Z') + LOCAL_OFFSET)
    expect(at('4h')).toBe(seconds('2026-03-10T12:00:00Z') + LOCAL_OFFSET)
    expect(at('1d')).toBe(seconds('2026-03-10T00:00:00Z') + LOCAL_OFFSET)
  })

  it('keeps a fill on a candle boundary in the candle that starts there', () => {
    const [marker] = toMarkers([order({ created_at: '2026-03-10T13:00:00Z' })], '1h', FIRST, LAST)
    expect(marker?.time).toBe(seconds('2026-03-10T13:00:00Z') + LOCAL_OFFSET)
  })

  it('draws a buy as a green arrow up below the candle', () => {
    const [marker] = toMarkers([order({ side: 'buy' })], '1h', FIRST, LAST)
    expect(marker).toMatchObject({ position: 'belowBar', shape: 'arrowUp', color: PALETTE.up })
  })

  it('draws a sell as a red arrow down above the candle', () => {
    const [marker] = toMarkers([order({ side: 'sell' })], '1h', FIRST, LAST)
    expect(marker).toMatchObject({ position: 'aboveBar', shape: 'arrowDown', color: PALETTE.down })
  })

  it('labels each marker with its role and fill price', () => {
    const text = (role: Order['role']) => toMarkers([order({ role })], '1h', FIRST, LAST)[0]?.text
    expect(text('entry')).toBe('Giriş 1,2345')
    expect(text('take_profit')).toBe('Kâr al 1,2345')
    expect(text('stop_loss')).toBe('Stop 1,2345')
    expect(text('close')).toBe('Kapatma 1,2345')
  })

  it('places stops and take-profits at their fill time, not when they were placed', () => {
    const resting = {
      created_at: '2026-03-10T08:10:00Z',
      updated_at: '2026-03-10T15:45:00Z',
    }
    const filledAt = seconds('2026-03-10T15:00:00Z') + LOCAL_OFFSET
    expect(toMarkers([order({ role: 'stop_loss', ...resting })], '1h', FIRST, LAST)[0]?.time).toBe(filledAt)
    expect(toMarkers([order({ role: 'take_profit', ...resting })], '1h', FIRST, LAST)[0]?.time).toBe(filledAt)
  })

  it('places entries and manual closes at the time they were sent', () => {
    const times = { created_at: '2026-03-10T08:10:00Z', updated_at: '2026-03-10T15:45:00Z' }
    const sentAt = seconds('2026-03-10T08:00:00Z') + LOCAL_OFFSET
    expect(toMarkers([order({ role: 'entry', ...times })], '1h', FIRST, LAST)[0]?.time).toBe(sentAt)
    expect(toMarkers([order({ role: 'close', ...times })], '1h', FIRST, LAST)[0]?.time).toBe(sentAt)
  })

  it('skips orders that did not fill', () => {
    const unfilled = [
      order({ status: 'open' }),
      order({ status: 'cancelled' }),
      order({ status: 'filled', avg_fill_price: null }),
    ]
    expect(toMarkers(unfilled, '1h', FIRST, LAST)).toEqual([])
    expect(toMarkers([], '1h', FIRST, LAST)).toEqual([])
  })

  it('skips fills outside the loaded candles and keeps the ones on the edges', () => {
    const fills = [
      order({ created_at: '2026-03-09T23:59:59Z' }),
      order({ created_at: '2026-03-10T00:00:00Z' }),
      order({ created_at: '2026-03-10T23:59:59Z' }),
      order({ created_at: '2026-03-11T00:00:00Z' }),
    ]
    expect(toMarkers(fills, '1h', FIRST, LAST).map((marker) => marker.time)).toEqual([
      FIRST + LOCAL_OFFSET,
      LAST + LOCAL_OFFSET,
    ])
  })

  it('returns markers in time order, as the chart library requires', () => {
    const fills = [
      order({ side: 'sell', role: 'close', created_at: '2026-03-10T18:20:00Z' }),
      order({ side: 'buy', role: 'entry', created_at: '2026-03-10T06:05:00Z' }),
      order({ side: 'sell', role: 'take_profit', updated_at: '2026-03-10T11:40:00Z' }),
    ]
    const markers = toMarkers(fills, '1h', FIRST, LAST)
    expect(markers.map((marker) => (marker.time as number) - LOCAL_OFFSET)).toEqual([
      FIRST + 6 * HOUR,
      FIRST + 11 * HOUR,
      FIRST + 18 * HOUR,
    ])
    expect(markers.map((marker) => marker.shape)).toEqual(['arrowUp', 'arrowDown', 'arrowDown'])
  })
})

const position = (overrides: Partial<Position>): Position => ({
  id: 'p1',
  signal_id: null,
  symbol: 'ARB/USDT:USDT',
  venue_type: 'cex',
  venue: 'okx',
  direction: 'long',
  status: 'closed',
  entry_price: '1.20',
  amount: '100',
  remaining_amount: '0',
  leverage: 1,
  margin_usd: '120',
  stop_price: '1.10',
  tp1_price: '1.30',
  tp2_price: '1.40',
  tp1_filled: false,
  realized_pnl_usd: '12.34',
  fees_usd: '0.10',
  close_reason: 'manual',
  opened_at: '2026-03-10T08:00:00Z',
  closed_at: '2026-03-10T12:00:00Z',
  ...overrides,
})

describe('closedMessage', () => {
  it('reports the net result of a full close with a profit', () => {
    expect(closedMessage(position({}), 1)).toBe(
      'ARB işlemi kapatıldı. Net sonuç: +$12,34 (ücretler dahil).',
    )
  })

  it('reports a loss with a minus sign', () => {
    expect(closedMessage(position({ realized_pnl_usd: '-7.5' }), 1)).toBe(
      'ARB işlemi kapatıldı. Net sonuç: −$7,50 (ücretler dahil).',
    )
  })

  it('reports a break-even close without a sign', () => {
    expect(closedMessage(position({ realized_pnl_usd: '0' }), 1)).toContain('Net sonuç: $0,00 ')
  })

  it('says how much of a still-open position was closed', () => {
    const open = position({ status: 'open', remaining_amount: '75', realized_pnl_usd: '-1.25' })
    expect(closedMessage(open, 0.25)).toBe(
      'ARB işleminin %25 kadarı kapatıldı. Şimdiye kadar gerçekleşen: −$1,25. Kalan kısım için zarar durdur ve kâr al emirleri yeni miktarla kuruldu.',
    )
    expect(closedMessage(open, 0.5)).toContain('%50 kadarı kapatıldı')
  })

  it('goes by the position status, not the requested fraction', () => {
    // A partial request can still close the trade (for example when the rest is below the minimum size).
    expect(closedMessage(position({ status: 'closed' }), 0.5)).toMatch(/^ARB işlemi kapatıldı\./)
    expect(closedMessage(position({ status: 'open' }), 1)).toContain('%100 kadarı kapatıldı')
  })

  it('uses the token part of the market symbol', () => {
    expect(closedMessage(position({ symbol: 'OP/USDT' }), 1)).toMatch(/^OP işlemi/)
    expect(closedMessage(position({ symbol: 'WETH' }), 1)).toMatch(/^WETH işlemi/)
  })
})
