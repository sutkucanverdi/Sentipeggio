import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, type NewsItem, type Timeframe } from '../lib/api'
import { dateTime, percent, price } from '../lib/format'
import { useResource } from '../lib/hooks'
import { useLivePrices } from '../lib/livePrices'
import { safeUrl } from '../lib/news'
import { gridLevels, leadPin, pinsFor, priceAt, priceLine, timeTicks, type Pin, type Point } from '../lib/priceStory'
import { ErrorNote, ImpactBadge, NewsDirectionBadge, Skeleton } from './ui'

const COINS = ['BTC', 'ETH', 'SOL', 'BNB', 'XRP'] as const
const HOUR = 3_600_000
const RANGES = [
  { key: '24h', label: '24 saat', timeframe: '15m', candleMs: HOUR / 4, count: 97 },
  { key: '7d', label: '7 gün', timeframe: '1h', candleMs: HOUR, count: 169 },
  { key: '30d', label: '30 gün', timeframe: '4h', candleMs: 4 * HOUR, count: 181 },
] as const satisfies readonly { key: string; label: string; timeframe: Timeframe; candleMs: number; count: number }[]

const TONE = { long: 'var(--color-up)', short: 'var(--color-down)', neutral: 'var(--color-ink-2)' } as const
const pinTone = (item: NewsItem) => TONE[item.direction ?? 'neutral']
const signed = (ratio: number, digits = 2) => `${ratio >= 0 ? '+' : '−'}${percent(Math.abs(ratio), digits)}`
const toneOf = (ratio: number) => (ratio >= 0 ? 'text-up' : 'text-down')

const HOURS = new Intl.DateTimeFormat('tr-TR', { hour: '2-digit', minute: '2-digit' })
const DAYS = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short' })

const WHOLE = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 })

const HEIGHT = 288
const TOP = 16
const BOTTOM = 26
const RIGHT = 62

function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: readonly { key: T; label: string }[]
  value: T
  onChange: (value: T) => void
}) {
  return (
    <div role="group" aria-label={label} className="flex gap-0.5 overflow-x-auto no-scrollbar">
      {options.map((option) => (
        <button
          key={option.key}
          type="button"
          aria-pressed={value === option.key}
          onClick={() => onChange(option.key)}
          className={`shrink-0 rounded-md px-2.5 py-1 text-[12.5px] ${
            value === option.key ? 'bg-raised font-medium text-ivory' : 'text-ink-2 hover:text-ink'
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

function Plot({
  line,
  pins,
  chosen,
  onChoose,
  short,
}: {
  line: Point[]
  pins: Pin[]
  chosen: Pin | null
  onChoose: (id: string) => void
  /** Whether the axis names hours instead of days. */
  short: boolean
}) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [cursor, setCursor] = useState<number | null>(null)
  useEffect(() => {
    if (!box.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry?.contentRect.width ?? 0))
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [])

  const first = line[0]!
  const last = line.at(-1)!
  const prices = line.map((point) => point.price)
  const low = Math.min(...prices)
  const high = Math.max(...prices)
  const pad = (high - low || high * 0.01) * 0.08
  const inner = Math.max(1, width - RIGHT)
  const x = (time: number) => ((time - first.time) / Math.max(1, last.time - first.time)) * inner
  const y = (value: number) => TOP + ((high + pad - value) / (high - low + 2 * pad)) * (HEIGHT - TOP - BOTTOM)
  const path = line.map((point, index) => `${index ? 'L' : 'M'}${x(point.time).toFixed(1)} ${y(point.price).toFixed(1)}`).join('')

  // A label too close to an edge would be cut off.
  const ticks = timeTicks(first.time, last.time, width < 520 ? 4 : 7).filter((time) => x(time) > 18 && x(time) < inner - 14)
  const levels = gridLevels(low - pad, high + pad)
  const whole = levels.every((level) => Number.isInteger(level) && level >= 100)
  const hover = cursor === null ? null : priceAt(line, cursor)

  const move = (event: PointerEvent<HTMLDivElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left
    if (left > inner) return setCursor(null)
    const time = first.time + (left / inner) * (last.time - first.time)
    setCursor(time)
    const near = pins.reduce<Pin | null>(
      (best, pin) => (Math.abs(x(pin.time) - left) < (best ? Math.abs(x(best.time) - left) : 12) ? pin : best),
      null,
    )
    if (near) onChoose(near.item.id)
  }

  return (
    <div
      ref={box}
      className="relative touch-pan-y select-none"
      style={{ height: HEIGHT }}
      onPointerMove={move}
      onPointerDown={move}
      onPointerLeave={() => setCursor(null)}
    >
      {width > 0 && (
        <>
          <svg width={width} height={HEIGHT} className="absolute inset-0" aria-hidden>
            {levels.map((level) => (
              <g key={level}>
                <line x1={0} x2={inner} y1={y(level)} y2={y(level)} stroke="var(--color-line)" strokeDasharray="1 4" />
                <text x={inner + 8} y={y(level) + 4} fontSize={11} fill="var(--color-ink-3)">
                  {whole ? WHOLE.format(level) : price(level)}
                </text>
              </g>
            ))}
            {ticks.map((time) => (
              <text key={time} x={x(time)} y={HEIGHT - 6} fontSize={11} textAnchor="middle" fill="var(--color-ink-3)">
                {(short ? HOURS : DAYS).format(time)}
              </text>
            ))}
            <path d={`${path}L${inner} ${HEIGHT - BOTTOM}L0 ${HEIGHT - BOTTOM}Z`} fill="var(--color-info)" opacity={0.07} />
            <path d={path} fill="none" stroke="var(--color-info)" strokeWidth={1.75} strokeLinejoin="round" />
            {chosen && (
              <line x1={x(chosen.time)} x2={x(chosen.time)} y1={y(chosen.price)} y2={HEIGHT - BOTTOM} stroke={pinTone(chosen.item)} strokeOpacity={0.7} />
            )}
            {cursor !== null && hover !== null && (
              <>
                <line x1={x(cursor)} x2={x(cursor)} y1={TOP} y2={HEIGHT - BOTTOM} stroke="var(--color-ink-3)" strokeOpacity={0.5} />
                <circle cx={x(cursor)} cy={y(hover)} r={3} fill="var(--color-ivory)" />
              </>
            )}
            <circle cx={x(last.time)} cy={y(last.price)} r={3.5} fill="var(--color-info)" />
          </svg>
          {pins.map((pin) => {
            const size = 9 + Math.max(0, (pin.item.impact ?? 0) - 40) * 0.16
            const active = chosen?.item.id === pin.item.id
            return (
              <button
                key={pin.item.id}
                type="button"
                aria-pressed={active}
                aria-label={`${dateTime(new Date(pin.time).toISOString())}, etki ${pin.item.impact}: ${pin.item.summary_tr || pin.item.title}`}
                onClick={() => onChoose(pin.item.id)}
                onFocus={() => onChoose(pin.item.id)}
                className="absolute flex size-6 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full"
                style={{ left: x(pin.time), top: y(pin.price), zIndex: active ? 2 : 1 }}
              >
                <span
                  aria-hidden
                  className="rounded-full"
                  style={{
                    width: active ? size + 4 : size,
                    height: active ? size + 4 : size,
                    background: pinTone(pin.item),
                    boxShadow: active ? '0 0 0 2px var(--color-panel), 0 0 0 3.5px var(--color-ivory)' : '0 0 0 2px var(--color-panel)',
                  }}
                />
              </button>
            )
          })}
          {cursor !== null && hover !== null && (
            <div
              className="num pointer-events-none absolute top-0 -translate-x-1/2 whitespace-nowrap rounded-md border border-line bg-raised px-2 py-0.5 text-[12px]"
              style={{ left: Math.min(Math.max(x(cursor), 70), inner - 70) }}
            >
              {price(hover)} <span className="text-ink-3">{dateTime(new Date(cursor).toISOString())}</span>
            </div>
          )}
        </>
      )}
    </div>
  )
}

/** The price with the day's headlines on it: what came, when, and what the price did since. */
export function PriceStory({ realPrices }: { realPrices: boolean }) {
  const [symbol, setSymbol] = useState<(typeof COINS)[number]>('BTC')
  const [rangeKey, setRangeKey] = useState<(typeof RANGES)[number]['key']>('24h')
  const [chosenId, setChosenId] = useState<string | null>(null)
  const range = RANGES.find((item) => item.key === rangeKey)!

  const candles = useResource(
    () => api.candles(symbol, range.timeframe, range.count).then((set) => ({ ...set, asked: `${symbol} ${range.key}`, at: Date.now() })),
    [symbol, range.key],
  )
  const news = useResource(() => api.news({ limit: 200, min_impact: 40 }))
  const reloadCandles = candles.reload
  const reloadNews = news.reload
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.hidden) return
      void reloadCandles()
      void reloadNews()
    }, 60_000)
    return () => window.clearInterval(timer)
  }, [reloadCandles, reloadNews])
  const { ticks } = useLivePrices(COINS, realPrices)

  // While the next coin loads, the last one's line must not stand under its name.
  const set = candles.data?.asked === `${symbol} ${range.key}` ? candles.data : null
  const line = set ? priceLine(set.candles, range.candleMs, set.at) : []
  const tick = ticks[symbol]
  const live = tick?.price ?? line.at(-1)?.price ?? null
  if (tick && line.length) line[line.length - 1] = { time: line.at(-1)!.time, price: tick.price }
  const change = line.length > 1 && live !== null ? live / line[0]!.price - 1 : null
  const pins = pinsFor(news.data ?? [], symbol, line)
  const chosen = pins.find((pin) => pin.item.id === chosenId) ?? leadPin(pins)
  const index = chosen ? pins.indexOf(chosen) : -1
  const since = chosen && live !== null ? live / chosen.price - 1 : null
  const link = safeUrl(chosen?.item.url)

  return (
    <section aria-label="Fiyat ve haberler" className="surface min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 pt-3">
        <Segmented label="Coin" options={COINS.map((coin) => ({ key: coin, label: coin }))} value={symbol} onChange={setSymbol} />
        <Segmented label="Süre" options={RANGES} value={rangeKey} onChange={setRangeKey} />
      </div>
      <div className="flex flex-wrap items-baseline gap-x-3 px-4 pt-3">
        <Link to={`/coins?coin=${symbol}`} className="num text-[30px] font-semibold leading-tight tracking-[-0.02em] text-ivory hover:underline">
          {live === null ? '—' : price(live)}
        </Link>
        {change !== null && (
          <span className={`num text-[14px] font-medium ${toneOf(change)}`}>
            {signed(change)} <span className="font-normal text-ink-3">{range.label}</span>
          </span>
        )}
        {set?.simulated && <span className="text-[12px] text-warn">Demo fiyatı</span>}
      </div>

      <div className="pl-4 pr-1 pt-2">
        {candles.error && !set && <ErrorNote message={candles.error} />}
        {!set && !candles.error && <Skeleton className="mr-3 h-[288px]" />}
        {line.length > 1 && <Plot line={line} pins={pins} chosen={chosen} onChoose={setChosenId} short={range.key === '24h'} />}
        {set && line.length < 2 && <p className="py-24 text-center text-[13px] text-ink-2">Bu coin için fiyat geçmişi alınamadı.</p>}
      </div>

      <div className="mt-2 flex min-h-[104px] gap-3 border-t border-line px-4 py-3">
        {chosen ? (
          <>
            <div className="min-w-0 flex-1" aria-live="polite">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-ink-3">
                <span className="font-semibold text-ink">{chosen.item.main_coin ?? 'Tüm piyasa'}</span>
                <span className="num">{dateTime(new Date(chosen.time).toISOString())}</span>
                <ImpactBadge impact={chosen.item.impact} />
                <NewsDirectionBadge direction={chosen.item.direction} />
              </div>
              <p className="mt-1 line-clamp-3 text-[14px] leading-snug wrap-anywhere">
                {link ? (
                  <a href={link} target="_blank" rel="noopener noreferrer" className="hover:text-info hover:underline">
                    {chosen.item.summary_tr || chosen.item.title}
                    <span className="sr-only"> (yeni sekmede açılır)</span>
                  </a>
                ) : (
                  chosen.item.summary_tr || chosen.item.title
                )}
              </p>
              {since !== null && (
                <p className="num mt-1 text-[12.5px] text-ink-2">
                  Bu haberden beri {symbol} <span className={`font-medium ${toneOf(since)}`}>{signed(since)}</span>
                </p>
              )}
            </div>
            <div className="flex shrink-0 items-start gap-0.5">
              <button
                type="button"
                aria-label="Önceki haber"
                disabled={index <= 0}
                onClick={() => setChosenId(pins[index - 1]!.item.id)}
                className="flex size-8 items-center justify-center rounded-md text-ink-2 hover:bg-raised hover:text-ink disabled:opacity-35"
              >
                <ChevronLeft size={17} aria-hidden />
              </button>
              <button
                type="button"
                aria-label="Sonraki haber"
                disabled={index >= pins.length - 1}
                onClick={() => setChosenId(pins[index + 1]!.item.id)}
                className="flex size-8 items-center justify-center rounded-md text-ink-2 hover:bg-raised hover:text-ink disabled:opacity-35"
              >
                <ChevronRight size={17} aria-hidden />
              </button>
            </div>
          </>
        ) : (
          <p className="self-center text-[13px] text-ink-2">
            {news.error ??
              (news.data && set ? 'Bu aralıkta bu coinle ilgili orta ya da yüksek etkili haber yok. Haber gelince grafiğe işaretlenir.' : 'Haberler yükleniyor…')}
          </p>
        )}
      </div>
    </section>
  )
}
