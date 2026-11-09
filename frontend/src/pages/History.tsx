import { BaselineSeries, ColorType, createChart, type UTCTimestamp } from 'lightweight-charts'
import { useEffect, useRef, useState } from 'react'
import {
  DirectionBadge,
  Empty,
  ErrorNote,
  Loading,
  PageHeader,
  Panel,
  Stat,
} from '../components/ui'
import { api, type Order, type PnlSummary, type Position } from '../lib/api'
import { amount, closeReason, dateTime, percent, price, signedUsd, usd } from '../lib/format'
import { useResource } from '../lib/hooks'

function PnlChart({ curve }: { curve: PnlSummary['curve'] }) {
  const container = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const element = container.current
    if (!element || !curve.length) return
    const chart = createChart(element, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: '#9aa9c0',
        fontFamily: 'JetBrains Mono Variable, monospace',
        fontSize: 11,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: '#1e2a3f' } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false },
    })
    const series = chart.addSeries(BaselineSeries, {
      baseValue: { type: 'price', price: 0 },
      topLineColor: '#00f5a0',
      topFillColor1: 'rgba(0,245,160,0.22)',
      topFillColor2: 'rgba(0,245,160,0.02)',
      bottomLineColor: '#ff4470',
      bottomFillColor1: 'rgba(255,68,112,0.02)',
      bottomFillColor2: 'rgba(255,68,112,0.22)',
      lineWidth: 2,
      priceLineVisible: false,
    })

    // The chart library requires strictly increasing timestamps.
    const points = new Map<number, number>()
    for (const point of curve) {
      points.set(Math.floor(new Date(point.time).getTime() / 1000), Number(point.cumulative_pnl))
    }
    series.setData(
      [...points.entries()]
        .sort(([a], [b]) => a - b)
        .map(([time, value]) => ({ time: time as UTCTimestamp, value })),
    )
    chart.timeScale().fitContent()
    return () => chart.remove()
  }, [curve])

  if (!curve.length) return <Empty>Kapanmış işlem yok.</Empty>
  return <div ref={container} className="h-72" role="img" aria-label="Kümülatif gerçekleşen kazanç grafiği" />
}

function PositionsTable({ positions }: { positions: Position[] }) {
  if (!positions.length) return <Empty>Pozisyon yok.</Empty>
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-left text-[13px]">
        <thead className="text-xs text-ink-2">
          <tr>
            <th className="pb-2 font-medium">Piyasa</th>
            <th className="pb-2 font-medium">Yön</th>
            <th className="pb-2 text-right font-medium">Giriş</th>
            <th className="pb-2 text-right font-medium">Stop</th>
            <th className="pb-2 text-right font-medium">Marjin</th>
            <th className="pb-2 pl-6 font-medium">Durum</th>
            <th className="pb-2 text-right font-medium">Net PnL</th>
          </tr>
        </thead>
        <tbody>
          {positions.map((position) => {
            const pnl = Number(position.realized_pnl_usd)
            return (
              <tr key={position.id} className="border-t border-line">
                <td className="py-2">
                  <div className="num font-semibold">{position.symbol.split(':')[0]}</div>
                  <div className="text-xs text-ink-3">{dateTime(position.opened_at)}</div>
                </td>
                <td className="py-2">
                  <DirectionBadge direction={position.direction} />
                  <span className="num ml-1.5 text-xs text-ink-3">{position.leverage}x</span>
                </td>
                <td className="num py-2 text-right">{price(position.entry_price)}</td>
                <td className="num py-2 text-right">{price(position.stop_price)}</td>
                <td className="num py-2 text-right">{usd(position.margin_usd)}</td>
                <td className="py-2 pl-6 text-xs">
                  {position.status === 'open' ? (
                    <span className="font-semibold text-info">
                      Açık{position.tp1_filled ? ' · TP1 alındı' : ''}
                    </span>
                  ) : (
                    <span className="text-ink-2">{closeReason(position.close_reason)}</span>
                  )}
                </td>
                <td className={`num py-2 text-right font-semibold ${pnl > 0 ? 'text-up' : pnl < 0 ? 'text-down' : 'text-ink-2'}`}>
                  {signedUsd(pnl)}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

const ROLE: Record<Order['role'], string> = {
  entry: 'Giriş',
  stop_loss: 'Stop-loss',
  take_profit: 'Kâr al',
  close: 'Kapatma',
}

const ORDER_STATUS: Record<string, string> = {
  pending: 'Bekliyor',
  open: 'Açık',
  filled: 'Gerçekleşti',
  partially_filled: 'Kısmi',
  canceled: 'İptal',
  rejected: 'Reddedildi',
  failed: 'Başarısız',
}

function OrdersTable({ orders }: { orders: Order[] }) {
  if (!orders.length) return <Empty>Emir yok.</Empty>
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-[13px]">
        <thead className="text-xs text-ink-2">
          <tr>
            <th className="pb-2 font-medium">Zaman</th>
            <th className="pb-2 font-medium">Piyasa</th>
            <th className="pb-2 font-medium">Tip</th>
            <th className="pb-2 font-medium">Yön</th>
            <th className="pb-2 text-right font-medium">Miktar</th>
            <th className="pb-2 text-right font-medium">Fiyat</th>
            <th className="pb-2 pl-6 font-medium">Durum</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((order) => (
            <tr key={order.id} className="border-t border-line">
              <td className="py-1.5 text-xs text-ink-2">{dateTime(order.created_at)}</td>
              <td className="num py-1.5">{order.symbol.split(':')[0]}</td>
              <td className="py-1.5">{ROLE[order.role]}</td>
              <td className={`py-1.5 text-xs font-semibold ${order.side === 'buy' ? 'text-up' : 'text-down'}`}>
                {order.side === 'buy' ? 'ALIŞ' : 'SATIŞ'}
              </td>
              <td className="num py-1.5 text-right">{amount(order.amount)}</td>
              <td className="num py-1.5 text-right">{price(order.avg_fill_price ?? order.trigger_price)}</td>
              <td className="py-1.5 pl-6 text-xs text-ink-2">{ORDER_STATUS[order.status] ?? order.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function HistoryPage() {
  const pnl = useResource(api.pnl)
  const positions = useResource(api.positions)
  const orders = useResource(api.orders)
  const [view, setView] = useState<'open' | 'closed'>('open')

  const data = pnl.data
  const total = data ? Number(data.total_realized_usd) : 0
  const visible = (positions.data ?? []).filter((position) => position.status === view)

  return (
    <>
      <PageHeader
        title="İşlem Geçmişi ve PnL"
        description="Gerçekleşen kazanç, başarı oranı ve tüm emirler. Mock ortamdaki rakamlar simülasyondur."
      />
      <ErrorNote message={pnl.error ?? positions.error ?? orders.error} />
      {pnl.loading && !data && <Loading />}

      {data && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat
              label="Net gerçekleşen"
              value={signedUsd(total)}
              tone={total > 0 ? 'up' : total < 0 ? 'down' : undefined}
              hint={`${data.closed_trades} işlem · ${usd(data.total_fees_usd)} komisyon düşüldü`}
            />
            <Stat
              label="Başarı oranı"
              value={percent(data.win_rate)}
              hint={`${data.wins} kazanç / ${data.losses} kayıp`}
            />
            <Stat
              label="Kâr faktörü"
              value={data.profit_factor === null ? '—' : data.profit_factor.toFixed(2).replace('.', ',')}
              hint={`Ort. ${signedUsd(data.average_win_usd)} / ${signedUsd(data.average_loss_usd)}`}
            />
            <Stat label="Maks. düşüş" value={usd(data.max_drawdown_usd)} hint={`${data.open_positions} açık pozisyon`} />
          </div>

          <Panel title="Kümülatif net kazanç (USD)">
            <PnlChart curve={data.curve} />
          </Panel>

          <Panel
            title="Pozisyonlar"
            aside={
              <div className="flex gap-1">
                {(['open', 'closed'] as const).map((key) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={view === key}
                    onClick={() => setView(key)}
                    className={`rounded px-2 py-0.5 text-xs ${view === key ? 'bg-raised font-semibold text-ink' : 'text-ink-2 hover:text-ink'}`}
                  >
                    {key === 'open' ? 'Açık' : 'Kapanmış'}
                  </button>
                ))}
              </div>
            }
          >
            <PositionsTable positions={visible} />
          </Panel>

          <Panel title="Son emirler">
            <OrdersTable orders={orders.data ?? []} />
          </Panel>
        </div>
      )}
    </>
  )
}
