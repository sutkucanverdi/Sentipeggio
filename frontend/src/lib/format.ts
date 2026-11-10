const number = (digits: number) =>
  new Intl.NumberFormat('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: digits })

export function usd(value: string | number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return '—'
  return `$${number(digits).format(Number(value))}`
}

export function signedUsd(value: string | number): string {
  const amount = Number(value)
  return `${amount > 0 ? '+' : amount < 0 ? '−' : ''}$${number(2).format(Math.abs(amount))}`
}

export function compactUsd(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  return `$${new Intl.NumberFormat('tr-TR', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(Number(value))}`
}

export function price(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return '—'
  const amount = Number(value)
  return number(amount >= 100 ? 2 : 4).format(amount)
}

export function amount(value: string | number): string {
  return number(3).format(Number(value))
}

export function percent(ratio: string | number | null | undefined, digits = 1): string {
  if (ratio === null || ratio === undefined) return '—'
  // Rounding first keeps tiny negatives from printing as "-0".
  const rounded = Number((Number(ratio) * 100).toFixed(digits)) || 0
  return `%${number(digits).format(rounded)}`
}

export function relativeTime(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60000)
  if (minutes < 1) return 'şimdi'
  if (minutes < 60) return `${minutes} dk önce`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} sa önce`
  return `${Math.round(hours / 24)} gün önce`
}

export function dateTime(iso: string): string {
  return new Intl.DateTimeFormat('tr-TR', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(iso))
}

export function shortDate(iso: string): string {
  return new Intl.DateTimeFormat('tr-TR', { day: '2-digit', month: 'short' }).format(new Date(iso))
}

const REASONS: Record<string, string> = {
  'llm does not support the direction': 'AI analizi sinyal yönünü desteklemedi',
  'hallucinated citation': 'AI, kendisine verilmeyen bir kaynağa atıf yaptı',
  'llm flags critical risk on a long': 'AI kritik risk bildirdi, long açılmadı',
  'no market confirmation before expiry': 'Süre dolmadan %2 piyasa teyidi oluşmadı',
  withdraw_enabled: 'Anahtarda para çekme yetkisi açık. Yalnızca alım-satım yetkili anahtar kullanın.',
  trade_disabled: 'Anahtarda alım-satım yetkisi yok.',
  invalid_credentials: 'Borsa bu kimlik bilgilerini reddetti.',
  spot_only_account:
    "OKX hesabınız Spot modunda; vadeli işlem açılamaz. OKX'te hesap modunu \"Spot and futures\" yapın.",
  hedge_position_mode:
    "OKX hesabınız long/short pozisyon modunda. Pozisyon modunu tek yönlü (net / one-way) yapın.",
  wrong_environment:
    'Anahtar bu ortama ait değil. Testnet için anahtarı borsanın demo/testnet bölümünde oluşturun.',
  permissions_unverifiable: 'Bu borsada para çekme yetkisi doğrulanamıyor, anahtar güvenlik için reddedildi.',
  validation_failed: 'Anahtar şu anda doğrulanamadı, tekrar deneyin.',
  kill_switch: 'Acil durum anahtarı açık; yeni işlem açılamaz. Bot Ayarları sayfasından serbest bırakın.',
  duplicate_position: 'Bu token için zaten açık bir işleminiz var.',
  max_positions: 'Aynı anda açabileceğiniz işlem sayısına ulaştınız (Bot Ayarları → Risk).',
  daily_loss_limit: 'Günlük zarar limitine ulaşıldı; bugün yeni işlem açılmaz.',
  no_exchange_key: 'Önce bir borsa hesabı bağlayın (Bot Ayarları → Borsa bağlantısı).',
  no_market: 'Bu token için borsada işlem yapılabilen bir piyasa yok.',
  position_closed: 'Bu işlem zaten kapanmış.',
  position_changed: 'Bu işlem borsada az önce değişti (bir kâr al ya da stop gerçekleşmiş olabilir). Sayfayı yenileyip tekrar deneyin.',
  partial_close_unsupported: 'DEX işlemleri yalnızca tamamen kapatılabilir.',
  order_book_empty: 'Borsada şu an alıcı/satıcı yok; işlem açılmadı.',
  'entry did not fill': 'Emir gerçekleşmedi; işlem açılmadı.',
  size_too_small: 'Hesaplanan işlem, borsanın izin verdiği en küçük tutarın altında kaldı.',
  no_equity: 'Borsa hesabınızda kullanılabilir bakiye yok.',
}

export function explain(reasonOrCode: string | null | undefined, fallback = ''): string {
  if (!reasonOrCode) return fallback
  return REASONS[reasonOrCode] ?? (fallback || reasonOrCode)
}

const CLOSE_REASONS: Record<string, string> = {
  stop_loss: 'Stop',
  take_profit: 'Kâr al',
  kill_switch: 'Acil kapatma',
  manual: 'Elle kapatıldı',
}

export const closeReason = (reason: string | null) =>
  reason ? (CLOSE_REASONS[reason] ?? reason) : '—'

export const eventLabel: Record<string, string> = {
  token_unlock: 'Kilit açılımı',
  dao_proposal: 'DAO önergesi',
  audit_finding: 'Audit bulgusu',
  whale_transfer: 'Balina transferi',
  treasury_move: 'Hazine hareketi',
  liquidity_change: 'Likidite değişimi',
}

export const CHAINS: Record<number, string> = {
  421614: 'Arbitrum Sepolia',
  11155111: 'Ethereum Sepolia',
  84532: 'Base Sepolia',
  31337: 'Yerel Anvil',
}

/** Short definitions for the terms the panel uses, shown as hints. */
export const GLOSSARY = {
  confirmation:
    'Bot yalnızca yapay zekâya güvenmez. Olaydan sonra fiyat sinyal yönünde en az %2 hareket etmeden işlem açılmaz.',
  score:
    'Kural analizi (%40), yapay zekâ yorumu (%40) ve piyasa tepkisinin (%20) birleşimi. Bot ayarlarındaki minimum puanın altındaki sinyallerde işlem açılmaz.',
  sentiment: 'Yapay zekânın olayı ne kadar olumlu (+100) ya da olumsuz (−100) bulduğu.',
  long: 'Fiyatın yükseleceği yönde işlem.',
  short: 'Fiyatın düşeceği yönde işlem.',
  stop: 'Zarar bu seviyeye ulaşınca pozisyon otomatik kapanır.',
  takeProfit: 'Kâr bu seviyeye ulaşınca pozisyonun bir kısmı ya da tamamı kapanır.',
  trailing: 'Fiyat lehinize gittikçe zarar durdur seviyesi de peşinden gelir; kârı korur.',
  killSwitch: 'Tüm açık emirleri iptal eder ve tüm pozisyonları hemen kapatır.',
} as const

export function sentimentWord(value: number | null): string {
  if (value === null) return 'henüz yorumlamadı'
  if (value >= 30) return 'olumlu buluyor'
  if (value <= -30) return 'olumsuz buluyor'
  return 'nötr buluyor'
}

interface PlainSignal {
  direction: 'long' | 'short' | 'neutral'
  status: string
  llm_sentiment: number | null
  price_move: string | null
  rejection_reason: string | null
}

/** One sentence that says what the bot thinks and what it will do next. */
export function plainSummary(signal: PlainSignal): string {
  if (signal.direction !== 'neutral' && signal.status === 'detected') {
    return 'Yeni olay: yapay zekâ proje belgelerini inceliyor, birazdan karar verecek.'
  }
  if (signal.direction === 'neutral' || signal.status === 'detected') {
    return 'Bilgi amaçlı bir olay; bunun için işlem açılmaz.'
  }
  const ai = `Yapay zekâ bu olayı ${sentimentWord(signal.llm_sentiment)}.`
  const way = signal.direction === 'long' ? 'yükselirse' : 'düşerse'
  const side = signal.direction === 'long' ? 'yükseliş (long)' : 'düşüş (short)'
  const move = signal.price_move === null ? 0 : Number(signal.price_move)
  switch (signal.status) {
    case 'awaiting_confirmation':
      return `${ai} Fiyat %2 ${way} bot ${side} işlemi açacak. Şu ana kadar ${percent(Math.max(0, move))} hareket etti.`
    case 'confirmed':
      return `${ai} Fiyat onayı geldi. Otomatik işlem kapalıysa ya da puan eşiğinizin altındaysa emir açılmaz.`
    case 'executed':
      return `${ai} Fiyat onayı geldi ve bot ${side} işlemi açtı.`
    case 'rejected':
      return `Bot bu sinyali eledi: ${explain(signal.rejection_reason, 'risk kurallarına uymadı').replace(/\.$/, '')}.`
    case 'expired':
      return 'Süre doldu: fiyat %2 hareket etmediği için işlem açılmadı.'
    default:
      return ai
  }
}
