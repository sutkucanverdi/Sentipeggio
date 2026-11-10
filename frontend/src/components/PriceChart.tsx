import {
  CandlestickSeries,
  ColorType,
  createChart,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import { RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type CandleSet, type Position, type Timeframe } from '../lib/api'
import { price } from '../lib/format'
import { ErrorNote, Loading } from './ui'

const TIMEFRAMES: { key: Timeframe; label: string }[] = [
  { key: '15m', label: '15 dk' },
  { key: '1h', label: '1 sa' },
  { key: '4h', label: '4 sa' },
  { key: '1d', label: '1 gün' },
]

const REFRESH_MS = 30_000

/** Candles for one token, with the open trade's entry, stop and take-profit drawn on it. */
export default function PriceChart({
  symbol,
  position,
}: {
  symbol: string
  position?: Position | null
}) {
  const container = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const series = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const [timeframe, setTimeframe] = useState<Timeframe>('1h')
  const [data, setData] = useState<CandleSet | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)

  // One chart per mount; data and lines are swapped in place.
  useEffect(() => {
    const element = container.current
    if (!element) return
    const instance = createChart(element, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: '#9aa9c0',
        fontFamily: 'JetBrains Mono Variable, monospace',
        fontSize: 11,
      },
      grid: { vertLines: { color: '#141c2d' }, horzLines: { color: '#1e2a3f' } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false },
      crosshair: { mode: 0 },
    })
    series.current = instance.addSeries(CandlestickSeries, {
      upColor: '#00f5a0',
      downColor: '#ff4470',
      borderVisible: false,
      wickUpColor: '#00f5a0',
      wickDownColor: '#ff4470',
    })
    chart.current = instance
    return () => {
      instance.remove()
      chart.current = null
      series.current = null
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    api
      .candles(symbol, timeframe)
      .then((result) => {
        if (cancelled) return
        setData(result)
        setError(null)
      })
      .catch((cause: Error) => !cancelled && setError(cause.message))
    return () => {
      cancelled = true
    }
  }, [symbol, timeframe, tick])

  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [])

  const fitted = useRef('')
  useEffect(() => {
    const target = series.current
    if (!target || !data) return
    target.setData(
      data.candles.map((candle) => ({
        time: Math.floor(new Date(candle.time).getTime() / 1000) as UTCTimestamp,
        open: Number(candle.open),
        high: Number(candle.high),
        low: Number(candle.low),
        close: Number(candle.close),
      })),
    )
    // Fit once per token and timeframe, so a refresh does not undo the user's zoom.
    const view = `${data.symbol}:${data.timeframe}`
    if (fitted.current !== view) {
      chart.current?.timeScale().fitContent()
      fitted.current = view
    }
  }, [data])

  useEffect(() => {
    const target = series.current
    if (!target || !position || position.status !== 'open') return
    const lines = [
      { price: position.entry_price, color: '#38b6ff', title: 'Giriş', style: LineStyle.Solid },
      { price: position.stop_price, color: '#ff4470', title: 'Zarar durdur', style: LineStyle.Dashed },
      ...(position.tp1_price && !position.tp1_filled
        ? [{ price: position.tp1_price, color: '#00f5a0', title: 'Kâr al 1', style: LineStyle.Dashed }]
        : []),
      ...(position.tp2_price
        ? [{ price: position.tp2_price, color: '#00f5a0', title: 'Kâr al 2', style: LineStyle.Dotted }]
        : []),
    ].map((line) =>
      target.createPriceLine({
        price: Number(line.price),
        color: line.color,
        lineWidth: 1,
        lineStyle: line.style,
        axisLabelVisible: true,
        title: line.title,
      }),
    )
    return () => lines.forEach((line) => target.removePriceLine(line))
  }, [position])

  const last = data?.candles.at(-1)
  const first = data?.candles[0]
  const change = last && first ? Number(last.close) / Number(first.open) - 1 : null

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="num text-[15px] font-bold">{symbol}</span>
        {last && <span className="num text-[15px]">{price(last.close)}</span>}
        {change !== null && (
          <span className={`num text-xs ${change >= 0 ? 'text-up' : 'text-down'}`}>
            {change >= 0 ? '+' : ''}
            {(change * 100).toFixed(2).replace('.', ',')}%
          </span>
        )}
        <span className="ml-auto flex items-center gap-1" role="group" aria-label="Zaman aralığı">
          {TIMEFRAMES.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              aria-pressed={timeframe === key}
              onClick={() => setTimeframe(key)}
              className={`rounded px-2 py-0.5 text-xs ${
                timeframe === key ? 'bg-raised font-semibold text-ink' : 'text-ink-2 hover:text-ink'
              }`}
            >
              {label}
            </button>
          ))}
          <button
            type="button"
            aria-label="Grafiği yenile"
            onClick={() => setTick((value) => value + 1)}
            className="ml-1 text-ink-3 hover:text-ink"
          >
            <RefreshCw size={13} aria-hidden />
          </button>
        </span>
      </div>
      <div className="relative">
        <div
          ref={container}
          className="h-80"
          role="img"
          aria-label={`${symbol} fiyat grafiği${position ? ', giriş, zarar durdur ve kâr al çizgileriyle' : ''}`}
        />
        {!data && !error && (
          <div className="absolute inset-0 flex items-center justify-center">
            <Loading />
          </div>
        )}
      </div>
      <ErrorNote message={error} />
      {data?.simulated && (
        <p className="mt-2 text-[11px] text-warn">
          Demo fiyatı: bu grafik sahte, gerçek piyasa verisi değil. Testnet ortamında gerçek fiyatlar
          görünür.
        </p>
      )}
      {position?.status === 'open' && (
        <p className="mt-1 text-[11px] text-ink-3">
          Mavi çizgi giriş fiyatınız, kırmızı kesikli çizgi zarar durdur, yeşil çizgiler kâr al
          seviyeleri.
        </p>
      )}
    </div>
  )
}
