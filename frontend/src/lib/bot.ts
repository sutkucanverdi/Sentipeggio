// Pure helpers for Otomatik Pilot and the Binance connection wizard.

import type {
  ApprovalMode,
  BotDecision,
  DecisionStatus,
  KeyEnvironment,
  TrackHorizon,
  TrackRecord,
  TrackStats,
} from './api'
import { percent } from './format'

export type Tone = 'up' | 'down' | 'info' | 'warn' | 'muted'

export const DECISION_STATUS: Record<DecisionStatus, { label: string; tone: Tone }> = {
  executed: { label: 'İşlem açıldı', tone: 'up' },
  awaiting_approval: { label: 'Onay bekliyor', tone: 'warn' },
  approved: { label: 'Onaylandı', tone: 'info' },
  rejected: { label: 'Reddedildi', tone: 'down' },
  expired: { label: 'Süresi doldu', tone: 'muted' },
  blocked: { label: 'Engellendi', tone: 'down' },
  failed: { label: 'Hata', tone: 'down' },
  skipped: { label: 'Atlandı', tone: 'muted' },
}

export function decisionStatus(status: string): { label: string; tone: Tone } {
  return Object.hasOwn(DECISION_STATUS, status)
    ? DECISION_STATUS[status as DecisionStatus]
    : { label: status || 'Bilinmiyor', tone: 'muted' }
}

/** "12 dk 05 sn kaldı" until the approval runs out; "Süresi doldu" afterwards. */
export function countdownText(expiresAt: string | null | undefined, now = Date.now()): string {
  if (!expiresAt) return ''
  const end = new Date(expiresAt).getTime()
  if (Number.isNaN(end)) return ''
  const seconds = Math.floor((end - now) / 1000)
  if (seconds <= 0) return 'Süresi doldu'
  if (seconds < 60) return `${seconds} sn kaldı`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} dk ${String(seconds % 60).padStart(2, '0')} sn kaldı`
  const hours = Math.floor(minutes / 60)
  return `${hours} sa ${minutes % 60} dk kaldı`
}

export const isExpired = (expiresAt: string | null | undefined, now = Date.now()) =>
  Boolean(expiresAt) && new Date(expiresAt as string).getTime() <= now

export function decisionDirection(direction: BotDecision['direction']): string {
  if (direction === 'long') return 'Yükseliş (long)'
  if (direction === 'short') return 'Düşüş (short)'
  return 'İşlem yok'
}

/** Confidence comes as 0-100; a 0-1 ratio from an older server is scaled up. */
export function confidencePct(value: number | null | undefined): number | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null
  const scaled = value > 0 && value <= 1 ? value * 100 : value
  return Math.max(0, Math.min(100, Math.round(scaled)))
}

/** "BTC" from "BTC/USDT:USDT", "BTCUSDT" or "BTC". */
export function baseSymbol(symbol: string): string {
  const head = symbol.split(/[/:]/)[0] ?? symbol
  return head.length > 4 && head.endsWith('USDT') ? head.slice(0, -4) : head
}

export const APPROVAL_MODES: { key: ApprovalMode; title: string; text: string }[] = [
  {
    key: 'auto',
    title: 'Tam otomatik',
    text: 'Bot uygun bir haber bulunca size sormadan işlemi açar. Limitleriniz yine geçerlidir.',
  },
  {
    key: 'always',
    title: 'Her işlemi bana sor',
    text: 'Bot her işlemi önce size gösterir. Siz onaylamadan hiçbir işlem açılmaz.',
  },
  {
    key: 'threshold',
    title: 'Yalnızca büyük işlemlerde sor',
    text: 'Küçük işlemleri bot kendisi açar; teminat ya da kaldıraç sınırınızı aşınca size sorar.',
  },
]

/** One sentence about what the minimum impact slider means. */
export function impactExplanation(minImpact: number): string {
  const value = Math.max(0, Math.min(100, Math.round(minImpact)))
  const mood =
    value >= 80
      ? 'Yalnızca çok güçlü haberler; işlem seyrek açılır.'
      : value >= 60
        ? 'Güçlü haberler; dengeli bir seçim.'
        : value >= 40
          ? 'Orta etkili haberler de dahil; daha sık ama daha zayıf işlemler.'
          : 'Neredeyse her haber; gürültüye çok açık, önerilmez.'
  return `Yapay zekânın etki puanı ${value} ve üzerindeki haberlerde bot işlem düşünür. ${mood}`
}

export interface ApprovalThresholds {
  margin: string
  leverage: string
}

/** Turkish problems with the "ask on big trades" inputs; empty when they can be saved. */
export function thresholdIssues(values: ApprovalThresholds, maxLeverage = 5): string[] {
  const issues: string[] = []
  const margin = Number(values.margin.replace(',', '.'))
  if (!values.margin.trim() || !Number.isFinite(margin) || margin <= 0) {
    issues.push('Teminat sınırı sıfırdan büyük bir dolar tutarı olmalı.')
  }
  const leverage = Number(values.leverage)
  if (!Number.isInteger(leverage) || leverage < 1 || leverage > maxLeverage) {
    issues.push(`Kaldıraç sınırı 1 ile ${maxLeverage} arasında tam sayı olmalı.`)
  }
  return issues
}

// Binance connection wizard ---------------------------------------------------------------

export type WizardStep = 'environment' | 'prepare' | 'keys' | 'test'
export const WIZARD_STEPS: WizardStep[] = ['environment', 'prepare', 'keys', 'test']

export interface WizardState {
  environment: KeyEnvironment | null
  liveAllowed: boolean
  futuresEnabled: boolean
  withdrawalsOff: boolean
  ipRestricted: boolean
  apiKey: string
  apiSecret: string
}

const KEY_SHAPE = /^[A-Za-z0-9]{16,128}$/

/** What still blocks leaving `step`; an empty list means the user may continue. */
export function wizardIssues(step: WizardStep, state: WizardState): string[] {
  const issues: string[] = []
  if (step === 'environment') {
    if (!state.environment) issues.push('Önce hesap türünü seçin.')
    else if (state.environment === 'live' && !state.liveAllowed) {
      issues.push('Gerçek hesap bağlantısı bu sunucuda kapalı. Önce test hesabıyla başlayın.')
    }
  }
  if (step === 'prepare') {
    if (!state.futuresEnabled) issues.push('API anahtarında vadeli işlem (Futures) izni açık olmalı.')
    if (!state.withdrawalsOff) issues.push('Para çekme (Withdrawals) izni kapalı olmalı.')
    if (state.environment === 'live' && !state.ipRestricted) {
      issues.push('Gerçek hesapta anahtara IP kısıtlaması ekleyin.')
    }
  }
  if (step === 'keys') {
    const key = state.apiKey.trim()
    const secret = state.apiSecret.trim()
    if (!key) issues.push('API Key alanı boş.')
    else if (!KEY_SHAPE.test(key)) issues.push('API Key yalnızca harf ve rakamlardan oluşmalı (boşluksuz).')
    if (!secret) issues.push('Secret Key alanı boş.')
    else if (!KEY_SHAPE.test(secret)) {
      issues.push('Secret Key yalnızca harf ve rakamlardan oluşmalı (boşluksuz).')
    }
    if (key && secret && key === secret) issues.push('API Key ile Secret Key aynı olamaz.')
  }
  return issues
}

export const ENVIRONMENT_BADGE: Record<KeyEnvironment | 'none', { label: string; tone: Tone }> = {
  testnet: { label: 'Test hesabı · sanal para', tone: 'warn' },
  live: { label: 'Canlı hesap · gerçek para', tone: 'down' },
  none: { label: 'Borsa bağlı değil', tone: 'muted' },
}

/** The environment orders go to: the first active key's, "none" without an active key. */
export function environmentOf(
  keys: { is_active: boolean; environment?: KeyEnvironment }[],
): KeyEnvironment | 'none' {
  const active = keys.find((key) => key.is_active)
  if (!active) return 'none'
  return active.environment ?? 'testnet'
}

// Track record ---------------------------------------------------------------------------

export const TRACK_HORIZONS: { key: TrackHorizon; label: string }[] = [
  { key: '1h', label: '1 saat' },
  { key: '4h', label: '4 saat' },
  { key: '24h', label: '24 saat' },
]

export const VERDICT_TONE: Record<TrackRecord['verdict_level'], Tone> = {
  waiting: 'info',
  no_edge: 'warn',
  edge: 'up',
}

/** "+%1,2" / "−%0,4" / "—": a return or a price move as a signed percentage. */
export function signedPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  const text = percent(Math.abs(value))
  if (text === '%0,0') return text
  return `${value >= 0 ? '+' : '−'}${text}`
}

/** "%55 · 11/20" for a hit rate, or "—" with no result yet. */
export function hitText(stats: TrackStats): string {
  if (!stats.count || stats.hit_rate === null) return '—'
  return `${percent(stats.hit_rate, 0)} · ${stats.hits}/${stats.count}`
}

/** "%35 ile %75 arası": the 95% range of the hit rate, for a tooltip. */
export function hitRange(stats: TrackStats): string {
  if (!stats.count || stats.hit_low === null || stats.hit_high === null) return ''
  return `Gerçek oran büyük olasılıkla ${percent(stats.hit_low, 0)} ile ${percent(stats.hit_high, 0)} arasında`
}

/** The tone for a return: green above zero, red below, grey without one. */
export function returnTone(value: number | null | undefined): Tone {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'muted'
  return value > 0 ? 'up' : value < 0 ? 'down' : 'muted'
}
