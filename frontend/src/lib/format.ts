const number = (digits: number, maxDigits = digits) =>
  new Intl.NumberFormat('tr-TR', { minimumFractionDigits: digits, maximumFractionDigits: maxDigits })

const DASH = '—'

/** A finite number, or null for missing and unparseable values, so "$NaN" never reaches the screen. */
function finite(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

export function usd(value: string | number | null | undefined, digits = 2): string {
  const parsed = finite(value)
  if (parsed === null) return DASH
  return `$${number(digits).format(parsed)}`
}

/** An amount in the user's chosen currency: "$1.234,56" or "1.234,56 TL". */
export function money(value: number | string | null | undefined, currency: 'USD' | 'TRY', digits = 2): string {
  const parsed = finite(value)
  if (parsed === null) return DASH
  return currency === 'TRY' ? `${number(digits).format(parsed)} TL` : usd(parsed, digits)
}

export function signedUsd(value: string | number | null | undefined): string {
  const parsed = finite(value)
  if (parsed === null) return DASH
  // Round first, so an amount that prints as 0,00 never carries a plus or minus sign.
  const cents = Math.round(Math.abs(parsed) * 100) / 100
  const sign = cents === 0 ? '' : parsed > 0 ? '+' : '−'
  return `${sign}$${number(2).format(cents)}`
}

export function compactUsd(value: string | number | null | undefined): string {
  const parsed = finite(value)
  if (parsed === null) return DASH
  return `$${new Intl.NumberFormat('tr-TR', {
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(parsed)}`
}

/** How many decimals a price of this size is shown with. */
export function priceDecimals(value: number): number {
  const size = Math.abs(value)
  if (size >= 100) return 2
  // Tokens far below one dollar keep four significant digits instead of printing as 0,0000.
  return size > 0 && size < 0.1 ? Math.min(12, 3 - Math.floor(Math.log10(size))) : 4
}

export function price(value: string | number | null | undefined): string {
  const parsed = finite(value)
  if (parsed === null) return DASH
  const digits = priceDecimals(parsed)
  return number(Math.min(4, digits), digits).format(parsed)
}

export function amount(value: string | number): string {
  const parsed = finite(value)
  return parsed === null ? DASH : number(0, 3).format(parsed)
}

export function percent(ratio: string | number | null | undefined, digits = 1): string {
  const parsed = finite(ratio)
  if (parsed === null) return DASH
  // Rounding first keeps tiny negatives from printing as "-0".
  const rounded = Number((parsed * 100).toFixed(digits)) || 0
  return `%${number(digits).format(rounded)}`
}

// Intl throws on an invalid date, which would take the whole page down with it.
function formatDate(iso: string | null | undefined, options: Intl.DateTimeFormatOptions): string {
  const date = new Date(iso ?? Number.NaN)
  if (Number.isNaN(date.getTime())) return DASH
  return new Intl.DateTimeFormat('tr-TR', options).format(date)
}

export function relativeTime(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60000)
  if (Number.isNaN(minutes)) return DASH
  if (minutes < 1) return 'şimdi'
  if (minutes < 60) return `${minutes} dk önce`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} sa önce`
  return `${Math.round(hours / 24)} gün önce`
}

export function dateTime(iso: string): string {
  return formatDate(iso, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function shortDate(iso: string): string {
  return formatDate(iso, { day: '2-digit', month: 'short' })
}

/** "Kasım 2024", or "Kas 24" when short. */
export function monthYear(iso: string, short = false): string {
  return formatDate(iso, short ? { month: 'short', year: '2-digit' } : { month: 'long', year: 'numeric' })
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
  venue_position_exists:
    'Borsa hesabınızda bu coin için uygulamanın açmadığı bir pozisyon var. Karışmasınlar diye yeni işlem açılmadı; önce İşlemlerim sayfasından onu kapatın.',
  position_tracked: 'Bu işlemi uygulama yönetiyor; listedeki kendi Kapat düğmesini kullanın.',
  wrong_password: 'Mevcut parola hatalı.',
  open_trades: 'Açık işleminiz ya da bekleyen emriniz var. Önce onları kapatın.',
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
  capital_limit: 'Teminat, risk ayarlarınızdaki işlem başına sermaye sınırını aşıyor.',
  take_profit_order: 'İkinci kâr al, birinciden daha uzakta olmalı.',
  stop_beyond_liquidation: 'Zarar durdur, bu kaldıraçta likidasyon fiyatının ötesinde kalıyor.',
  limit_through_market:
    'Limit fiyat piyasanın çok ötesinde; emir hemen ve kötü bir fiyattan dolardı. Fiyatı piyasaya yaklaştırın ya da piyasa emri kullanın.',
  waiting_for_fill: 'Limit emir borsada fiyatın gelmesini bekliyor.',
  'entry cancelled before it filled': 'Emir dolmadan iptal edildi.',
  not_pending: 'Bu emir artık beklemiyor; dolmuş ya da iptal edilmiş olabilir.',
  cancel_unconfirmed: 'Borsa iptali henüz onaylamadı; birkaç saniye sonra tekrar deneyin.',
  live_disabled:
    'Gerçek hesap bağlantısı bu sunucuda kapalı. Önce test hesabıyla devam edin; gerçek para için yöneticinin canlı işlemi açması gerekir.',
  auto_trade_off: 'Bot kapalı; bu yüzden işlem açılmadı.',
  user_rejected: 'Siz reddettiniz.',
  no_direction: 'Haber bir yön göstermiyor; işlem açılmadı.',
  invalid_direction: 'Yükseliş ya da düşüş seçin.',
  leverage_limit: 'Kaldıraç, risk ayarlarınızdaki sınırı aşıyor.',
  stop_required: 'Zarar durdur zorunlu.',
  tp_fraction: 'İlk kâr alda kapanan pay %0 ile %100 arasında olmalı.',
  bad_price: 'Geçerli bir fiyat alınamadı; işlem açılmadı.',
  bad_amount: 'Miktar sıfırdan büyük olmalı.',
  slippage_limit: 'Kayma toleransı %5’i aşamaz.',
  unconfirmed_signal: 'Sinyal fiyat hareketiyle onaylanmadı; işlem açılmadı.',
  close_unconfirmed: 'Borsada kapatılacak pozisyon görünmüyor. Sayfayı yenileyip tekrar bakın.',
  entry_state_unknown:
    'Borsa emrin sonucunu bildirmedi. Yeniden denemeden önce Binance’te emir açılmış mı bakın.',
  'entry cancelled after a timeout': 'Emir zamanında dolmadı ve iptal edildi.',
  pool_share_limit: 'DEX havuz payı %3’ü aşamaz.',
  pool_share_exceeded: 'İşlem, havuzun izin verilen payından büyük.',
  empty_pool: 'Havuzda likidite yok.',
  wrong_pool: 'Bu havuz seçilen token için değil.',
  no_route: 'Bu token için cüzdan ya da havuz bulunamadı.',
  insufficient_balance: 'Cüzdan bakiyesi yetersiz.',
  quote_deviation: 'Router’ın fiyatı havuzunkinden çok kötü; işlem durduruldu.',
  simulation_reverted: 'Deneme çalıştırması başarısız oldu; işlem gönderilmedi.',
  reverted: 'İşlem zincirde geri çevrildi.',
  approve_failed: 'Token izni verilemedi.',
  send_failed: 'Ağ işlemi kabul etmedi.',
  not_mined: 'İşlem zamanında onaylanmadı.',
  not_awaiting: 'Bu karar artık onay beklemiyor.',
  approval_expired: 'Onay süresi doldu; işlem açılmadı.',
}

export function explain(reasonOrCode: string | null | undefined, fallback = ''): string {
  if (!reasonOrCode) return fallback
  // Own keys only: a code such as "constructor" must not resolve to something inherited.
  return (Object.hasOwn(REASONS, reasonOrCode) && REASONS[reasonOrCode]) || fallback || reasonOrCode
}

const CLOSE_REASONS: Record<string, string> = {
  stop_loss: 'Stop',
  take_profit: 'Kâr al',
  kill_switch: 'Acil kapatma',
  manual: 'Elle kapatıldı',
  demo_reset: 'Demo borsa sıfırlandı',
}

export const closeReason = (reason: string | null) =>
  reason ? (Object.hasOwn(CLOSE_REASONS, reason) && CLOSE_REASONS[reason]) || reason : DASH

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
  const move = finite(signal.price_move) ?? 0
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
