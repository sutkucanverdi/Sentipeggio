import { describe, expect, it } from 'vitest'
import { LIVE_STREAM_URL, mergeLive, parseMiniTicker, streamUrl, tickAge } from './livePrices'

describe('mergeLive', () => {
  const bar = { time: 3600, open: 100, high: 105, low: 99, close: 102 }

  it('stretches the current candle within its hour', () => {
    expect(mergeLive(bar, 107, 3600 + 1800, 3600)).toEqual({ ...bar, high: 107, close: 107 })
    expect(mergeLive(bar, 98, 3600 + 10, 3600)).toEqual({ ...bar, low: 98, close: 98 })
  })

  it('starts a new candle from the last close in the next hour', () => {
    expect(mergeLive(bar, 101, 7200 + 5, 3600)).toEqual({
      time: 7200,
      open: 102,
      high: 102,
      low: 101,
      close: 101,
    })
  })

  it('never moves back to an older candle', () => {
    expect(mergeLive(bar, 103, 100, 3600)).toEqual({ ...bar, close: 103 })
  })
})

describe('streamUrl', () => {
  it('asks for one mini ticker per coin, deduplicated and sorted', () => {
    expect(streamUrl(['eth', 'BTC', 'ETH'])).toBe(
      `${LIVE_STREAM_URL}?streams=btcusdt@miniTicker/ethusdt@miniTicker`,
    )
  })

  it('skips anything that is not a plain ticker', () => {
    expect(streamUrl(['BTC', 'x', 'btc/usdt', '../etc'])).toBe(
      `${LIVE_STREAM_URL}?streams=btcusdt@miniTicker`,
    )
    expect(streamUrl([])).toBeNull()
  })
})

const message = (data: Record<string, unknown>) => JSON.stringify({ stream: 'x', data })

describe('parseMiniTicker', () => {
  it('reads the price and the 24-hour change', () => {
    const parsed = parseMiniTicker(
      message({ e: '24hrMiniTicker', E: 1_700_000_000_000, s: 'BTCUSDT', c: '60600.50', o: '60000' }),
    )
    expect(parsed?.[0]).toBe('BTC')
    expect(parsed?.[1].price).toBe(60600.5)
    expect(parsed?.[1].change24h).toBeCloseTo(0.010008, 6)
    expect(parsed?.[1].at).toBe(1_700_000_000_000)
  })

  it('leaves the change empty without an open price', () => {
    const parsed = parseMiniTicker(message({ e: '24hrMiniTicker', E: 1, s: 'SOLUSDT', c: '72.6', o: '0' }))
    expect(parsed?.[1].change24h).toBeNull()
  })

  it('ignores other events, other quotes and broken prices', () => {
    expect(parseMiniTicker(message({ e: 'trade', s: 'BTCUSDT', c: '1' }))).toBeNull()
    expect(parseMiniTicker(message({ e: '24hrMiniTicker', s: 'BTCEUR', c: '1' }))).toBeNull()
    expect(parseMiniTicker(message({ e: '24hrMiniTicker', s: 'BTCUSDT', c: 'abc' }))).toBeNull()
    expect(parseMiniTicker(message({ e: '24hrMiniTicker', s: 'BTCUSDT', c: '-5' }))).toBeNull()
    expect(parseMiniTicker('not json')).toBeNull()
    expect(parseMiniTicker(null)).toBeNull()
  })
})

describe('tickAge', () => {
  it('says how old a tick is in plain Turkish', () => {
    expect(tickAge(10_000, 10_900)).toBe('az önce')
    expect(tickAge(10_000, 22_000)).toBe('12 sn önce')
    expect(tickAge(0, 190_000)).toBe('3 dk önce')
    expect(tickAge(20_000, 10_000)).toBe('az önce')
  })
})
