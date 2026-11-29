import { describe, expect, it } from 'vitest'
import type { TrackStats } from './api'
import {
  hitRange,
  hitText,
  returnTone,
  signedPercent,
  baseSymbol,
  confidencePct,
  countdownText,
  decisionStatus,
  environmentOf,
  impactExplanation,
  isExpired,
  thresholdIssues,
  wizardIssues,
  type WizardState,
} from './bot'
import { queryString } from './api'

describe('decisionStatus', () => {
  it('has a Turkish chip for every status', () => {
    const statuses = [
      'executed',
      'awaiting_approval',
      'approved',
      'rejected',
      'expired',
      'blocked',
      'failed',
      'skipped',
    ]
    expect(statuses.map((status) => decisionStatus(status).label)).toEqual([
      'İşlem açıldı',
      'Onay bekliyor',
      'Onaylandı',
      'Reddedildi',
      'Süresi doldu',
      'Engellendi',
      'Hata',
      'Atlandı',
    ])
  })

  it('shows unknown codes as they are, never inherited keys', () => {
    expect(decisionStatus('new_thing')).toEqual({ label: 'new_thing', tone: 'muted' })
    expect(decisionStatus('constructor').label).toBe('constructor')
  })
})

describe('countdownText', () => {
  const now = Date.parse('2026-11-29T10:00:00Z')
  const at = (seconds: number) => new Date(now + seconds * 1000).toISOString()

  it('counts down in seconds, minutes and hours', () => {
    expect(countdownText(at(42), now)).toBe('42 sn kaldı')
    expect(countdownText(at(14 * 60 + 5), now)).toBe('14 dk 05 sn kaldı')
    expect(countdownText(at(2 * 3600 + 7 * 60), now)).toBe('2 sa 7 dk kaldı')
  })

  it('says expired at and after the deadline, nothing without one', () => {
    expect(countdownText(at(0), now)).toBe('Süresi doldu')
    expect(countdownText(at(-30), now)).toBe('Süresi doldu')
    expect(countdownText(null, now)).toBe('')
    expect(countdownText('not a date', now)).toBe('')
    expect(isExpired(at(-1), now)).toBe(true)
    expect(isExpired(at(10), now)).toBe(false)
    expect(isExpired(null, now)).toBe(false)
  })
})

describe('small helpers', () => {
  it('normalises confidence to 0-100', () => {
    expect(confidencePct(72)).toBe(72)
    expect(confidencePct(0.72)).toBe(72)
    expect(confidencePct(130)).toBe(100)
    expect(confidencePct(null)).toBeNull()
  })

  it('takes the base coin from exchange symbols', () => {
    expect(baseSymbol('BTC/USDT:USDT')).toBe('BTC')
    expect(baseSymbol('ETHUSDT')).toBe('ETH')
    expect(baseSymbol('SOL')).toBe('SOL')
  })

  it('explains the impact slider', () => {
    expect(impactExplanation(70)).toContain('etki puanı 70 ve üzerindeki')
    expect(impactExplanation(150)).toContain('100')
  })

  it('reads the environment of the active key', () => {
    expect(environmentOf([])).toBe('none')
    expect(environmentOf([{ is_active: false, environment: 'live' }])).toBe('none')
    expect(environmentOf([{ is_active: true }])).toBe('testnet')
    expect(environmentOf([{ is_active: true, environment: 'live' }])).toBe('live')
  })

  it('builds query strings from defined values only', () => {
    expect(queryString({ coin: 'BTC', limit: 50, min_impact: undefined, before: '' })).toBe(
      '?coin=BTC&limit=50',
    )
    expect(queryString({})).toBe('')
    expect(queryString({ before: '2026-11-29T10:00:00+00:00' })).toBe(
      '?before=2026-11-29T10%3A00%3A00%2B00%3A00',
    )
  })
})

describe('thresholdIssues', () => {
  it('accepts sensible limits', () => {
    expect(thresholdIssues({ margin: '100', leverage: '3' })).toEqual([])
    expect(thresholdIssues({ margin: '50,5', leverage: '5' })).toEqual([])
  })

  it('rejects empty, zero and out-of-range values', () => {
    expect(thresholdIssues({ margin: '', leverage: '3' })).toHaveLength(1)
    expect(thresholdIssues({ margin: '0', leverage: '3' })).toHaveLength(1)
    expect(thresholdIssues({ margin: '100', leverage: '6' })).toHaveLength(1)
    expect(thresholdIssues({ margin: '-1', leverage: '0' })).toHaveLength(2)
  })
})

describe('wizardIssues', () => {
  const key = 'a'.repeat(64)
  const secret = 'b'.repeat(64)
  const state = (patch: Partial<WizardState> = {}): WizardState => ({
    environment: 'testnet',
    liveAllowed: false,
    futuresEnabled: true,
    withdrawalsOff: true,
    ipRestricted: false,
    apiKey: key,
    apiSecret: secret,
    ...patch,
  })

  it('needs an environment, and live only when the server allows it', () => {
    expect(wizardIssues('environment', state())).toEqual([])
    expect(wizardIssues('environment', state({ environment: null }))).toHaveLength(1)
    expect(wizardIssues('environment', state({ environment: 'live' }))).toHaveLength(1)
    expect(wizardIssues('environment', state({ environment: 'live', liveAllowed: true }))).toEqual([])
  })

  it('asks for futures on, withdrawals off and an IP limit on live', () => {
    expect(wizardIssues('prepare', state())).toEqual([])
    expect(wizardIssues('prepare', state({ futuresEnabled: false, withdrawalsOff: false }))).toHaveLength(2)
    expect(wizardIssues('prepare', state({ environment: 'live', liveAllowed: true }))).toHaveLength(1)
    expect(
      wizardIssues('prepare', state({ environment: 'live', liveAllowed: true, ipRestricted: true })),
    ).toEqual([])
  })

  it('checks the shape of the key and secret', () => {
    expect(wizardIssues('keys', state())).toEqual([])
    expect(wizardIssues('keys', state({ apiKey: '', apiSecret: '' }))).toHaveLength(2)
    expect(wizardIssues('keys', state({ apiKey: 'has space in it 12345' }))).toHaveLength(1)
    expect(wizardIssues('keys', state({ apiSecret: key }))).toEqual(['API Key ile Secret Key aynı olamaz.'])
    expect(wizardIssues('keys', state({ apiKey: `  ${key}  ` }))).toEqual([])
  })

  it('has nothing to block on the last step', () => {
    expect(wizardIssues('test', state({ apiKey: '', apiSecret: '' }))).toEqual([])
  })
})

const trackStats = (fields: Partial<TrackStats> = {}): TrackStats => ({
  count: 20,
  hits: 11,
  hit_rate: 0.55,
  hit_low: 0.34,
  hit_high: 0.74,
  avg_return: 0.0021,
  always_long_return: -0.001,
  ...fields,
})

describe('track record helpers', () => {
  it('signs returns and keeps zero plain', () => {
    expect(signedPercent(0.0123)).toBe('+%1,2')
    expect(signedPercent(-0.004)).toBe('−%0,4')
    expect(signedPercent(0.00001)).toBe('%0,0')
    expect(signedPercent(null)).toBe('—')
    expect(signedPercent(Number.NaN)).toBe('—')
  })

  it('shows the hit rate with its count', () => {
    expect(hitText(trackStats())).toBe('%55 · 11/20')
    expect(hitText(trackStats({ count: 0, hits: 0, hit_rate: null }))).toBe('—')
  })

  it('explains the likely range in words', () => {
    expect(hitRange(trackStats())).toBe('Gerçek oran büyük olasılıkla %34 ile %74 arasında')
    expect(hitRange(trackStats({ count: 0, hit_low: null, hit_high: null }))).toBe('')
  })

  it('colours returns by sign', () => {
    expect(returnTone(0.01)).toBe('up')
    expect(returnTone(-0.01)).toBe('down')
    expect(returnTone(0)).toBe('muted')
    expect(returnTone(null)).toBe('muted')
  })
})
