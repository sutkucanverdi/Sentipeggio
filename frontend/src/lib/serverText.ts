// The API speaks English; this turns what it says into words for the panel.

const MESSAGES: Record<string, string> = {
  'alert not found': 'Alarm bulunamadı; silinmiş olabilir.',
  'question is too short': 'Soru çok kısa.',
  'token not found': 'Bu coin bulunamadı.',
  'decision not found': 'Bu karar bulunamadı.',
  'order not found': 'Bu emir bulunamadı.',
  'position not found': 'Bu işlem bulunamadı.',
  'authentication required': 'Oturumunuz kapanmış. Yeniden giriş yapın.',
  'registration is disabled on this server': 'Bu sunucuda yeni hesap açmak kapalı.',
  'embedding service failed': 'Yapay zekâ servisi şu an yanıt vermiyor. Biraz sonra yeniden deneyin.',
  'answer service failed': 'Yapay zekâ servisi şu an yanıt vermiyor. Biraz sonra yeniden deneyin.',
  'page is too large': 'Sayfa çok büyük (en fazla 5 MB).',
  'could not fetch the page': 'Sayfa açılamadı.',
  'PDF is too large': 'PDF çok büyük (en fazla 20 MB).',
  'unreadable PDF': 'PDF okunamadı; dosya bozuk ya da parolalı olabilir.',
  'PDF has no extractable text (scanned images need OCR first)':
    'PDF’te okunabilir metin yok; taranmış bir belge olabilir.',
  'document has no text': 'Belgede metin yok.',
  'this label is already in use': 'Bu etiket zaten kullanılıyor.',
  'wallet already exists': 'Bu ağda bu cüzdan zaten ekli.',
  'invalid private key': 'Özel anahtar geçersiz.',
  'invalid address': 'Adres geçersiz.',
  'release the kill switch first': 'Önce acil durum anahtarını serbest bırakın.',
  'URL must be an absolute https address': 'Adres https:// ile başlayan tam bir adres olmalı.',
  'host could not be resolved': 'Bu adres bulunamadı. Yazımı kontrol edin.',
  'URL points to a private or reserved address': 'Bu adres özel bir ağa gidiyor; güvenlik için kabul edilmez.',
  'Value error, TP1 must be below TP2': 'İkinci kâr al, birinciden daha uzakta olmalı.',
  'EVM_RPC_URL is not configured': 'Bu sunucuda DEX bağlantısı kurulu değil.',
}

/** The Turkish for a message the API sends as text; anything else comes back as it is. */
export function serverMessage(message: string): string {
  return Object.hasOwn(MESSAGES, message) ? MESSAGES[message]! : message
}

const FIELDS: Record<string, string> = {
  email: 'E-posta',
  password: 'Parola',
  current_password: 'Mevcut parola',
  new_password: 'Yeni parola',
  target: 'Hedef',
  target_price: 'Hedef fiyat',
  api_key: 'API Key',
  api_secret: 'Secret Key',
  router_address: 'Router adresi',
  max_leverage: 'Kaldıraç',
  leverage: 'Kaldıraç',
  max_capital_per_trade: 'İşlem başına sermaye',
  stop_loss_pct: 'Zarar durdur',
  tp1_pct: 'Kâr al 1',
  tp2_pct: 'Kâr al 2',
  tp1_fraction: 'Kâr al 1’de kapanan pay',
  trailing_stop_pct: 'İz süren zarar durdur',
  max_slippage_bps: 'Kayma toleransı',
  daily_loss_limit_pct: 'Günlük zarar limiti',
  max_open_positions: 'Açık pozisyon sayısı',
  min_signal_score: 'Sinyal skoru',
  dex_max_pool_share: 'DEX havuz payı',
  max_gas_gwei: 'Gas sınırı',
  margin_usdt: 'Teminat',
  limit_price: 'Giriş fiyatı',
  title: 'Başlık',
  text: 'Metin',
  url: 'Adres',
  question: 'Soru',
  note: 'Not',
}

/** One failed form check, as FastAPI reports it: {type, loc, msg}. */
export function validationMessage(error: { type?: string; loc?: unknown[]; msg?: string } | undefined): string {
  const known = error?.msg ? serverMessage(error.msg) : ''
  if (known && known !== error?.msg) return known
  const key = String(error?.loc?.at(-1) ?? '')
  const field = Object.hasOwn(FIELDS, key) ? FIELDS[key]! : 'Bir alan'
  const type = error?.type ?? ''
  if (type === 'missing' || type === 'string_too_short') return `${field} boş ya da çok kısa.`
  if (type === 'string_too_long') return `${field} çok uzun.`
  if (/^(greater|less)_than/.test(type)) return `${field} izin verilen aralığın dışında.`
  return `${field} geçersiz.`
}
