import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import { RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type CandleSet, type Order, type Position, type Timeframe } from '../lib/api'
import { percent, price, priceDecimals } from '../lib/format'
import { mergeLive, type Bar, type LiveTick } from '../lib/livePrices'
import { ErrorNote, Loading } from './ui'
import { CHART_FONT, PALETTE } from '../lib/theme'

const TIMEFRAMES: { key: Timeframe; label: string }[] = [
  { key: '15m', label: '15 dk' },
  { key: '1h', label: '1 sa' },
  { key: '4h', label: '4 sa' },
  { key: '1d', label: '1 gün' },
]

const REFRESH_MS = 30_000

// The chart library draws UTC; shifting by the local offset shows the user's own clock.
const LOCAL_OFFSET = -new Date().getTimezoneOffset() * 60

const SECONDS: Record<Timeframe, number> = { '15m': 900, '1h': 3600, '4h': 14400, '1d': 86400 }

const ROLE_TEXT: Record<Order['role'], string> = {
  entry: 'Giriş',
  take_profit: 'Kâr al',
  stop_loss: 'Stop',
  close: 'Kapatma',
}

/** Filled orders as chart markers, snapped to the candle they happened in. */
export function toMarkers(fills: Order[], timeframe: Timeframe, first: number, last: number): SeriesMarker<Time>[] {
  const size = SECONDS[timeframe]
  return fills
    .filter((order) => order.status === 'filled' && order.avg_fill_price)
    .map((order) => {
      // Stops and take-profits fill after they are placed; their update time is the fill.
      const stamp = order.role === 'entry' || order.role === 'close' ? order.created_at : order.updated_at
      const seconds = Math.floor(new Date(stamp).getTime() / 1000)
      return { order, bar: seconds - (seconds % size) }
    })
    .filter(({ bar }) => bar >= first && bar <= last)
    .sort((a, b) => a.bar - b.bar)
    .map(({ order, bar }) => {
      const buy = order.side === 'buy'
      return {
        time: (bar + LOCAL_OFFSET) as UTCTimestamp,
        position: buy ? 'belowBar' : 'aboveBar',
        shape: buy ? 'arrowUp' : 'arrowDown',
        color: buy ? PALETTE.up : PALETTE.down,
        text: `${ROLE_TEXT[order.role]} ${price(order.avg_fill_price)}`,
      } satisfies SeriesMarker<Time>
    })
}

/** Candles for one token, with the open trade's entry, stop and take-profit drawn on it. */
export default function PriceChart({
  symbol,
  position,
  fills = [],
  live = null,
}: {
  symbol: string
  position?: Position | null
  fills?: Order[]
  /** The latest streamed price: it moves the last candle between refreshes. */
  live?: LiveTick | null
}) {
  const container = useRef<HTMLDivElement>(null)
  const chart = useRef<IChartApi | null>(null)
  const series = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const markers = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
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
        textColor: PALETTE.ink2,
        fontFamily: CHART_FONT,
        fontSize: 11,
      },
      grid: { vertLines: { color: PALETTE.raised }, horzLines: { color: PALETTE.line } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false },
      crosshair: { mode: 0 },
    })
    series.current = instance.addSeries(CandlestickSeries, {
      upColor: PALETTE.up,
      downColor: PALETTE.down,
      borderVisible: false,
      wickUpColor: PALETTE.up,
      wickDownColor: PALETTE.down,
    })
    markers.current = createSeriesMarkers(series.current, [])
    chart.current = instance
    return () => {
      instance.remove()
      chart.current = null
      series.current = null
      markers.current = null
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
  // The last candle as the stream has moved it since the last refresh.
  const liveBar = useRef<Bar | null>(null)
  const [liveClose, setLiveClose] = useState<number | null>(null)
  useEffect(() => {
    const target = series.current
    if (!target || !data) return
    const bars: Bar[] = data.candles.map((candle) => ({
      time: Math.floor(new Date(candle.time).getTime() / 1000),
      open: Number(candle.open),
      high: Number(candle.high),
      low: Number(candle.low),
      close: Number(candle.close),
    }))
    // The axis needs as many decimals as the price has: two would print ADA as 0,12.
    const decimals = priceDecimals(bars.at(-1)?.close ?? 0)
    target.applyOptions({
      priceFormat: { type: 'custom', formatter: price, minMove: 10 ** -decimals },
    })
    target.setData(bars.map((bar) => ({ ...bar, time: (bar.time + LOCAL_OFFSET) as UTCTimestamp })))
    liveBar.current = bars.at(-1) ?? null
    setLiveClose(null)
    // Fit once per token and timeframe, so a refresh does not undo the user's zoom.
    const view = `${data.symbol}:${data.timeframe}`
    if (fitted.current !== view) {
      chart.current?.timeScale().fitContent()
      fitted.current = view
    }
  }, [data])

  useEffect(() => {
    const target = series.current
    const current = liveBar.current
    if (!target || !current || !data || !live) return
    const next = mergeLive(current, live.price, Math.floor(live.at / 1000), SECONDS[data.timeframe])
    liveBar.current = next
    target.update({ ...next, time: (next.time + LOCAL_OFFSET) as UTCTimestamp })
    setLiveClose(next.close)
  }, [live, data])

  useEffect(() => {
    const plugin = markers.current
    if (!plugin || !data?.candles.length) return
    const bars = data.candles.map((candle) => Math.floor(new Date(candle.time).getTime() / 1000))
    plugin.setMarkers(toMarkers(fills, data.timeframe, bars[0] ?? 0, bars.at(-1) ?? 0))
  }, [fills, data])

  useEffect(() => {
    const target = series.current
    if (!target || !position || position.status !== 'open') return
    const lines = [
      { price: position.entry_price, color: PALETTE.accent, title: 'Giriş', style: LineStyle.Solid },
      { price: position.stop_price, color: PALETTE.down, title: 'Zarar durdur', style: LineStyle.Dashed },
      ...(position.tp1_price && !position.tp1_filled
        ? [{ price: position.tp1_price, color: PALETTE.up, title: 'Kâr al 1', style: LineStyle.Dashed }]
        : []),
      ...(position.tp2_price
        ? [{ price: position.tp2_price, color: PALETTE.up, title: 'Kâr al 2', style: LineStyle.Dotted }]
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

  const lastCandle = data?.candles.at(-1)
  const first = data?.candles[0]
  const lastClose = liveClose ?? (lastCandle ? Number(lastCandle.close) : null)
  const change = lastClose !== null && first ? lastClose / Number(first.open) - 1 : null

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="num text-[15px] font-bold">{symbol}</span>
        {lastClose !== null && <span className="num text-[15px]">{price(lastClose)}</span>}
        {change !== null && (
          <span className={`num text-xs ${change >= 0 ? 'text-up' : 'text-down'}`}>
            {change >= 0 ? '+' : '−'}
            {percent(Math.abs(change), 2)} <span className="text-ink-3">bu grafikte</span>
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
      <div className="relative min-w-0 overflow-hidden">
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
      {fills.some((order) => order.status === 'filled') && (
        <p className="mt-1 text-[11px] text-ink-3">
          Oklar geçmiş işlemlerinizi gösterir: yeşil yukarı ok alış, kırmızı aşağı ok satış.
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
