import { Bell, BellOff, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Button, Empty, ErrorNote, Hint, inputClass, Loading, Panel } from './ui'
import {
  api,
  type DcaCurrency,
  type DcaFrequency,
  type DcaResult,
  type PriceAlert,
} from '../lib/api'
import { money, monthYear, percent, price, relativeTime, shortDate } from '../lib/format'
import { useAction, useResource } from '../lib/hooks'
import { PALETTE } from '../lib/theme'

/** Parses "55.000", "55000", "0,0551" the way a Turkish user types a price. */
export function parsePrice(text: string): number | null {
  const cleaned = text.trim().replace(/\s|\$|TL/gi, '')
  if (!cleaned) return null
  let normal = cleaned
  if (cleaned.includes(',')) {
    // Turkish style: dots group thousands, the comma is the decimal mark.
    normal = cleaned.replace(/\./g, '').replace(',', '.')
  } else if (/^\d{1,3}(\.\d{3})+$/.test(cleaned)) {
    // "55.000" is fifty-five thousand, not fifty-five.
    normal = cleaned.replace(/\./g, '')
  }
  const value = Number(normal)
  return Number.isFinite(value) && value > 0 ? value : null
}

export function alertSentence(symbol: string, target: number, current: number | null): string {
  const side = current !== null && target < current ? 'altına inerse' : 'üstüne çıkarsa'
  return `${symbol} ${price(target)} $ ${side} haber ver`
}

export function AlertsPanel({ symbol, current }: { symbol: string; current: number | null }) {
  const alerts = useResource(api.alerts)
  const channels = useResource(api.channels)
  const [text, setText] = useState('')
  const [note, setNote] = useState('')
  const { busy, error, run, setError } = useAction()
  const target = parsePrice(text)
  const mine = (alerts.data ?? []).filter((alert) => alert.symbol === symbol)
  const hasChannel = Boolean(channels.data?.some((channel) => channel.is_active))

  const create = async () => {
    if (target === null) {
      setError('Geçerli bir fiyat yazın, örneğin 55.000')
      return
    }
    const direction = current !== null && target < current ? 'below' : 'above'
    const saved = await run(() => api.addAlert({ symbol, direction, price: String(target), note }))
    if (saved) {
      setText('')
      setNote('')
      await alerts.reload()
    }
  }

  const remove = async (alert: PriceAlert) => {
    await run(() => api.deleteAlert(alert.id))
    await alerts.reload()
  }

  return (
    <Panel
      title={`${symbol} fiyat alarmı`}
      aside={<Hint text="Fiyat yazdığınız seviyeye gelince bir kez haber verir, sonra kendini kapatır. Yazdığınız fiyat şu ankinden düşükse 'altına inerse', yüksekse 'üstüne çıkarsa' olarak kurulur." />}
    >
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_auto]">
          <label className="block">
            <span className="mb-1 block text-xs text-ink-2">Hedef fiyat ($)</span>
            <input
              className={inputClass}
              inputMode="decimal"
              placeholder={current ? price(current) : '55.000'}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs text-ink-2">Not (isteğe bağlı)</span>
            <input
              className={inputClass}
              maxLength={140}
              placeholder="örn. almayı düşün"
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
          </label>
          <Button tone="primary" className="self-end" busy={busy} onClick={() => void create()}>
            <Bell size={14} aria-hidden />
            Alarm kur
          </Button>
        </div>
        {target !== null && <p className="text-xs text-ink-2">{alertSentence(symbol, target, current)}.</p>}
        <ErrorNote message={error} />
        {!channels.loading && !hasChannel && (
          <p className="text-xs text-warn">
            Telegram ya da webhook bağlı değil: alarm yalnızca bu listede görünür.{' '}
            <Link to="/bot?tab=alerts" className="underline">
              Bildirim bağla
            </Link>
          </p>
        )}
        {alerts.loading && <Loading />}
        {!alerts.loading && !mine.length && <Empty>Bu coin için alarm yok.</Empty>}
        {mine.length > 0 && (
          <ul className="divide-y divide-line">
            {mine.map((alert) => (
              <li key={alert.id} className="flex items-center gap-2 py-2 text-[13px]">
                {alert.is_active ? (
                  <Bell size={14} className="shrink-0 text-info" aria-label="Bekliyor" />
                ) : (
                  <BellOff size={14} className="shrink-0 text-ink-3" aria-label="Çalıştı" />
                )}
                <span className="min-w-0 flex-1">
                  <span className={alert.is_active ? '' : 'text-ink-2'}>
                    {price(alert.price)} $ {alert.direction === 'below' ? 'altına inerse' : 'üstüne çıkarsa'}
                  </span>
                  {alert.note && <span className="block truncate text-[11px] text-ink-3">{alert.note}</span>}
                  {alert.triggered_at && (
                    <span className="block text-[11px] text-up">
                      Çalıştı {relativeTime(alert.triggered_at)} · {price(alert.triggered_price)} $
                      {alert.delivered ? ' · bildirim gönderildi' : ''}
                    </span>
                  )}
                </span>
                <button
                  type="button"
                  onClick={() => void remove(alert)}
                  className="shrink-0 rounded p-1 text-ink-3 hover:text-down"
                  aria-label="Alarmı sil"
                >
                  <Trash2 size={14} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  )
}

const AMOUNTS: Record<DcaCurrency, number[]> = { TRY: [500, 1000, 5000], USD: [25, 100, 500] }
const PERIODS = [6, 12, 24, 30]

/** The plain-language result a beginner reads first. */
export function dcaStory(result: DcaResult, symbol: string): string {
  const every = result.frequency === 'month' ? 'her ay' : 'her hafta'
  const outcome =
    result.profit >= 0
      ? `bugün değeri ${money(result.value, result.currency, 0)} olurdu (${percent(result.profit_pct)} kâr)`
      : `bugün değeri ${money(result.value, result.currency, 0)} olurdu (${percent(Math.abs(result.profit_pct))} zarar)`
  return (
    `${monthYear(result.start)} itibarıyla ${every} ${money(result.amount, result.currency, 0)} ile ${symbol} ` +
    `alsaydınız toplam ${money(result.invested, result.currency, 0)} yatırırdınız; ${outcome}.`
  )
}

export function DcaPanel({ symbol }: { symbol: string }) {
  const [currency, setCurrency] = useState<DcaCurrency>('TRY')
  const [amount, setAmount] = useState(1000)
  const [frequency, setFrequency] = useState<DcaFrequency>('month')
  const [months, setMonths] = useState(24)
  const result = useResource(
    () => api.dca(symbol, { amount, currency, frequency, months }),
    [symbol, amount, currency, frequency, months],
  )
  const data = result.data

  const chip = (active: boolean) =>
    `num rounded-full border px-3 py-1 text-[12px] font-medium transition-colors ${
      active ? 'border-ivory bg-ivory text-[#0b0b0c]' : 'border-line text-ink-2 hover:border-ink-3/50 hover:text-ink'
    }`

  return (
    <Panel
      title="Düzenli alım yapsaydım?"
      aside={<Hint text="Düzenli alım (DCA): fiyata bakmadan her ay ya da her hafta aynı tutarla almak. Yeni başlayanlar için en sade yöntemdir. Hesap gerçek geçmiş fiyatlarla yapılır; TL tutarlar her alım günündeki dolar kuruyla çevrilir." />}
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {(['TRY', 'USD'] as const).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={currency === key}
              className={chip(currency === key)}
              onClick={() => {
                setCurrency(key)
                setAmount(AMOUNTS[key][1] ?? 100)
              }}
            >
              {key === 'TRY' ? 'TL' : 'Dolar'}
            </button>
          ))}
          <span className="mx-1 h-4 w-px bg-line" aria-hidden />
          {AMOUNTS[currency].map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={amount === value}
              className={chip(amount === value)}
              onClick={() => setAmount(value)}
            >
              {money(value, currency, 0)}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {(['month', 'week'] as const).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={frequency === key}
              className={chip(frequency === key)}
              onClick={() => setFrequency(key)}
            >
              {key === 'month' ? 'Her ay' : 'Her hafta'}
            </button>
          ))}
          <span className="mx-1 h-4 w-px bg-line" aria-hidden />
          {PERIODS.map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={months === value}
              className={chip(months === value)}
              onClick={() => setMonths(value)}
            >
              {value} ay
            </button>
          ))}
        </div>

        {result.loading && !data && <Loading />}
        <ErrorNote message={result.error} />
        {data && data.symbol === symbol && (
          <>
            <p className="text-[13px] leading-relaxed">{dcaStory(data, symbol)}</p>
            <div className="h-48">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={data.points} margin={{ top: 6, right: 4, left: 0, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke={PALETTE.line} />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(value: string) => monthYear(value, true)}
                    minTickGap={40}
                    tick={{ fill: PALETTE.ink2, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    tickFormatter={(value: number) =>
                      new Intl.NumberFormat('tr-TR', { notation: 'compact', maximumFractionDigits: 1 }).format(value)
                    }
                    tick={{ fill: PALETTE.ink2, fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    width={44}
                  />
                  <Tooltip
                    contentStyle={{ background: PALETTE.raised, border: `1px solid ${PALETTE.line}`, borderRadius: 6, fontSize: 12 }}
                    labelStyle={{ color: PALETTE.ink }}
                    itemStyle={{ color: PALETTE.ink2 }}
                    labelFormatter={(value) => shortDate(String(value))}
                    formatter={(value) => money(Number(value), data.currency, 0)}
                  />
                  <Legend
                    iconSize={9}
                    wrapperStyle={{ fontSize: 12 }}
                    formatter={(value) => <span style={{ color: PALETTE.ink2 }}>{value}</span>}
                  />
                  <Line dataKey="invested" name="Yatırılan" stroke={PALETTE.ink2} strokeDasharray="4 3" dot={false} isAnimationActive={false} />
                  <Line dataKey="value" name="Değeri" stroke={PALETTE.accent} strokeWidth={2} dot={false} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs sm:grid-cols-4">
              <div>
                <dt className="text-ink-2">Alım sayısı</dt>
                <dd className="num font-semibold">{data.buys}</dd>
              </div>
              <div>
                <dt className="text-ink-2">Ortalama maliyet</dt>
                <dd className="num font-semibold">{money(data.average_cost, data.currency)}</dd>
              </div>
              <div>
                <dt className="text-ink-2">En kötü an</dt>
                <dd className={`num font-semibold ${data.worst_pct < 0 ? 'text-down' : ''}`}>
                  {data.worst_pct < 0 ? `−${percent(Math.abs(data.worst_pct))}` : '%0'}
                </dd>
              </div>
              <div>
                <dt className="text-ink-2">Hepsini ilk gün alsaydınız</dt>
                <dd className="num font-semibold">{money(data.lump_sum_value, data.currency, 0)}</dd>
              </div>
            </dl>
            {data.usd_hold_value !== null && (
              <p className="rounded-md bg-raised px-3 py-2 text-xs text-ink-2">
                Aynı TL'yi her seferinde dolara çevirip tutsaydınız bugün{' '}
                <span className="num font-semibold text-ink">{money(data.usd_hold_value, 'TRY', 0)}</span> olurdu.{' '}
                {data.value >= data.usd_hold_value
                  ? `Düzenli ${symbol} alımı dolardan daha iyi sonuç verdi.`
                  : `Düzenli ${symbol} alımı dolar tutmaktan daha kötü sonuç verdi.`}
              </p>
            )}
            <p className="text-[11px] text-ink-3">
              Geçmiş sonuç gelecekteki sonucu göstermez. Komisyon ve vergi dahil değildir.
            </p>
          </>
        )}
      </div>
    </Panel>
  )
}
