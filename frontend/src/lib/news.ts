// Pure helpers for the live news page: labels, filters and safe links.

import type { NewsDirection, NewsItem, NewsSource } from './api'

/** The 15 coins of Coin İncele, in the same order. */
export const NEWS_COINS = [
  'BTC', 'ETH', 'SOL', 'XRP', 'BNB', 'DOGE', 'ADA', 'TRX',
  'AVAX', 'LINK', 'DOT', 'LTC', 'BCH', 'TON', 'SUI',
] as const

/** "Yalnızca etkili haberler" shows articles scoring at least this much. */
export const IMPACTFUL = 60

export type ImpactLevel = 'low' | 'medium' | 'high'

export function impactLevel(impact: number): ImpactLevel {
  if (impact >= 70) return 'high'
  if (impact >= 40) return 'medium'
  return 'low'
}

const IMPACT_WORD: Record<ImpactLevel, string> = { low: 'Düşük', medium: 'Orta', high: 'Yüksek' }

/** "Yüksek etki · 82", or null when the article is not scored yet. */
export function impactLabel(impact: number | null | undefined): { level: ImpactLevel; text: string } | null {
  if (impact === null || impact === undefined || !Number.isFinite(impact)) return null
  const clamped = Math.max(0, Math.min(100, Math.round(impact)))
  const level = impactLevel(clamped)
  return { level, text: `${IMPACT_WORD[level]} etki · ${clamped}` }
}

const DIRECTION_WORD: Record<NewsDirection, string> = {
  long: 'Yükseliş',
  short: 'Düşüş',
  neutral: 'Nötr',
}

export function newsDirectionLabel(direction: NewsDirection | 'none' | null | undefined): string {
  if (!direction || direction === 'none') return 'Nötr'
  return DIRECTION_WORD[direction] ?? 'Nötr'
}

/** The article link if it is a plain http(s) URL, otherwise null (no javascript: links). */
export function safeUrl(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null
  } catch {
    return null
  }
}

/** The time a reader cares about: when it was published, or when we fetched it. */
export const newsTime = (item: Pick<NewsItem, 'published_at' | 'fetched_at'>): string =>
  item.published_at ?? item.fetched_at

export interface NewsFilter {
  coin: string | null
  impactfulOnly: boolean
  source: string | null
}

export function matchesFilter(item: NewsItem, filter: NewsFilter): boolean {
  if (filter.coin && !item.coins.includes(filter.coin) && item.main_coin !== filter.coin) return false
  if (filter.impactfulOnly && (item.impact ?? -1) < IMPACTFUL) return false
  if (filter.source && item.source !== filter.source) return false
  return true
}

const byTimeDesc = (a: NewsItem, b: NewsItem) => newsTime(b).localeCompare(newsTime(a))

/**
 * Adds or replaces streamed articles: an update for a known id (its analysis landed) replaces
 * it in place, new ones join the list; newest first, never duplicated.
 */
export function mergeNews(current: NewsItem[], incoming: NewsItem[]): NewsItem[] {
  const byId = new Map(current.map((item) => [item.id, item]))
  for (const item of incoming) byId.set(item.id, item)
  return [...byId.values()].sort(byTimeDesc)
}

export type SourceHealth = 'ok' | 'error' | 'off' | 'waiting'

export function sourceHealth(source: NewsSource): { state: SourceHealth; text: string } {
  if (!source.enabled) return { state: 'off', text: 'Kapalı' }
  // The server clears last_error after a successful poll, so a present one is current.
  if (source.last_error) return { state: 'error', text: 'Sorun var' }
  if (!source.last_ok_at) return { state: 'waiting', text: 'Bekleniyor' }
  return { state: 'ok', text: 'Çalışıyor' }
}

/** The server's short error code in words. */
export function sourceProblem(error: string): string {
  if (error === 'HTTP 429') return 'Site çok sık soruldu diyor; bir süre ara verildi (HTTP 429).'
  if (error === 'HTTP 403') return 'Site isteği reddetti; bir süre ara verildi (HTTP 403).'
  if (/^HTTP \d+$/.test(error)) return `Site hata verdi (${error}); yeniden denenecek.`
  if (/Timeout/.test(error)) return 'Site zamanında yanıt vermedi; yeniden denenecek.'
  return `Haber alınamadı (${error}); yeniden denenecek.`
}

export const SOURCE_KIND: Record<NewsSource['kind'], string> = {
  rss: 'RSS',
  binance: 'Binance duyuruları',
  cryptopanic: 'CryptoPanic',
}
