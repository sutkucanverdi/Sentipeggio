import { DirectionBadge, Empty } from './ui'
import type { Position } from '../lib/api'
import { closeReason, dateTime, price, signedUsd, usd } from '../lib/format'

/** Result first: on a narrow screen the less important columns drop out, not the profit. */
export function PositionsTable({ positions, empty = 'Pozisyon yok.' }: { positions: Position[]; empty?: string }) {
  if (!positions.length) return <Empty>{empty}</Empty>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-[13px] md:min-w-[640px]">
        <thead className="text-xs text-ink-2">
          <tr>
            <th className="pb-2 font-medium">Piyasa</th>
            <th className="pb-2 font-medium">Yön</th>
            <th className="pb-2 text-right font-medium">Kâr/zarar</th>
            <th className="pb-2 text-right font-medium">Giriş</th>
            <th className="hidden pb-2 text-right font-medium sm:table-cell">Zarar durdur</th>
            <th className="hidden pb-2 text-right font-medium md:table-cell">Teminat</th>
            <th className="hidden pb-2 pl-4 font-medium sm:table-cell">Durum</th>
          </tr>
        </thead>
        <tbody>
          {positions.map((position) => {
            const pnl = Number(position.realized_pnl_usd)
            const open = position.status === 'open'
            const status = open
              ? `Açık${position.tp1_filled ? ' · ilk kâr alındı' : ''}`
              : closeReason(position.close_reason)
            return (
              <tr key={position.id} className="border-t border-line">
                <td className="py-2">
                  <div className="num font-semibold">{position.symbol.split(':')[0]}</div>
                  <div className="text-xs text-ink-3">{dateTime(position.opened_at)}</div>
                  {/* On phones the status column is hidden, so it rides under the market. */}
                  <div className={`text-[11px] sm:hidden ${open ? 'font-semibold text-info' : 'text-ink-3'}`}>{status}</div>
                </td>
                <td className="py-2">
                  <DirectionBadge direction={position.direction} />
                  <span className="num ml-1.5 text-xs text-ink-3">{position.leverage}x</span>
                </td>
                <td
                  className={`num py-2 text-right font-semibold ${
                    open ? 'text-ink-3' : pnl > 0 ? 'text-up' : pnl < 0 ? 'text-down' : 'text-ink-2'
                  }`}
                  title={open ? 'İşlem açık; kesin sonuç kapanınca belli olur' : undefined}
                >
                  {open && pnl === 0 ? 'açık' : signedUsd(pnl)}
                </td>
                <td className="num py-2 text-right">{price(position.entry_price)}</td>
                <td className="num hidden py-2 text-right sm:table-cell">{price(position.stop_price)}</td>
                <td className="num hidden py-2 text-right md:table-cell">{usd(position.margin_usd)}</td>
                <td className="hidden py-2 pl-4 text-xs sm:table-cell">
                  <span className={open ? 'font-semibold text-info' : 'text-ink-2'}>{status}</span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
