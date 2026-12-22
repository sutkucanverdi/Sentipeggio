import { describe, expect, it } from 'vitest'
import type { NewsItem, NewsSource } from './api'
import {
  NEWS_COINS,
  impactLabel,
  matchesFilter,
  mergeNews,
  newsDirectionLabel,
  safeUrl,
  sourceHealth,
} from './news'

const item = (patch: Partial<NewsItem> = {}): NewsItem => ({
  id: '1',
  source: 'CoinDesk',
  title: 'Başlık',
  url: 'https://example.com/a',
  summary: '',
  published_at: '2026-11-29T10:00:00Z',
  fetched_at: '2026-11-29T10:01:00Z',
  coins: ['BTC'],
  analyzed: true,
  read_by_ai: true,
  impact: 72,
  direction: 'long',
  main_coin: 'BTC',
  summary_tr: 'Özet',
  ...patch,
})

describe('impactLabel', () => {
  it('names the level and keeps the number', () => {
    expect(impactLabel(12)).toEqual({ level: 'low', text: 'Düşük etki · 12' })
    expect(impactLabel(40)).toEqual({ level: 'medium', text: 'Orta etki · 40' })
    expect(impactLabel(69)?.level).toBe('medium')
    expect(impactLabel(70)).toEqual({ level: 'high', text: 'Yüksek etki · 70' })
  })

  it('returns null before analysis and clamps odd values', () => {
    expect(impactLabel(null)).toBeNull()
    expect(impactLabel(Number.NaN)).toBeNull()
    expect(impactLabel(140)?.text).toBe('Yüksek etki · 100')
  })
})

describe('newsDirectionLabel', () => {
  it('speaks plain Turkish', () => {
    expect(newsDirectionLabel('long')).toBe('Yükseliş')
    expect(newsDirectionLabel('short')).toBe('Düşüş')
    expect(newsDirectionLabel('neutral')).toBe('Nötr')
    expect(newsDirectionLabel(null)).toBe('Nötr')
    expect(newsDirectionLabel('none')).toBe('Nötr')
  })
})

describe('safeUrl', () => {
  it('allows only http and https links', () => {
    expect(safeUrl('https://example.com/x')).toBe('https://example.com/x')
    expect(safeUrl('http://example.com')).toBe('http://example.com/')
    expect(safeUrl('javascript:alert(1)')).toBeNull()
    expect(safeUrl('data:text/html,hi')).toBeNull()
    expect(safeUrl('/relative')).toBeNull()
    expect(safeUrl(null)).toBeNull()
  })
})

describe('matchesFilter', () => {
  const none = { coin: null, impactfulOnly: false, source: null }
  it('filters by coin, impact and source', () => {
    expect(matchesFilter(item(), none)).toBe(true)
    expect(matchesFilter(item(), { ...none, coin: 'ETH' })).toBe(false)
    expect(matchesFilter(item({ coins: [], main_coin: 'ETH' }), { ...none, coin: 'ETH' })).toBe(true)
    expect(matchesFilter(item({ impact: 59 }), { ...none, impactfulOnly: true })).toBe(false)
    expect(matchesFilter(item({ impact: 60 }), { ...none, impactfulOnly: true })).toBe(true)
    expect(matchesFilter(item({ impact: null }), { ...none, impactfulOnly: true })).toBe(false)
    expect(matchesFilter(item(), { ...none, source: 'Cointelegraph' })).toBe(false)
  })
})

describe('mergeNews', () => {
  it('replaces updated articles in place and keeps newest first', () => {
    const older = item({ id: 'a', published_at: '2026-11-29T09:00:00Z', analyzed: false, impact: null })
    const newer = item({ id: 'b', published_at: '2026-11-29T11:00:00Z' })
    const merged = mergeNews([older], [newer, { ...older, analyzed: true, impact: 80 }])
    expect(merged.map((row) => row.id)).toEqual(['b', 'a'])
    expect(merged[1]?.impact).toBe(80)
  })

  it('falls back to the fetch time when there is no publish time', () => {
    const undated = item({ id: 'c', published_at: null, fetched_at: '2026-11-29T12:00:00Z' })
    expect(mergeNews([item()], [undated])[0]?.id).toBe('c')
  })
})

describe('sourceHealth', () => {
  const base: NewsSource = {
    name: 'x',
    kind: 'rss',
    enabled: true,
    last_ok_at: '2026-11-29T10:00:00Z',
    last_error: null,
    items_24h: 4,
  }
  it('reports working, failing, off and waiting sources', () => {
    expect(sourceHealth(base).state).toBe('ok')
    expect(sourceHealth({ ...base, last_error: 'timeout' }).state).toBe('error')
    expect(sourceHealth({ ...base, enabled: false }).state).toBe('off')
    expect(sourceHealth({ ...base, last_ok_at: null }).state).toBe('waiting')
  })
})

it('lists the 15 Coin İncele coins', () => {
  expect(NEWS_COINS).toHaveLength(15)
  expect(new Set(NEWS_COINS).size).toBe(15)
})
