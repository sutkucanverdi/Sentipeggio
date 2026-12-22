import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { percent, price } from '../lib/format'
import { useResource } from '../lib/hooks'
import { useLivePrices } from '../lib/livePrices'

const STRIP_COINS = ['BTC', 'ETH', 'SOL', 'BNB', 'XRP'] as const

/** Live prices of the biggest coins, straight from Binance's public stream. */
export function MarketStrip({ enabled }: { enabled: boolean }) {
  const { ticks, status } = useLivePrices(STRIP_COINS, enabled)
  // A quiet coin may not tick for several seconds, so start from the server's last price.
  const start = useResource(() => (enabled ? api.coins() : Promise.resolve([])), [enabled])
  if (!enabled) return null
  return (
    <div
      className="flex min-w-0 items-center gap-4 overflow-x-auto no-scrollbar"
      aria-label={status === 'live' ? 'Canlı fiyatlar, Binance' : 'Canlı fiyatlara bağlanılıyor'}
    >
      {STRIP_COINS.map((symbol) => {
        const tick = ticks[symbol]
        const card = start.data?.find((coin) => coin.symbol === symbol)
        const last = tick?.price ?? card?.price ?? null
        const change = tick ? tick.change24h : (card?.change_24h ?? null)
        const tone = change === null ? 'text-ink-3' : change >= 0 ? 'text-up' : 'text-down'
        return (
          <Link
            key={symbol}
            to={`/coins?coin=${symbol}`}
            title={`${symbol}, son 24 saatteki değişimle`}
            className="num flex shrink-0 items-baseline gap-1.5 text-[12px] hover:underline"
          >
            <span className="text-ink-3">{symbol}</span>
            <span className="text-ink">{price(last)}</span>
            <span className={tone}>
              {change === null ? '' : `${change >= 0 ? '+' : '−'}${percent(Math.abs(change), 2)}`}
            </span>
          </Link>
        )
      })}
    </div>
  )
}
