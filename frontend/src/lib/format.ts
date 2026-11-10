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
}

export function explain(reasonOrCode: string | null | undefined, fallback = ''): string {
  if (!reasonOrCode) return fallback
  return REASONS[reasonOrCode] ?? (fallback || reasonOrCode)
}

const CLOSE_REASONS: Record<string, string> = {
  stop_loss: 'Stop',
  take_profit: 'Kâr al',
  kill_switch: 'Acil kapatma',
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
