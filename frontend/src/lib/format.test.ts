import { describe, expect, it } from 'vitest'
import {
  amount,
  CHAINS,
  closeReason,
  compactUsd,
  dateTime,
  eventLabel,
  explain,
  percent,
  plainSummary,
  price,
  relativeTime,
  sentimentWord,
  shortDate,
  signedUsd,
  usd,
} from './format'

const DASH = '—'
const MINUS = '−' // U+2212, the typographic minus the panel uses for losses

describe('usd', () => {
  it('uses Turkish separators and two decimals', () => {
    expect(usd(1234.5)).toBe('$1.234,50')
    expect(usd('1234567.891')).toBe('$1.234.567,89')
    expect(usd(0)).toBe('$0,00')
  })

  it('honours the digits argument', () => {
    expect(usd(1234.5678, 0)).toBe('$1.235')
    expect(usd(0.123456, 4)).toBe('$0,1235')
  })

  it('shows a dash for missing or unparseable values', () => {
    expect(usd(null)).toBe(DASH)
    expect(usd(undefined)).toBe(DASH)
    expect(usd('')).toBe(DASH)
    expect(usd('abc')).toBe(DASH)
    expect(usd(Number.NaN)).toBe(DASH)
    expect(usd(Number.POSITIVE_INFINITY)).toBe(DASH)
  })

  it('keeps the sign of a negative amount', () => {
    expect(usd(-12.3)).toBe('$-12,30')
  })
})

describe('signedUsd', () => {
  it('marks gains with a plus and losses with a minus', () => {
    expect(signedUsd(12.34)).toBe('+$12,34')
    expect(signedUsd(-12.34)).toBe(`${MINUS}$12,34`)
    expect(signedUsd('-1234.5')).toBe(`${MINUS}$1.234,50`)
    expect(signedUsd('1234.5')).toBe('+$1.234,50')
  })

  it('shows zero without a sign', () => {
    expect(signedUsd(0)).toBe('$0,00')
    expect(signedUsd('0.00000000')).toBe('$0,00')
    expect(signedUsd(-0)).toBe('$0,00')
  })

  it('does not put a sign on an amount that rounds to zero', () => {
    expect(signedUsd(-0.001)).toBe('$0,00')
    expect(signedUsd(0.004)).toBe('$0,00')
    expect(signedUsd('-0.0049')).toBe('$0,00')
  })

  it('keeps the sign on the smallest amount that is still visible', () => {
    expect(signedUsd(-0.01)).toBe(`${MINUS}$0,01`)
    expect(signedUsd(0.006)).toBe('+$0,01')
  })

  it('shows a dash instead of $NaN', () => {
    expect(signedUsd('abc')).toBe(DASH)
    expect(signedUsd(Number.NaN)).toBe(DASH)
    expect(signedUsd(null)).toBe(DASH)
    expect(signedUsd(undefined)).toBe(DASH)
  })
})

describe('compactUsd', () => {
  // Intl puts a no-break space before the unit.
  const compact = (value: string | number) => compactUsd(value).replace(/ /g, ' ')

  it('abbreviates large amounts the Turkish way', () => {
    expect(compact(999)).toBe('$999')
    expect(compact(1500)).toBe('$1,5 B')
    expect(compact('1234567')).toBe('$1,2 Mn')
    expect(compact(2.5e9)).toBe('$2,5 Mr')
  })

  it('shows a dash for missing values', () => {
    expect(compactUsd(null)).toBe(DASH)
    expect(compactUsd(undefined)).toBe(DASH)
    expect(compactUsd('n/a')).toBe(DASH)
  })
})

describe('price', () => {
  it('uses two decimals from 100 upwards and four below', () => {
    expect(price(64123.456)).toBe('64.123,46')
    expect(price(100)).toBe('100,00')
    expect(price(99.99994)).toBe('99,9999')
    expect(price('1.5')).toBe('1,5000')
    expect(price(0.5)).toBe('0,5000')
    expect(price(0.1234)).toBe('0,1234')
  })

  it('keeps very small prices readable instead of collapsing them to zero', () => {
    expect(price(0.00001234)).toBe('0,00001234')
    expect(price('0.000012345678')).toBe('0,00001235')
    expect(price(0.05)).toBe('0,0500')
    expect(price(0.012345)).toBe('0,01235')
    expect(price(1e-9)).toBe('0,000000001')
  })

  it('formats zero and missing values', () => {
    expect(price(0)).toBe('0,0000')
    expect(price(null)).toBe(DASH)
    expect(price(undefined)).toBe(DASH)
    expect(price('')).toBe(DASH)
    expect(price('abc')).toBe(DASH)
  })

  it('chooses decimals by magnitude for negative numbers too', () => {
    expect(price(-250.5)).toBe('-250,50')
    expect(price(-0.5)).toBe('-0,5000')
  })
})

describe('amount', () => {
  it('uses three decimals', () => {
    expect(amount('1.23456')).toBe('1,235')
    expect(amount(1000)).toBe('1.000,000')
    expect(amount(0)).toBe('0,000')
  })

  it('shows a dash for an unparseable amount', () => {
    expect(amount('abc')).toBe(DASH)
  })
})

describe('percent', () => {
  it('turns a ratio into a Turkish percentage', () => {
    expect(percent(0.0625)).toBe('%6,3')
    expect(percent('0.5')).toBe('%50,0')
    expect(percent(1)).toBe('%100,0')
    expect(percent(0.02, 2)).toBe('%2,00')
    expect(percent(0.123456, 0)).toBe('%12')
  })

  it('keeps the sign of a negative ratio', () => {
    expect(percent(-0.0525)).toBe('%-5,3')
    expect(percent('-0.02', 2)).toBe('%-2,00')
  })

  it('never prints a negative zero', () => {
    expect(percent(-0.0001)).toBe('%0,0')
    expect(percent(-0)).toBe('%0,0')
    expect(percent(0)).toBe('%0,0')
  })

  it('shows a dash for missing values', () => {
    expect(percent(null)).toBe(DASH)
    expect(percent(undefined)).toBe(DASH)
    expect(percent('abc')).toBe(DASH)
  })
})

describe('relativeTime', () => {
  const now = Date.parse('2026-03-10T12:00:00Z')
  const ago = (ms: number) => new Date(now - ms).toISOString()
  const MIN = 60_000
  const HOUR = 60 * MIN

  it('says "şimdi" for the last half minute and for timestamps in the future', () => {
    expect(relativeTime(ago(0), now)).toBe('şimdi')
    expect(relativeTime(ago(29_000), now)).toBe('şimdi')
    expect(relativeTime(ago(-5 * MIN), now)).toBe('şimdi')
  })

  it('counts minutes, hours and days', () => {
    expect(relativeTime(ago(MIN), now)).toBe('1 dk önce')
    expect(relativeTime(ago(59 * MIN), now)).toBe('59 dk önce')
    expect(relativeTime(ago(60 * MIN), now)).toBe('1 sa önce')
    expect(relativeTime(ago(23 * HOUR), now)).toBe('23 sa önce')
    expect(relativeTime(ago(24 * HOUR), now)).toBe('1 gün önce')
    expect(relativeTime(ago(72 * HOUR), now)).toBe('3 gün önce')
  })

  it('shows a dash for an invalid date', () => {
    expect(relativeTime('not a date', now)).toBe(DASH)
  })
})

describe('dateTime and shortDate', () => {
  // Built from local parts, so the expectation holds in any timezone.
  const iso = new Date(2026, 0, 5, 14, 30).toISOString()

  it('formats in Turkish', () => {
    expect(dateTime(iso)).toBe('05 Oca 14:30')
    expect(shortDate(iso)).toBe('05 Oca')
    expect(shortDate(new Date(2026, 11, 25, 9, 5).toISOString())).toBe('25 Ara')
  })

  it('shows a dash instead of throwing on an invalid date', () => {
    expect(dateTime('not a date')).toBe(DASH)
    expect(shortDate('')).toBe(DASH)
    expect(dateTime(null as unknown as string)).toBe(DASH)
  })
})

describe('explain', () => {
  it('maps backend codes to Turkish sentences', () => {
    expect(explain('kill_switch')).toBe(
      'Acil durum anahtarı açık; yeni işlem açılamaz. Bot Ayarları sayfasından serbest bırakın.',
    )
    expect(explain('daily_loss_limit')).toBe('Günlük zarar limitine ulaşıldı; bugün yeni işlem açılmaz.')
    expect(explain('no_equity')).toBe('Borsa hesabınızda kullanılabilir bakiye yok.')
    expect(explain('entry did not fill')).toBe('Emir gerçekleşmedi; işlem açılmadı.')
    expect(explain('withdraw_enabled')).toContain('para çekme yetkisi açık')
  })

  it('never tells the user a failed trade went through', () => {
    for (const code of ['order_book_empty', 'entry did not fill', 'size_too_small', 'no_market', 'max_positions']) {
      expect(explain(code)).not.toMatch(/işlem açıldı|başarı/i)
    }
  })

  it('prefers a known code over the fallback', () => {
    expect(explain('position_closed', 'başka')).toBe('Bu işlem zaten kapanmış.')
  })

  it('uses the fallback for an unknown code, or the raw code when there is none', () => {
    expect(explain('something_new', 'İşlem açılmadı.')).toBe('İşlem açılmadı.')
    expect(explain('something_new')).toBe('something_new')
  })

  it('returns the fallback for empty input', () => {
    expect(explain(null)).toBe('')
    expect(explain(undefined, 'yok')).toBe('yok')
    expect(explain('', 'yok')).toBe('yok')
  })

  it('does not resolve codes that collide with Object.prototype members', () => {
    expect(explain('constructor')).toBe('constructor')
    expect(explain('toString', 'bilinmiyor')).toBe('bilinmiyor')
    expect(explain('__proto__')).toBe('__proto__')
  })
})

describe('closeReason', () => {
  it('maps every known close reason', () => {
    expect(closeReason('stop_loss')).toBe('Stop')
    expect(closeReason('take_profit')).toBe('Kâr al')
    expect(closeReason('kill_switch')).toBe('Acil kapatma')
    expect(closeReason('manual')).toBe('Elle kapatıldı')
  })

  it('passes unknown reasons through and shows a dash for none', () => {
    expect(closeReason('liquidation')).toBe('liquidation')
    expect(closeReason('constructor')).toBe('constructor')
    expect(closeReason(null)).toBe(DASH)
    expect(closeReason('')).toBe(DASH)
  })
})

describe('label maps', () => {
  it('names the event types and test chains', () => {
    expect(eventLabel.token_unlock).toBe('Kilit açılımı')
    expect(eventLabel.whale_transfer).toBe('Balina transferi')
    expect(eventLabel.unknown_kind).toBeUndefined()
    expect(CHAINS[421614]).toBe('Arbitrum Sepolia')
    expect(CHAINS[1]).toBeUndefined()
  })
})

describe('sentimentWord', () => {
  it('uses ±30 as the inclusive thresholds', () => {
    expect(sentimentWord(100)).toBe('olumlu buluyor')
    expect(sentimentWord(30)).toBe('olumlu buluyor')
    expect(sentimentWord(29)).toBe('nötr buluyor')
    expect(sentimentWord(0)).toBe('nötr buluyor')
    expect(sentimentWord(-29)).toBe('nötr buluyor')
    expect(sentimentWord(-30)).toBe('olumsuz buluyor')
    expect(sentimentWord(-100)).toBe('olumsuz buluyor')
  })

  it('says so when the AI has not commented yet', () => {
    expect(sentimentWord(null)).toBe('henüz yorumlamadı')
  })
})

describe('plainSummary', () => {
  const signal = (overrides: Partial<Parameters<typeof plainSummary>[0]>) => ({
    direction: 'long' as const,
    status: 'awaiting_confirmation',
    llm_sentiment: 60,
    price_move: null,
    rejection_reason: null,
    ...overrides,
  })

  it('says the AI is still working on a fresh directional event', () => {
    expect(plainSummary(signal({ status: 'detected', llm_sentiment: null }))).toBe(
      'Yeni olay: yapay zekâ proje belgelerini inceliyor, birazdan karar verecek.',
    )
    expect(plainSummary(signal({ status: 'detected', direction: 'short' }))).toMatch(/^Yeni olay/)
  })

  it('says no trade will open for an informational event, whatever its status', () => {
    const info = 'Bilgi amaçlı bir olay; bunun için işlem açılmaz.'
    expect(plainSummary(signal({ direction: 'neutral', status: 'detected' }))).toBe(info)
    expect(plainSummary(signal({ direction: 'neutral', status: 'executed' }))).toBe(info)
    expect(plainSummary(signal({ direction: 'neutral', status: 'confirmed' }))).toBe(info)
  })

  it('describes a long that waits for confirmation, with the move so far', () => {
    expect(plainSummary(signal({ price_move: '0.0123' }))).toBe(
      'Yapay zekâ bu olayı olumlu buluyor. Fiyat %2 yükselirse bot yükseliş (long) işlemi açacak. Şu ana kadar %1,2 hareket etti.',
    )
  })

  it('describes a short that waits for confirmation', () => {
    expect(plainSummary(signal({ direction: 'short', llm_sentiment: -70, price_move: '0.015' }))).toBe(
      'Yapay zekâ bu olayı olumsuz buluyor. Fiyat %2 düşerse bot düşüş (short) işlemi açacak. Şu ana kadar %1,5 hareket etti.',
    )
  })

  it('reports no progress when the move is missing, against the signal or unparseable', () => {
    expect(plainSummary(signal({ price_move: null }))).toContain('Şu ana kadar %0,0 hareket etti.')
    expect(plainSummary(signal({ price_move: '-0.031' }))).toContain('Şu ana kadar %0,0 hareket etti.')
    expect(plainSummary(signal({ price_move: 'abc' }))).toContain('Şu ana kadar %0,0 hareket etti.')
  })

  it('does not claim a trade was opened when the signal is only confirmed', () => {
    const text = plainSummary(signal({ status: 'confirmed' }))
    expect(text).toBe(
      'Yapay zekâ bu olayı olumlu buluyor. Fiyat onayı geldi. Otomatik işlem kapalıysa ya da puan eşiğinizin altındaysa emir açılmaz.',
    )
    expect(text).not.toContain('işlemi açtı')
  })

  it('names the side of an executed trade', () => {
    expect(plainSummary(signal({ status: 'executed' }))).toBe(
      'Yapay zekâ bu olayı olumlu buluyor. Fiyat onayı geldi ve bot yükseliş (long) işlemi açtı.',
    )
    expect(plainSummary(signal({ status: 'executed', direction: 'short', llm_sentiment: -40 }))).toBe(
      'Yapay zekâ bu olayı olumsuz buluyor. Fiyat onayı geldi ve bot düşüş (short) işlemi açtı.',
    )
  })

  it('explains a rejection with exactly one closing full stop', () => {
    expect(plainSummary(signal({ status: 'rejected', rejection_reason: 'hallucinated citation' }))).toBe(
      'Bot bu sinyali eledi: AI, kendisine verilmeyen bir kaynağa atıf yaptı.',
    )
    expect(plainSummary(signal({ status: 'rejected', rejection_reason: 'daily_loss_limit' }))).toBe(
      'Bot bu sinyali eledi: Günlük zarar limitine ulaşıldı; bugün yeni işlem açılmaz.',
    )
  })

  it('falls back to a general reason for an unknown or missing rejection code', () => {
    const general = 'Bot bu sinyali eledi: risk kurallarına uymadı.'
    expect(plainSummary(signal({ status: 'rejected', rejection_reason: 'brand_new_rule' }))).toBe(general)
    expect(plainSummary(signal({ status: 'rejected', rejection_reason: null }))).toBe(general)
  })

  it('says an expired signal opened no trade', () => {
    expect(plainSummary(signal({ status: 'expired' }))).toBe(
      'Süre doldu: fiyat %2 hareket etmediği için işlem açılmadı.',
    )
  })

  it('gives only the AI view for a status it does not know', () => {
    expect(plainSummary(signal({ status: 'brand_new', llm_sentiment: null }))).toBe(
      'Yapay zekâ bu olayı henüz yorumlamadı.',
    )
  })
})
